"""Render the notebook's interactive maps with an offline NYC basemap."""
from functools import cache
import html
import json
from pathlib import Path
from types import SimpleNamespace


ASSETS = Path(__file__).resolve().parent / 'basemap_assets'


@cache
def read_asset(filename):
    return (ASSETS / filename).read_text(encoding='utf-8')


@cache
def street_display_assets():
    display = json.loads(read_asset('nyc-citywide-street-display.json'))
    tiles = display.pop('tiles')
    return (
        json.dumps(display, separators=(',', ':')),
        json.dumps(tiles, separators=(',', ':')),
    )


STYLE = """
html, body, #map { width: 100%; height: 100%; margin: 0; }
body { font: 14px Arial, sans-serif; }
#map { background: #d9e8ee; }
#layers, #credit, #popup { background: white; padding: 8px 10px; }
#layers { position: absolute; right: 10px; top: 10px; z-index: 5;
          max-width: min(330px, 55vw); max-height: 230px; overflow: auto; }
#layers label { display: block; margin-top: 5px; }
#layers.route-choices { max-width: min(330px, 42vw); }
.map-layer-swatch { display: inline-block; width: 10px; height: 10px; border-radius: 50%;
                    margin-right: 5px; }
#credit { position: absolute; right: 0; bottom: 0; z-index: 4; font-size: 11px;
          padding: 4px 7px; max-width: 65%; }
#popup { border: 1px solid #aaa; max-width: min(350px, 65vw); max-height: 270px;
         overflow: auto; display: none; }
#popup .map-popup-entry + .map-popup-entry { margin-top: 8px; padding-top: 8px;
                                            border-top: 1px solid #ddd; }
.map-scale { position: absolute; right: 8px; bottom: 27px; padding: 2px 4px;
             background: white; color: #374c52; font-size: 11px; pointer-events: none; }
.map-scale-bar { display: block; margin: 2px auto 0; height: 4px; border: 1px solid #374c52;
                 border-top: 0; box-sizing: border-box; }
"""

SCRIPT = """
const readData = id => JSON.parse(document.getElementById(id).textContent);
const {center, zoom, groups, showOverlapping, fitGroups} = readData('analysis');
const featureSource = data => new ol.source.Vector({
    features: new ol.format.GeoJSON().readFeatures(data, {featureProjection: 'EPSG:3857'})
});

const boroughStyle = new ol.style.Style({
    fill: new ol.style.Fill({color: '#f5f3ec'}),
    stroke: new ol.style.Stroke({color: '#919d9c', width: 1})
});
const subwayStyle = new ol.style.Style({
    stroke: new ol.style.Stroke({color: '#a7b1a4', width: 1.35}),
    zIndex: 1
});
const boroughLabels = new Map();
function labelStyle(name) {
    if (!boroughLabels.has(name)) {
        boroughLabels.set(name, new ol.style.Style({
            text: new ol.style.Text({
                text: name, font: '600 12px Arial', overflow: true,
                fill: new ol.style.Fill({color: '#374c52'}),
                stroke: new ol.style.Stroke({color: '#f5f3ec', width: 3})
            }),
            zIndex: 2
        }));
    }
    return boroughLabels.get(name);
}
const basemap = new ol.layer.Vector({
    source: featureSource(readData('basemap')),
    style: feature => {
        switch (feature.get('kind')) {
            case 'borough': return boroughStyle;
            case 'subway': return subwayStyle;
            case 'label': return labelStyle(feature.get('name'));
        }
    }
});
const map = new ol.Map({
    target: 'map',
    layers: [basemap],
    view: new ol.View({center: ol.proj.fromLonLat(center), zoom, minZoom: 9, maxZoom: 17})
});

const embeddedStreets = document.getElementById('streets');
function addStreetLayers() {
    const {overview, detailZoom} = readData('streets');
    const overviewSource = new ol.source.ImageStatic({
        imageExtent: overview.extent,
        url: 'data:image/png;base64,' + overview.image
    });
    const overviewLayer = new ol.layer.Image({source: overviewSource});
    map.getLayers().insertAt(1, overviewLayer);

    const format = new ol.format.MVT();
    const tileErrorState = 3; // OpenLayers TileState.ERROR is not exposed by the bundled build.
    let tileData;
    let reportedTileError = false;
    const streetSource = new ol.source.VectorTile({
        format,
        tileGrid: ol.tilegrid.createXYZ({minZoom: detailZoom, maxZoom: detailZoom}),
        wrapX: false,
        transition: 0,
        tileUrlFunction(coordinates) {
            // Keep the citywide view independent of the detailed tile index.
            tileData ??= readData('street-tiles');
            const key = coordinates.join('/');
            return Object.hasOwn(tileData, key) ? key : undefined;
        },
        tileLoadFunction(tile, key) {
            tile.setLoader(async (extent, resolution, projection) => {
                try {
                    const bytes = Uint8Array.fromBase64
                        ? Uint8Array.fromBase64(tileData[key])
                        : Uint8Array.from(atob(tileData[key]), byte => byte.charCodeAt(0));
                    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
                    const payload = await new Response(stream).arrayBuffer();
                    tile.setFeatures(format.readFeatures(payload, {extent, featureProjection: projection}));
                } catch (error) {
                    tile.setState(tileErrorState);
                    if (!reportedTileError) {
                        console.error('Unable to load a bundled street tile', error);
                        document.getElementById('credit').append(' · Some street detail unavailable');
                        reportedTileError = true;
                    }
                }
            });
        }
    });
    // Keep streets visible when a zoom or pan enters an uncached area.
    streetSource.on('tileloadstart', () => overviewLayer.setMinResolution(0));
    map.on('rendercomplete', () => {
        if (map.getView().getResolution() < 36 && overviewLayer.getMinResolution() === 0) {
            overviewLayer.setMinResolution(36);
        }
    });
    const roads = {
        major: [
            new ol.style.Style({stroke: new ol.style.Stroke({color: '#c7bca9', width: 6}), zIndex: 1}),
            new ol.style.Style({stroke: new ol.style.Stroke({color: '#ffeed2', width: 4}), zIndex: 2})
        ],
        local: [
            new ol.style.Style({stroke: new ol.style.Stroke({color: '#d1cec4', width: 3.5}), zIndex: 1}),
            new ol.style.Style({stroke: new ol.style.Stroke({color: '#fffdf8', width: 2.2}), zIndex: 2})
        ]
    };
    const understatedRoads = {
        major: new ol.style.Style({stroke: new ol.style.Stroke({color: '#bdad92', width: 1.15}), zIndex: 1}),
        local: new ol.style.Style({stroke: new ol.style.Stroke({color: '#dfdbd0', width: 0.65}), zIndex: 0})
    };
    const labeledRoads = new Map();
    map.getLayers().insertAt(2, new ol.layer.VectorTile({
        source: streetSource,
        maxResolution: 42,
        renderMode: 'hybrid',
        declutter: true,
        style(feature, resolution) {
            const kind = feature.get('class');
            if (resolution >= 32) return understatedRoads[kind];
            const lineStyles = roads[kind];
            const name = feature.get('name');
            if (!name || resolution >= (kind === 'major' ? 24 : 13)) return lineStyles;
            const key = kind + name;
            if (!labeledRoads.has(key)) {
                labeledRoads.set(key, [...lineStyles, new ol.style.Style({
                    text: new ol.style.Text({
                        text: name, placement: 'line', font: '11px Arial',
                        fill: new ol.style.Fill({color: '#514d45'}),
                        stroke: new ol.style.Stroke({color: '#fffdf8', width: 3}),
                        padding: [1, 3, 1, 3]
                    }),
                    zIndex: 3
                })]);
            }
            return labeledRoads.get(key);
        }
    }));
}
if (embeddedStreets) addStreetLayers();

const scale = document.createElement('div');
scale.className = 'map-scale';
const scaleLabel = document.createElement('span');
const scaleBar = document.createElement('span');
scaleBar.className = 'map-scale-bar';
scale.append(scaleLabel, scaleBar);
map.addControl(new ol.control.Control({
    element: scale,
    render(event) {
        if (!event.frameState) return;
        const {projection, resolution, center} = event.frameState.viewState;
        const feetPerPixel = ol.proj.getPointResolution(projection, resolution, center, 'us-ft');
        const targetFeet = 100 * feetPerPixel;
        const magnitude = 10 ** Math.floor(Math.log10(targetFeet));
        const distanceFeet = [5, 2, 1].map(step => step * magnitude).find(step => step <= targetFeet);
        scaleLabel.textContent = distanceFeet.toLocaleString('en-US') + ' ft';
        scaleBar.style.width = (distanceFeet / feetPerPixel) + 'px';
    }
}));

const layerPanel = document.getElementById('layers');
if (fitGroups) layerPanel.classList.add('route-choices');
const layerChoices = [];
let overviewChoice;
if (fitGroups && embeddedStreets) {
    const overviewLabel = document.createElement('label');
    overviewChoice = document.createElement('input');
    overviewChoice.type = 'radio';
    overviewChoice.name = 'map-case';
    overviewChoice.checked = true;
    overviewLabel.append(overviewChoice, document.createTextNode('Citywide overview'));
    layerPanel.append(overviewLabel);
    overviewChoice.addEventListener('change', fitVisibleCase);
}
const featureStyles = new Map();
function analysisStyle(feature) {
    const color = feature.get('color');
    const radius = feature.get('radius');
    const key = color + ':' + radius;
    if (!featureStyles.has(key)) {
        featureStyles.set(key, new ol.style.Style({
            image: new ol.style.Circle({
                radius,
                fill: new ol.style.Fill({color: color + '99'}),
                stroke: new ol.style.Stroke({color, width: 2})
            }),
            stroke: new ol.style.Stroke({color, width: 4})
        }));
    }
    return featureStyles.get(key);
}
function fitVisibleCase() {
    const selected = layerChoices.find(choice => choice.input.checked);
    const overview = overviewChoice?.checked;
    for (const choice of layerChoices) choice.layer.setVisible(overview || choice.input.checked);
    if (!map.getSize() || (!overview && !selected)) return;
    const extent = overview ? basemap.getSource().getExtent() : selected.layer.getSource().getExtent();
    if (ol.extent.isEmpty(extent)) return;
    const panelPadding = Math.ceil(layerPanel.getBoundingClientRect().width) + 24;
    map.getView().fit(extent, {padding: [52, panelPadding, 52, 32], maxZoom: 16});
}
for (const group of groups) {
    const layer = new ol.layer.Vector({
        source: featureSource(group.features),
        visible: overviewChoice ? true : group.visible,
        style: analysisStyle
    });
    map.addLayer(layer);
    const label = document.createElement('label');
    const box = document.createElement('input');
    box.type = fitGroups ? 'radio' : 'checkbox';
    if (fitGroups) box.name = 'map-case';
    box.checked = overviewChoice ? false : group.visible;
    layerChoices.push({layer, input: box});
    box.addEventListener('change', () => {
        if (fitGroups) {
            fitVisibleCase();
        } else {
            layer.setVisible(box.checked);
        }
    });
    label.append(box);
    if (group.color) {
        const swatch = document.createElement('span');
        swatch.className = 'map-layer-swatch';
        swatch.style.backgroundColor = group.color;
        swatch.setAttribute('aria-hidden', 'true');
        label.append(swatch);
    }
    label.append(document.createTextNode(group.name));
    layerPanel.append(label);
}
if (fitGroups) requestAnimationFrame(fitVisibleCase);

const popup = document.getElementById('popup');
const overlay = new ol.Overlay({
    element: popup, positioning: 'bottom-center', offset: [0, -12], stopEvent: true
});
map.addOverlay(overlay);
const analysisLayers = {layerFilter: layer => layerChoices.some(choice => choice.layer === layer)};
map.on('singleclick', event => {
    const features = showOverlapping
        ? [...new Set(map.getFeaturesAtPixel(event.pixel, analysisLayers))]
        : [map.forEachFeatureAtPixel(event.pixel, item => item, analysisLayers)].filter(Boolean);
    popup.replaceChildren();
    if (features.length) {
        for (const feature of features) {
            const entry = document.createElement('div');
            entry.className = 'map-popup-entry';
            const content = feature.get('popup');
            if (content) {
                entry.innerHTML = content;
            } else {
                entry.textContent = feature.get('label') || '';
            }
            popup.append(entry);
        }
        popup.style.display = 'block';
        overlay.setPosition(event.coordinate);
    } else {
        popup.style.display = 'none';
    }
});
map.on('pointermove', event => {
    if (event.dragging) return;
    map.getTargetElement().style.cursor = map.hasFeatureAtPixel(event.pixel, analysisLayers)
        ? 'pointer' : '';
});
"""


class _OLItem:
    def add_to(self, parent):
        parent.items.append(self)
        return self


class _OLGroup(_OLItem):
    def __init__(self, name, show=True, color=None):
        self.name = name
        self.show = show
        self.color = color
        self.items = []


class _OLFeature(_OLItem):
    def __init__(self, coordinates, radius=6, color='#386d92', popup='', tooltip='', **kwargs):
        self.coordinates = coordinates
        self.radius = radius
        self.color = {'red': '#c43e36', 'green': '#287d46'}.get(color, color)
        self.popup = popup
        self.tooltip = tooltip
        self.line = False

    def as_geojson(self):
        # GeoJSON positions use longitude first.
        if self.line:
            geometry = {'type': 'LineString', 'coordinates': [[x, y] for y, x in self.coordinates]}
        else:
            y, x = self.coordinates
            geometry = {'type': 'Point', 'coordinates': [x, y]}
        return {
            'type': 'Feature',
            'geometry': geometry,
            'properties': {
                'radius': float(self.radius), 'color': self.color,
                'popup': self.popup, 'label': self.tooltip,
            },
        }


class _OLLine(_OLFeature):
    def __init__(self, coordinates, **kwargs):
        super().__init__(coordinates, **kwargs)
        self.line = True


class _OLMarker(_OLFeature):
    def __init__(self, coordinates, icon=None, **kwargs):
        super().__init__(coordinates, color=getattr(icon, 'color', '#386d92'), **kwargs)


class _OLMap:
    def __init__(self, location, zoom_start=11, show_overlapping=False, fit_groups=False,
                 street_basemap=False):
        self.location = location
        self.zoom = zoom_start
        self.items = []
        self.extra = ''
        self.show_overlapping = show_overlapping
        self.fit_groups = fit_groups
        self.street_basemap = street_basemap

    def render(self):
        groups = [item for item in self.items if isinstance(item, _OLGroup)]
        direct_features = [item for item in self.items if isinstance(item, _OLFeature)]
        if direct_features:
            priority = _OLGroup('Priority elevators')
            priority.items.extend(direct_features)
            groups.append(priority)

        layers = [
            {
                'name': group.name,
                'visible': group.show,
                'color': group.color,
                'features': {
                    'type': 'FeatureCollection',
                    'features': [item.as_geojson() for item in group.items],
                },
            }
            for group in groups
        ]
        data = json.dumps({
            'center': list(reversed(self.location)),
            'zoom': self.zoom,
            'groups': layers,
            'showOverlapping': self.show_overlapping,
            'fitGroups': self.fit_groups,
        }).replace('<', r'\u003c')
        basemap = read_asset('nyc-basemap.geojson').replace('<', r'\u003c')
        streets_tag = ''
        street_credit = ''
        if self.street_basemap:
            display, tiles = street_display_assets()
            streets_tag = (
                f'<script type="application/json" id="streets">{display}</script>\n'
                f'<script type="application/json" id="street-tiles">{tiles}</script>'
            )
            street_credit = (
                ' · <a href="https://www.nyc.gov/content/planning/pages/resources/datasets/lion" '
                'target="_blank" rel="noopener">NYC Planning LION streets</a>'
            )
        license_text = read_asset('OPENLAYERS-LICENSE.md')
        # Embed the renderer and its data so saved HTML and notebook outputs work offline.
        return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>NYC subway elevator analysis</title>
<!-- {license_text} -->
<style>{read_asset('ol.css')}
{STYLE}</style></head><body>
<div id="map" aria-label="NYC subway elevator map" tabindex="0"></div>
<div id="layers"><b>Map layers</b></div>
<div id="popup"></div>
<div id="credit">Basemap · <a href="https://data.nyc.gov/City-Government/Borough-Boundaries/gthc-hcne"
target="_blank" rel="noopener">NYC Planning boundaries</a> ·
<a href="https://www.mta.info/developers" target="_blank" rel="noopener">MTA subway routes</a>{street_credit}</div>
{self.extra}
<script type="application/json" id="basemap">{basemap}</script>
{streets_tag}
<script type="application/json" id="analysis">{data}</script>
<script>{read_asset('ol.js')}</script>
<script>{SCRIPT}</script>
</body></html>"""

    def save(self, target):
        Path(target).write_text(self.render(), encoding='utf-8')

    def _repr_html_(self):
        return (
            '<iframe title="NYC subway elevator analysis" '
            'style="width:100%;height:620px;border:0" srcdoc="'
            + html.escape(self.render(), quote=True)
            + '"></iframe>'
        )


maps = SimpleNamespace(
    Map=_OLMap, FeatureGroup=_OLGroup, CircleMarker=_OLFeature, PolyLine=_OLLine,
    Marker=_OLMarker, Icon=lambda color: SimpleNamespace(color=color),
)

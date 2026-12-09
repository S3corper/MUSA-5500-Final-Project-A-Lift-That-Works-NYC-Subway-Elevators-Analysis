"""Package the NYC Planning LION street layer for the offline notebook map."""

import argparse
from base64 import b64encode
from collections import Counter
import gzip
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
from PIL import Image, ImageDraw
import pyogrio
from shapely import get_parts, line_merge, set_precision, union_all


DEFAULT_OUTPUT = (
    Path(__file__).resolve().parents[1]
    / 'notebooks' / 'basemap_assets' / 'nyc-citywide-streets.geojson.gz'
)
SOURCE = 'https://data.cityofnewyork.us/City-Government/LION/2v4z-66xt'
DEFAULT_DISPLAY = DEFAULT_OUTPUT.with_name('nyc-citywide-street-display.json')


def build_streets(archive, release):
    layer = f'/vsizip/{archive.resolve().as_posix()}/lion/lion.gdb'
    columns = ['Street', 'FeatureTyp', 'SegmentTyp', 'Carto_Display_Level', 'LBoro', 'RBoro']
    streets = gpd.read_file(layer, layer='lion', columns=columns, engine='pyogrio')
    # Keep physically mapped streets, alleys, and addressable paths. The
    # generic centerlines and faux links duplicate or connect divided roadbeds.
    streets = streets.loc[
        streets.FeatureTyp.isin({'0', '6', 'A', 'C', 'W'})
        & ~streets.SegmentTyp.isin({'G', 'F'})
        & streets.geometry.notna()
        & ~streets.geometry.is_empty
    ].copy()
    streets['borough'] = streets.LBoro.fillna(streets.RBoro).fillna(0).astype(int)
    streets['name'] = streets.Street.fillna('').str.strip().str.title()
    streets['road_class'] = np.where(streets.Carto_Display_Level.notna(), 'major', 'local')

    # Merge adjacent blocks of the same street to reduce the browser payload
    # and give OpenLayers continuous geometry for street labels.
    features = []
    borough_counts = Counter()
    for (borough, road_class, name), group in streets.groupby(['borough', 'road_class', 'name']):
        lines = union_all(group.geometry.to_numpy())
        merged = line_merge(lines) if lines.geom_type == 'MultiLineString' else lines
        for part in get_parts(merged):
            if part.geom_type == 'LineString' and not part.is_empty:
                features.append({'borough': borough, 'class': road_class, 'name': name, 'geometry': part})
                borough_counts[borough] += 1

    lines = gpd.GeoDataFrame(features, crs=streets.crs)
    # Simplify display geometry in the source CRS (ft), then round longitude
    # and latitude to six decimals for compact GeoJSON.
    lines.geometry = lines.geometry.simplify(2).to_crs(4326)
    lines.geometry = set_precision(lines.geometry.to_numpy(), 0.000001)
    if any(borough_counts[borough] <= 1000 for borough in range(1, 6)):
        raise ValueError('The LION street layer has insufficient coverage in one or more boroughs.')
    return {
        'type': 'FeatureCollection',
        'source': f'NYC Department of City Planning LION {release}',
        'source_url': SOURCE,
        'features': [
            {
                'type': 'Feature',
                'properties': {'name': name, 'class': road_class},
                'geometry': {
                    'type': 'LineString',
                    'coordinates': np.round(np.asarray(geometry.coords), 6).tolist(),
                },
            }
            for _, road_class, name, geometry in lines.itertuples(index=False, name=None)
            if not geometry.is_empty
        ],
    }


def build_overview(streets):
    # Bake the citywide view once. The browser can pan this image without
    # drawing every street segment again on each frame.
    projected = streets.to_crs(3857)
    west, south, east, north = projected.total_bounds + np.array([-100, -100, 100, 100])
    width = 1536
    meters_per_pixel = (east - west) / width
    height = int(np.ceil((north - south) / meters_per_pixel))
    south = north - height * meters_per_pixel
    overview = Image.new('RGBA', (width, height))
    draw = ImageDraw.Draw(overview)
    for road_type, color, line_width in (('local', '#d9d5ca', 2), ('major', '#bba98f', 4)):
        for line in projected.loc[projected['class'].eq(road_type)].geometry:
            x, y = np.asarray(line.coords).T
            pixels = list(zip((x - west) / meters_per_pixel, (north - y) / meters_per_pixel))
            draw.line(pixels, fill=color, width=line_width)
    buffer = BytesIO()
    overview.save(buffer, format='PNG', optimize=True)
    return {
        'extent': [west, south, east, north],
        'image': b64encode(buffer.getvalue()).decode('ascii'),
    }


def build_display(data):
    streets = gpd.GeoDataFrame.from_features(data['features'], crs=4326)
    # One detailed zoom level is enough for this local dataset. OpenLayers
    # scales the geometries at higher zooms without another copy of the tiles.
    detail_zoom = 13
    # Detailed roads load by viewport from the embedded Web Mercator tiles.
    with TemporaryDirectory() as work:
        directory = Path(work) / 'streets.mvt'
        pyogrio.write_dataframe(streets, directory, layer='street', driver='MVT', dataset_options={
            'MINZOOM': detail_zoom,
            'MAXZOOM': detail_zoom,
            'COMPRESS': 'YES',
            'SIMPLIFICATION': 0.75,
            'SIMPLIFICATION_MAX_ZOOM': 0.15,
            'BUFFER': 80,
        })
        tiles = {
            tile.relative_to(directory).with_suffix('').as_posix(): b64encode(tile.read_bytes()).decode('ascii')
            for tile in sorted(directory.rglob('*.pbf'))
        }
    if not tiles:
        raise ValueError('The detailed street tiles could not be built.')
    return {'overview': build_overview(streets), 'detailZoom': detail_zoom, 'tiles': tiles}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, nargs='?', help='NYC Planning LION file geodatabase ZIP')
    parser.add_argument('--release', help='LION release label, for example 26C')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--display-output', type=Path, default=DEFAULT_DISPLAY)
    parser.add_argument('--display-only', action='store_true', help='Build the display from the cached GeoJSON')
    args = parser.parse_args()
    if args.display_only:
        with gzip.open(args.output, 'rt', encoding='utf-8') as source:
            data = json.load(source)
    else:
        if args.archive is None or args.release is None:
            parser.error('Supply the LION archive and its release label, or use --display-only.')
        data = build_streets(args.archive, args.release)
        payload = json.dumps(data, separators=(',', ':')).encode('utf-8')
        args.output.write_bytes(gzip.compress(payload, compresslevel=6, mtime=0))
        print(f"Wrote {len(data['features']):,} street lines to {args.output}")
    display = build_display(data)
    args.display_output.write_text(json.dumps(display, separators=(',', ':')), encoding='utf-8')
    print(f"Wrote the citywide image and {len(display['tiles']):,} detail tiles to {args.display_output}")

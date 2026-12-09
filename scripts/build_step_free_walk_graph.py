"""Build the compact pedestrian graph used for the notebook's walking distances.

The input is the BBBike New York OpenStreetMap PBF extract. The cache preserves
route topology and the known barriers screened by this script. OSM comes from
volunteer mapping and unmapped barriers remain unknown.
"""

import argparse
import json
from pathlib import Path
import re

import numpy as np
import osmium
from pyproj import Transformer


ROOT = Path(__file__).resolve().parents[1]
SOURCE_URL = 'https://download.bbbike.org/osm/bbbike/NewYork/NewYork.osm.pbf'
BOUNDS = (-74.31, 40.44, -73.65, 41.0)
WALKABLE = {
    'footway', 'pedestrian', 'path', 'crossing', 'living_street', 'residential',
    'service', 'unclassified', 'tertiary', 'tertiary_link', 'secondary',
    'secondary_link', 'primary', 'primary_link', 'road', 'cycleway',
}
PEDESTRIAN_WAYS = {'footway', 'pedestrian', 'path', 'crossing', 'living_street'}
DENIED = {'no', 'private', 'customers', 'use_sidepath'}
OK_ON_FOOT = {'yes', 'designated', 'permissive', 'official'}
ROUGH = {'sand', 'mud', 'grass', 'gravel', 'fine_gravel', 'ground', 'dirt',
         'earth', 'unpaved', 'cobblestone', 'unhewn_cobblestone', 'pebblestone'}
BAD_SMOOTHNESS = {'very_bad', 'horrible', 'very_horrible', 'impassable'}
BLOCKED_KERBS = {'raised', 'high', 'yes'}
BLOCKED_BARRIERS = {'steps', 'step', 'stile', 'turnstile', 'kissing_gate', 'wall', 'fence', 'block'}


def steep_grade(value):
    match = re.fullmatch(r'([+-]?[0-9]+(?:[.,][0-9]+)?)\s*([%°])?', value.strip())
    if not match:
        return False
    grade = abs(float(match[1].replace(',', '.')))
    return grade > (4.76 if match[2] == '°' else 8.33)


def blocked(tags):
    wheelchair = tags.get('wheelchair', '')
    foot = tags.get('foot', '')
    access = tags.get('access', '')
    return (
        wheelchair in {'no', 'limited'} or foot in DENIED
        or (access in DENIED and foot not in OK_ON_FOOT and wheelchair not in OK_ON_FOOT)
        or tags.get('kerb', '') in BLOCKED_KERBS or tags.get('barrier', '') in BLOCKED_BARRIERS
        or tags.get('surface', '') in ROUGH or tags.get('smoothness', '') in BAD_SMOOTHNESS
        or steep_grade(tags.get('incline', ''))
    )


class WalkingExtract(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.barriers = set()
        self.node_index = {}
        self.coordinates = []
        self.pairs = {}
        self.filtered = 0

    def node(self, record):
        if len(record.tags) and blocked(record.tags) and record.location.valid():
            lon, lat = record.location.lon, record.location.lat
            if BOUNDS[0] <= lon <= BOUNDS[2] and BOUNDS[1] <= lat <= BOUNDS[3]:
                self.barriers.add(record.id)

    def way(self, record):
        tags = record.tags
        highway = tags.get('highway', '')
        if highway not in WALKABLE:
            return
        foot = tags.get('foot', '')
        wheelchair = tags.get('wheelchair', '')
        if (
            blocked(tags) or tags.get('indoor', '') == 'yes'
            or tags.get('access:conditional', '') or tags.get('foot:conditional', '')
            or tags.get('wheelchair:conditional', '')
            or (highway == 'cycleway' and foot not in OK_ON_FOOT and wheelchair not in OK_ON_FOOT)
        ):
            self.filtered += 1
            return
        # A separately mapped sidewalk is used as its own way. Local streets with
        # no sidewalk tag remain a street-level pedestrian proxy.
        sidewalk = tags.get('sidewalk', '')
        if highway not in PEDESTRIAN_WAYS and sidewalk in {'no', 'none', 'separate'} and foot not in OK_ON_FOOT:
            self.filtered += 1
            return
        mode = tags.get('oneway:foot', '')
        forward = mode not in {'-1', 'reverse'} and tags.get('foot:forward', '') not in DENIED
        reverse = mode not in {'yes', 'true', '1'} and tags.get('foot:backward', '') not in DENIED
        if not (forward or reverse):
            return

        previous = None
        for node in record.nodes:
            location = node.location
            if node.ref in self.barriers or not location.valid():
                previous = None
                continue
            lon, lat = location.lon, location.lat
            if not (BOUNDS[0] <= lon <= BOUNDS[2] and BOUNDS[1] <= lat <= BOUNDS[3]):
                previous = None
                continue
            existing = self.node_index.get(node.ref)
            if existing is None:
                existing = len(self.coordinates)
                self.node_index[node.ref] = existing
                self.coordinates.append((lon, lat))
            if previous is not None and previous != existing:
                a, b = sorted((previous, existing))
                direct, back = (forward, reverse) if previous == a else (reverse, forward)
                flag = int(direct) | (2 * int(back)) | (4 * int(highway in PEDESTRIAN_WAYS))
                self.pairs[a, b] = self.pairs.get((a, b), 0) | flag
            previous = existing


def build(pbf, output):
    extract = WalkingExtract()
    extract.apply_file(str(pbf), locations=True, idx='flex_mem')
    pairs = np.asarray(list(extract.pairs), dtype=np.int32)
    flags = np.fromiter(extract.pairs.values(), dtype=np.uint8)
    lon, lat = np.asarray(extract.coordinates).T
    projection = Transformer.from_crs(4326, 2263, always_xy=True)
    xy = np.column_stack(projection.transform(lon, lat))
    # Quantize to 0.25 ft; the stored distances will follow each way's segments.
    grid = np.rint(xy * 4).astype(np.int32)
    valid = np.any(grid[pairs[:, 0]] != grid[pairs[:, 1]], axis=1)
    pairs = pairs[valid]
    flags = flags[valid]
    used, indices = np.unique(pairs.ravel(), return_inverse=True)
    pairs = indices.reshape(-1, 2).astype(np.int32)
    metadata = {
        'source': SOURCE_URL,
        'license': 'OpenStreetMap contributors, Open Database License (ODbL)',
        'crs': 2263,
        'grid_per_ft': 4,
        'blocked_way_count': extract.filtered,
        'blocked_node_count': len(extract.barriers),
        'input': pbf.name,
    }
    assert pairs.shape[0] > 50000 and used.size > 50000
    np.savez_compressed(output, grid=grid[used], pairs=pairs, flags=flags, metadata=json.dumps(metadata))
    print(f'{len(used):,} nodes, {len(pairs):,} walkable segments, {extract.filtered:,} excluded ways')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pbf', type=Path, help='BBBike New York OpenStreetMap extract')
    parser.add_argument('--output', type=Path, default=ROOT / 'data/raw/nyc_step_free_walk_graph.npz')
    arguments = parser.parse_args()
    build(arguments.pbf, arguments.output)

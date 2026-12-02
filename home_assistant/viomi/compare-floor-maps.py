#!/usr/bin/env python3
"""Offline comparison of V8 cloud map geometry; no robot commands or writes.

Usage: compare-floor-maps.py REFERENCE.bin CANDIDATE.bin [CANDIDATE2.bin ...]
This is a geometry comparison, not proof of SLAM restoration. Geometry can
change during cleaning; map IDs, room labels and history are not identity.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import zlib

LIMIT = 32 * 1024 * 1024
MAX_DIM = 2048  # Bound memory used by coordinate sets.


def read_grid(raw):
    z = zlib.decompressobj()
    data = z.decompress(raw, LIMIT + 1)
    if len(data) > LIMIT or not z.eof or z.unused_data or len(data) < 8:
        raise ValueError('Invalid or oversized compressed map')
    flags, mid = struct.unpack_from('<II', data)
    if not flags & 2:
        raise ValueError('No image section in map')
    pos = 4 + (44 if flags & 1 else 0)
    if pos + 40 > len(data):
        raise ValueError('Truncated image header')
    image_id, = struct.unpack_from('<I', data, pos)
    h, w = struct.unpack_from('<II', data, pos + 12)
    if not (0 < w <= MAX_DIM and 0 < h <= MAX_DIM):
        raise ValueError('Unsupported image dimensions')
    grid = data[pos+40:pos+40+w*h]
    if len(grid) != w*h:
        raise ValueError('Truncated image grid')
    # Viomi's parser defines 0 as outside, 255 wall, 1 scan, 2 newly
    # discovered area, 10..59 room, 60..109 selected/cleaned room.
    # Do not silently include unrecognized cell types in the geometry.
    counts = Counter(grid)
    room_cells = Counter()
    for value, n in counts.items():
        if 10 <= value <= 109:
            room_cells[value if value < 60 else value - 50] += n
    floor = {(i % w, i // w) for i, p in enumerate(grid)
             if p in (1, 2) or 10 <= p <= 109}
    walls = {(i % w, i // w) for i, p in enumerate(grid) if p == 255}
    unknown = sum(n for p, n in counts.items()
                  if p not in (0, 1, 2, 255) and not 10 <= p <= 109)
    occupied = floor | walls
    if not occupied:
        raise ValueError('Empty map geometry')
    if len(occupied) > 500000:
        raise ValueError('Map exceeds geometry comparison limit')
    return {'header_map_id': mid, 'image_map_id': image_id,
            'grid_width': w, 'grid_height': h,
            'floor_cells': len(floor), 'wall_cells': len(walls),
            'unknown_cells': unknown, 'room_cells': dict(sorted(room_cells.items())),
            'raw_sha256': hashlib.sha256(raw).hexdigest(),
            'floor': floor, 'walls': walls, 'occupied': occupied}


def normalize(points, anchor):
    if not anchor:
        return set()
    minx = min(x for x, _ in anchor)
    miny = min(y for _, y in anchor)
    return {(x-minx, y-miny) for x, y in points}


def rotate(points, turns):
    if turns == 0:
        return points
    if turns == 1:
        return {(-y, x) for x, y in points}
    if turns == 2:
        return {(-x, -y) for x, y in points}
    return {(y, -x) for x, y in points}


def similarity(a, b):
    if not a or not b:
        return None
    n = len(a & b)
    return round(n / (len(a) + len(b) - n), 4)


def compare(a, b):
    # Remove global origin and allow quarter-turn rotations. This intentionally
    # does not assume that a near match means the robot loaded a saved map.
    base = {k: normalize(a[k], a['occupied']) for k in ('floor', 'walls', 'occupied')}
    scores = []
    for turns in range(4):
        anchor = rotate(b['occupied'], turns)
        cand = {k: normalize(rotate(b[k], turns), anchor) for k in base}
        scores.append({'rotation_degrees': 90*turns,
                       **{k: similarity(base[k], cand[k]) for k in base}})
    best = max(scores, key=lambda x: x['occupied'] if x['occupied'] is not None else -1)
    return {'same_raw_file': a['raw_sha256'] == b['raw_sha256'],
            'same_nonzero_image_id': a['image_map_id'] != 0 and a['image_map_id'] == b['image_map_id'],
            'same_original_grid_geometry': a['floor'] == b['floor'] and a['walls'] == b['walls'] and a['unknown_cells'] == b['unknown_cells'] == 0,
            'best_normalized_geometry': best,
            'all_rotations': scores,
            'same_room_cell_counts': a['room_cells'] == b['room_cells'],
            'restore_proven': False}


def report(a):
    return {k:v for k,v in a.items() if not isinstance(v, set)}


def load(path):
    with path.open('rb') as f:
        raw = f.read(LIMIT+1)
    if len(raw) > LIMIT:
        raise ValueError('Compressed map too large')
    return read_grid(raw)


def self_test():
    def fixture(points, mid, selected=False):
        w=h=12
        grid=bytearray(w*h)
        for x,y,p in points:
            grid[y*w+x]=p+50 if selected and 10<=p<=59 else p
        raw=struct.pack('<II', 2, mid)+bytes(8)+struct.pack('<II',h,w)+bytes(20)+grid
        return zlib.compress(raw)
    pts=[(2,2,255),(3,2,255),(3,3,10),(4,3,10),(4,4,10)]
    a=read_grid(fixture(pts,1)); b=read_grid(fixture(pts,2,True))
    assert compare(a,b)['same_original_grid_geometry']
    assert not compare(a,b)['same_raw_file']
    assert compare(a,b)['best_normalized_geometry']['occupied']==1
    c=read_grid(fixture([(8-y,x+1,p) for x,y,p in pts],3))
    assert compare(a,c)['best_normalized_geometry']['occupied']==1
    assert compare(a,c)['best_normalized_geometry']['walls']==1
    d=read_grid(fixture(pts+[(6,6,10)],4))
    assert compare(a,d)['best_normalized_geometry']['occupied']<1
    assert not compare(a,b)['restore_proven']
    try:
        read_grid(fixture(pts,1)[:-1])
    except ValueError:
        pass
    else:
        raise AssertionError('Accepted truncated stream')
    print('PASS: history-independent geometry, cleaned room normalization, rotation, changed layout, truncation')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('files', nargs='*', type=Path)
    p.add_argument('--self-test',action='store_true')
    args=p.parse_args()
    if args.self_test:
        self_test()
    if not args.files:
        if not args.self_test:
            p.error('Provide reference and candidate archives')
        return
    if len(args.files)<2:
        p.error('Provide at least two archives')
    reference=load(args.files[0])
    results=[]
    for path in args.files[1:]:
        candidate=load(path)
        results.append({'file':str(path),'map':report(candidate), 'comparison':compare(reference,candidate)})
    print(json.dumps({'reference':str(args.files[0]),'reference_map':report(reference),'candidates':results},indent=2))


if __name__=='__main__':
    main()

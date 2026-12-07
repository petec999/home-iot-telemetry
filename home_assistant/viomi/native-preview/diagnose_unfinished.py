#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Viomi V8 0017: read-only classification of finished and unfinished map files.

Compares an existing two-pass private diagnostic ZIP with a verified saved-floor
ZIP. No robot SSH, map write, navigation permission or restore operation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile

ROOT = Path('/config/viomi-map-manager')
CAPTURES = ROOT / 'evidence'
FLOORS = ROOT / 'floor-control'
MAGIC = b'\x93COccupancyGridMap2D\x05'
GRID = struct.Struct('<BII5f')
MAX_ARCHIVE = 10 * 1024 * 1024
MAX_MEMBER = 4 * 1024 * 1024
MAX_TOTAL = 18 * 1024 * 1024
MAX_FILES = 32
FILE = re.compile(r'(?:mnt/UDISK/log/(?:carto_slam\.data|unfinished_carto_slam\.data|resume_data\.info|unfinished_data\.info|customer_map_list_path\.plan|scheme_data\.info[1-9][0-9]{0,9})|mnt/UDISK/config/memory_map_specail\.ini)\Z')
SHORT = 'mnt/UDISK/log/'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def no_duplicate_pairs(items):
    out = {}
    for key, value in items:
        require(key not in out, 'Repeated manifest key')
        out[key] = value
    return out


def member_payload(z, info):
    require(info.file_size <= MAX_MEMBER and info.file_size >= 0 and
            info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
            'Unexpected archive member size or compression')
    with z.open(info) as handle:
        data = handle.read(MAX_MEMBER + 1)
    require(len(data) == info.file_size, 'Unexpected member length')
    return data


def read_evidence(path: Path):
    require(path.is_file() and not path.is_symlink() and
            0 < path.stat().st_size <= MAX_ARCHIVE, 'Unsafe evidence ZIP')
    with zipfile.ZipFile(path, 'r') as z:
        infos = z.infolist()
        require(len(infos) <= MAX_FILES + 1, 'Too many ZIP members')
        names = [entry.filename for entry in infos]
        require(len(names) == len(set(names)), 'Duplicate ZIP member')
        # The installed v0.16 collector stores the manifest under a metadata
        # prefix; standalone offline fixtures use a top-level manifest. Never
        # assume there is just one unverified path with a matching basename.
        # The v0.16 collector stores the manifest under a private namespace.
        # Its precise prefix is an archive-format detail, not a map identity.
        # Accept exactly one *bounded, relative* manifest ending in manifest.json;
        # never accept traversal paths, directories or multiple candidates.
        valid_manifest = re.compile(r'(?:[a-zA-Z0-9_.-]+/){0,6}[a-zA-Z0-9_.-]*manifest\.json\Z')
        manifest_names = [name for name in names if name.endswith('manifest.json')]
        require(len(manifest_names) == 1 and
                valid_manifest.fullmatch(manifest_names[0]) is not None and
                all(part not in ('.','..') for part in manifest_names[0].split('/')),
                'Expected one safe and unique native ZIP manifest')
        manifest_name = manifest_names[0]
        manifest = json.loads(member_payload(z, z.getinfo(manifest_name)),
                              object_pairs_hook=no_duplicate_pairs,
                              parse_constant=lambda v: (_ for _ in ()).throw(ValueError('Invalid JSON number')))
        require(type(manifest) is dict and
                manifest.get('format') == 'viomi-native-readonly-evidence-v1' and
                manifest.get('matching_read_passes') == 2,
                'Archive is not an independently matched native read')
        data = {}
        total = 0
        for info in infos:
            if info.filename == manifest_name:
                continue
            name = info.filename
            require(name.startswith('raw/') and FILE.fullmatch(name[4:]),
                    'Unexpected raw capture path')
            total += info.file_size
            require(total <= MAX_TOTAL, 'Oversized native evidence archive')
            data[name[4:]] = member_payload(z, info)
        require(len(data) >= 3, 'Incomplete capture has too few files')
        metadata = manifest.get('files', {})
        require(type(metadata) is dict, 'Invalid native file manifest')
        for key, desc in metadata.items():
            if key in data and type(desc) is dict:
                expected = desc.get('sha256')
                if expected is not None:
                    require(expected == sha(data[key]), 'Captured member hash mismatch')
        return {'archive_kind':'private_double_read', 'files':data,
                'capture_matches':2, 'file_count':len(data)}


def grid_meta(raw):
    require(raw is not None and raw.startswith(MAGIC) and len(raw) >= len(MAGIC) + GRID.size,
            'Unknown native grid header')
    bits, width, height, *frame = GRID.unpack_from(raw, len(MAGIC))
    require(bits == 8 and 0 < width <= 16384 and 0 < height <= 16384 and
            width * height <= 2_000_000, 'Invalid MRPT grid dimensions')
    offset = len(MAGIC) + GRID.size
    pixels = raw[offset:offset+width*height]
    require(len(pixels) == width*height and len(raw) >= offset+width*height,
            'Truncated MRPT grid')
    return {'size':[width,height], 'metric_frame':frame,
            'cells':pixels,'cells_sha256':sha(pixels)}


def state(files):
    has_finished = SHORT+'carto_slam.data' in files
    has_resume = SHORT+'resume_data.info' in files
    has_unfinished = SHORT+'unfinished_carto_slam.data' in files
    has_unfinished_resume = SHORT+'unfinished_data.info' in files
    if has_finished and has_resume:
        return 'finished_files_present' if not has_unfinished else 'finished_and_unfinished_files'
    if has_unfinished and has_unfinished_resume and not has_finished and not has_resume:
        return 'unfinished_only'
    return 'partial_or_mixed_files'


def catalogue(files):
    return sorted(name for name in files if re.fullmatch(r'mnt/UDISK/log/scheme_data\.info\d+',name))


def evaluate(current, saved, previous=None):
    c, s = current['files'], saved['files']
    require(SHORT+'carto_slam.data' in s and SHORT+'resume_data.info' in s,
            'Reference floor archive has no finished SLAM state')
    require(len(catalogue(s)) == 1, 'Reference must have exactly one native map scheme')
    status = state(c)
    ref = grid_meta(s[SHORT+'carto_slam.data'])
    grid_path = SHORT+('carto_slam.data' if SHORT+'carto_slam.data' in c else 'unfinished_carto_slam.data')
    live = grid_meta(c[grid_path]) if grid_path in c else None
    if live is not None:
        same_geometry = live['size'] == ref['size'] and live['metric_frame'] == ref['metric_frame']
        difference_count = sum(a!=b for a,b in zip(live['cells'],ref['cells'])) if same_geometry else None
        fraction = round(difference_count / len(ref['cells']),6) if same_geometry else None
    else:
        same_geometry=difference_count=fraction=None
    scheme_names=catalogue(c)
    scheme_same = scheme_names == catalogue(s)
    scheme_bytes_same = (scheme_same and len(scheme_names)==1 and
                         c.get(scheme_names[0]) == s.get(scheme_names[0]))
    catalog_same = c.get(SHORT+'customer_map_list_path.plan') == s.get(SHORT+'customer_map_list_path.plan')
    previous_status = state(previous['files']) if previous is not None else None
    previous_grid_same = None
    if previous is not None and grid_path in previous['files'] and grid_path in c:
        previous_grid_same = sha(previous['files'][grid_path]) == sha(c[grid_path])
    # Never authorize navigation from an archive-only test, including when
    # the current MRPT pixels are byte-identical to the saved finished grid.
    result = {
        'format':'viomi-native-slam-lifecycle-diagnostic-v1',
        'current_files_state':status,
        'prior_snapshot_state':previous_status,
        'prior_grid_unchanged':previous_grid_same,
        'double_read_captured':current['capture_matches']==2,
        'saved_copy_has_finished_files':state(s).startswith('finished'),
        'map_catalog_equal_to_saved':catalog_same,
        'scheme_filename_equal_to_saved':scheme_same,
        'scheme_contents_equal_to_saved':scheme_bytes_same,
        'grid_metric_frame_equal_to_saved':same_geometry,
        'different_grid_cells_from_saved':difference_count,
        'fraction_grid_cells_different':fraction,
        'can_confirm_current_map':False,
        'can_trigger_floor_restore':False,
        'can_start_cleaning':False,
        'robot_commands_sent':0,
        'map_files_written':0,
        'next_action':'observe_finished_checkpoint_no_unverified_restore'
    }
    require(status in {'unfinished_only','finished_files_present',
                       'finished_and_unfinished_files','partial_or_mixed_files'},
            'Unknown native file state')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current',type=Path,
                        help='Private native evidence ZIP; defaults to latest candidate archive')
    parser.add_argument('--previous',type=Path,
                        help='Optional previously captured native evidence ZIP')
    parser.add_argument('--floor',choices=('parter','pietro'),default='parter')
    args=parser.parse_args()
    current=args.current
    if current is None:
        candidates=sorted(CAPTURES.glob('candidate-*-native.zip'))
        require(bool(candidates),'No native diagnostic captures')
        current=candidates[-1]
    require(current.parent.resolve()==CAPTURES.resolve() and
            current.name.startswith('candidate-') and current.name.endswith('-native.zip'),
            'Only known private evidence archive paths are allowed')
    saved=FLOORS/(args.floor+'.zip')
    c=read_evidence(current)
    s=read_evidence(saved)
    if args.previous is not None:
        require(args.previous.parent.resolve()==CAPTURES.resolve(),
                'Previous capture must come from private evidence directory')
        p=read_evidence(args.previous)
    else:
        p=None
    report=evaluate(c,s,p)
    print(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,RuntimeError,zipfile.BadZipFile) as exc:
        raise SystemExit('ERROR: '+str(exc)) from None

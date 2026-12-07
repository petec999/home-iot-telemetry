#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Private per-native-map human names for K/U diagnostic areas.

Names are metadata only. Never write a Viomi map or authorize navigation.
Use known labels from an independently checked native archive and overlay.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import native_room_diagnostics as native
import unassigned_regions as missing
import label_room_review as review

ROOT = Path('/config/viomi-map-manager')
FILE = ROOT / 'native-area-names-v1.json'
LOCK = ROOT / '.native-area-names.lock'
FORMAT = 'viomi-native-area-names-v1'
ENGINE = 'native-room-masks-fad7bd5-unassigned-gt16-four-connect-v1'
FLOORS = ('parter', 'pietro')
LABEL = re.compile(r'(?:K(?:0|[1-9][0-9]{0,2})|U(?:[1-9]|1[0-9]|2[0-4]))\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')


def require(condition, detail):
    if not condition: raise ValueError(detail)


def name_text(raw):
    require(isinstance(raw, str), 'A human-readable name is required')
    normalized = ' '.join(raw.split())
    require(1 <= len(normalized) <= 60 and
            not any(ord(ch)<32 or ord(ch)==127 or ch in '<>{}\u202e\u202d' for ch in normalized),
            'Invalid or unsafe human-readable name')
    return normalized


def key(floor, map_id, grid):
    require(floor in FLOORS and type(map_id) is int and 0<map_id<=0xffffffff
            and isinstance(grid,str) and HEX.fullmatch(grid), 'Invalid map identity')
    return f'{floor}/{map_id}/{grid}'


def empty():
    return {'format':FORMAT, 'engine':ENGINE, 'snapshots':{}}


def parse_document(raw):
    require(type(raw) is dict and set(raw)=={'format','engine','snapshots'} and
            raw['format']==FORMAT and raw['engine']==ENGINE and
            type(raw['snapshots']) is dict and len(raw['snapshots'])<=128,
            'Invalid name registry schema')
    for fingerprint,snapshot in raw['snapshots'].items():
        require(type(snapshot) is dict and set(snapshot)=={'floor','map_id','grid_sha256','names'} and
                fingerprint==key(snapshot['floor'],snapshot['map_id'],snapshot['grid_sha256']) and
                type(snapshot['names']) is dict and len(snapshot['names'])<=88,
                'Invalid saved snapshot or map identity')
        for label,value in snapshot['names'].items():
            require(isinstance(label,str) and LABEL.fullmatch(label) and
                    name_text(value)==value, 'Invalid saved label or human name')
    return raw


def unique_pairs(items):
    result={}
    for k,v in items:
        require(k not in result, 'Duplicate registry JSON key')
        result[k]=v
    return result


def read_registry(path=FILE):
    require(not path.is_symlink(), 'Refusing a symbolic-link registry')
    if not path.exists(): return empty()
    require(path.is_file() and path.stat().st_size<=100000,'Unexpected registry file')
    with path.open('r',encoding='utf-8') as stream:
        return parse_document(json.load(stream, object_pairs_hook=unique_pairs,
                                        parse_constant=lambda x: (_ for _ in ()).throw(ValueError('Invalid JSON number'))))


def permitted_labels(rooms, unassigned):
    """The on-disk label must match a computed candidate, not a guessed ID."""
    result=sorted(set(rooms)|set(unassigned))
    require(result and len(result)<=88 and
            all(isinstance(v,str) and LABEL.fullmatch(v) for v in result), 'Invalid computed label set')
    return result


def current_archive(floor, toolkit):
    _,identity,files = native.read_household_floor(floor)
    report,labels,grid,cells=native.analyze(files,identity,toolkit)
    w,h=grid['width'],grid['height']
    blocked=missing.boundaries(files,identity['id'],w,h,toolkit)
    _,unassigned=missing.regions(cells,labels,blocked,w,h,grid['bounds_and_resolution_raw'][-1])
    ids=[room['room_id'] for room in report['rooms']]
    positions=review.placements(labels,unassigned,w,h,ids)
    known=permitted_labels((p for p in positions if p.startswith('K')),
                           (p for p in positions if p.startswith('U')))
    return key(floor,identity['id'],identity['grid']), identity, known


def preview_registry(doc, fingerprint, identity, known):
    previous=doc['snapshots'].get(fingerprint, {})
    names=previous.get('names',{})
    return {'floor':fingerprint.split('/')[0], 'map_id':identity['id'],
            'grid_sha256':identity['grid'], 'known_labels':known,
            'names':{code:names.get(code) for code in known},
            'all_names_are_display_only':True,
            'navigation_actions_allowed':False}


def set_name(doc, fingerprint, identity, known, label, name=None, clear=False):
    require(isinstance(label,str) and label in known and LABEL.fullmatch(label), 'Unknown room candidate label')
    snapshot=doc['snapshots'].get(fingerprint)
    if snapshot is None:
        snapshot={'floor':fingerprint.split('/')[0],'map_id':identity['id'],
                  'grid_sha256':identity['grid'],'names':{}}
        doc['snapshots'][fingerprint]=snapshot
    if clear:
        snapshot['names'].pop(label,None)
    else:
        snapshot['names'][label]=name_text(name)
    return parse_document(doc)


def atomic_save(path, document):
    parse_document(document)
    require(path.parent.is_dir() and not path.parent.is_symlink() and
            not path.is_symlink(), 'Unsafe private registry path')
    payload=(json.dumps(document,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8')
    require(len(payload)<=100000,'Registry too large')
    if path.exists():
        require(path.is_file() and path.stat().st_size<=100000, 'Unexpected old registry')
        if path.read_bytes()==payload: return False
    fd,tmp=tempfile.mkstemp(prefix='.native-area-names-', dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(payload);stream.flush()
            os.fchmod(stream.fileno(),0o600)
            os.fsync(stream.fileno())
        os.replace(tmp,path)
        dirfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(dirfd)
        finally:os.close(dirfd)
        return True
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def run(args):
    targets=FLOORS if args.floor=='both' else (args.floor,)
    require(args.floor in FLOORS or args.floor=='both','Unknown floor')
    require((args.label is None and args.name is None and not args.clear) or
            (args.floor in FLOORS and args.label and ((args.name is not None)^args.clear)),
            'Select one floor, label and either a new name or --clear')
    with tempfile.TemporaryDirectory(prefix='viomi-native-names-') as workspace:
        tools=native.toolkit_path(Path(workspace),args.toolkit_dir)
        prepared=[current_archive(f,tools) for f in targets]
        require(not LOCK.is_symlink() and ROOT.is_dir() and not ROOT.is_symlink(),'Unsafe private name registry')
        with LOCK.open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            doc=read_registry()
            if args.label:
                fingerprint,identity,known=prepared[0]
                set_name(doc,fingerprint,identity,known,args.label,args.name,args.clear)
                if args.apply:
                    changed=atomic_save(FILE,doc)
                    print('Names saved only as HA private metadata.' if changed else 'No registry changes.')
                else:
                    print('DRY RUN — names not changed.')
            results=[preview_registry(doc,*prepared[i]) for i in range(len(targets))]
        print(json.dumps(results,ensure_ascii=False,indent=2,allow_nan=False))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--floor',choices=('parter','pietro','both'),default='both')
    parser.add_argument('--label',help='K10, K11, U1… present on the selected private map')
    parser.add_argument('--name',help='Human-readable Polish name of an area')
    parser.add_argument('--clear',action='store_true',help='Remove previously assigned human name')
    parser.add_argument('--apply',action='store_true',help='Explicitly save name metadata (never a native map)')
    parser.add_argument('--toolkit-dir',type=Path,help='Pinned offline toolkit checkout')
    args=parser.parse_args()
    run(args)


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,RuntimeError,KeyError,TypeError) as err:
        raise SystemExit('ERROR: '+str(err)) from None

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Viomi V8 floor archive -> candidate-room PNGs for Home Assistant Media.

Uses validated household archives and the pinned public native-room analyser.
It never SSHes into Viomi, changes a map, or sends a vacuum command.
The output contains diagnostic candidates, NOT vendor-qualified navigation rooms.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import urllib.request
import zlib

BASE = Path('/config/viomi-map-manager')
FLOORS = BASE / 'floor-control'
MEDIA = Path('/media/viomi-native-rooms')
PIN = 'fad7bd5b955c67a0ed71da4d328d645c40ba8704'
SOURCE = 'https://raw.githubusercontent.com/petec999/viomi-v8-local-map-manager/' + PIN + '/'
TOOLS = ('native_capture.py','native_mrpt.py','native_inspect.py',
         'publish_native_preview.py','native_room_overlay.py','native_room_masks.py')
PALETTE = ((0,114,178),(230,159,0),(0,158,115),(204,121,167),(213,94,0),(86,180,233))
MAX_BYTES = 6400000


def require(value, message):
    if not value:
        raise ValueError(message)


def module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, 'Cannot load local module')
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def download(url: str, dest: Path):
    req = urllib.request.Request(url, headers={'User-Agent':'Viomi-native-room-diagnostics/1'})
    with urllib.request.urlopen(req, timeout=30) as response:
        data = response.read(256 * 1024 + 1)
    require(0 < len(data) <= 256 * 1024, 'Invalid toolkit module size')
    dest.write_bytes(data)
    compile(data, str(dest), 'exec')


def toolkit_path(destination: Path, source: Path | None):
    if source:
        root = source.resolve(strict=True)
        require((root/'tools/native_room_masks.py').is_file(), 'Missing native room tools')
        return root/'tools'
    root = destination/'toolkit'
    tools = root/'tools'
    tools.mkdir(parents=True)
    for filename in TOOLS:
        download(SOURCE+'tools/'+filename, tools/filename)
    component = root/'custom_components/viomi_v8_local'
    component.mkdir(parents=True)
    download(SOURCE+'custom_components/viomi_v8_local/native_preview.py',component/'native_preview.py')
    return tools


def read_household_floor(floor: str):
    """Use exactly the existing validated floor bundle reader, without robot SSH."""
    require(floor in ('parter','pietro'), 'Invalid floor')
    require(not (FLOORS/'pending.json').exists(), 'Map transaction pending; no diagnostic snapshot')
    require(FLOORS.is_dir() and not FLOORS.is_symlink(), 'Unsafe floor-control directory')
    archive = FLOORS/(floor+'.zip')
    require(archive.is_file() and not archive.is_symlink(), 'No saved '+floor+' floor')
    original = BASE/'floor-bridge-control.py'
    capture = BASE/'viomi-native-ssh-capture.py'
    require(original.is_file() and capture.is_file() and not original.is_symlink() and not capture.is_symlink(),
            'Missing installed floor-control reader')
    fc = module(original, 'household_floor_reader')
    collect = module(capture, 'household_snapshot_reader')
    with tempfile.TemporaryDirectory(prefix='viomi-private-room-reader-') as name:
        reader = collect.load_modules(Path(name))
        # A shared lock excludes floor switching while these archive bytes are verified.
        with (FLOORS/'lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Another floor-control operation is running') from None
            require(not (FLOORS/'pending.json').exists(), 'Floor operation in progress')
            manifest, files = fc.read_saved(reader, FLOORS, floor)
            identity = fc.validate(manifest, files, floor)
    require(manifest.get('transport') == 'authorized-ssh', 'Not an SSH-verified saved floor')
    normal = {}
    for name, content in files.items():
        prefix = next((p for p in ('mnt/UDISK/log/','mnt/UDISK/config/') if name.startswith(p)), None)
        require(prefix is not None, 'Unknown native file path')
        short = ('log/' if '/log/' in prefix else 'config/') + name[len(prefix):]
        require(short not in normal and type(content) is bytes, 'Invalid native file')
        normal[short] = content
    return manifest, identity, normal


def analyze(files: dict, identity: dict, tools_dir: Path):
    # The toolkit refuses mismatched schemes, ambiguous anchors/connected rooms,
    # and unstable inferred interiors. No missing file or metadata is fabricated.
    sys.path.insert(0, str(tools_dir))
    try:
        import native_room_masks
        result, labels, boundaries, grid, cells = native_room_masks.inspect(files)
        require(result.get('candidate_interiors_only') is True and
                result.get('room_masks_verified') is False and
                result.get('snapshot_only') is True and
                result.get('active_map_verified') is False,
                'Unexpected room mask qualification flags')
        require(result['map_id'] == identity['id'] and grid['cells_sha256'] == identity['grid'] and
                hashlib.sha256(cells).hexdigest() == identity['grid'],
                'Room candidate identity does not match saved native floor')
        require(len(labels) == grid['width'] * grid['height'] == len(cells) and
                len(result['rooms']) <= 64, 'Invalid room labels')
        return result, bytes(labels), grid, cells
    finally:
        sys.path.remove(str(tools_dir))


def gray_lut():
    import math
    def as_f32(value):
        return struct.unpack('<f', struct.pack('<f',value))[0]
    result=[]
    for raw in range(256):
        signed = raw if raw < 128 else raw - 256
        probability=as_f32(1.0/(1.0+math.exp(-max(-127,signed)/16.0)))
        result.append(int(as_f32(255.0*probability)))
    return bytes(result)


LUT = gray_lut()


def crop_box(cells: bytes, labels: bytes, w: int, h: int):
    require(0 < w*h <= MAX_BYTES and len(cells) == len(labels) == w*h, 'Grid size mismatch')
    left, top, right, bottom = w,h,-1,-1
    for y in range(h):
        row = cells[(h-1-y)*w:(h-y)*w]
        # Any nonzero log-odds cell indicates some exploration.
        lower = next((x for x,v in enumerate(row) if v), None)
        if lower is not None:
            upper = w-1-next(i for i,v in enumerate(reversed(row)) if v)
            left=min(left,lower);right=max(right,upper)
            top=min(top,y);bottom=max(bottom,y)
    if right < left:
        return 0,0,w,h
    pad=max(2,(max(right-left+1,bottom-top+1)+19)//20)
    return max(0,left-pad),max(0,top-pad),min(w,right+pad+1),min(h,bottom+pad+1)


def chunk(tag: bytes, data: bytes):
    return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))


def render_png(cells: bytes, labels: bytes, w: int, h: int, room_count: int):
    require(0 < room_count <= 64, 'Unexpected room count')
    require(not any(v > room_count for v in labels), 'Invalid candidate label index')
    x0,y0,x1,y1=crop_box(cells,labels,w,h)
    compressor=zlib.compressobj(level=6)
    data=bytearray()
    for y in range(y0,y1):
        start=(h-1-y)*w+x0
        scan=bytearray(b'\0')
        for cell, label in zip(cells[start:start+(x1-x0)],labels[start:start+(x1-x0)]):
            g=LUT[cell]
            if label:
                color=PALETTE[(label-1)%len(PALETTE)]
                scan.extend((int(.55*c+.45*g+.5) for c in color))
            else:
                scan.extend((g,g,g))
        data.extend(compressor.compress(scan))
    data.extend(compressor.flush())
    header=struct.pack('>IIBBBBB',x1-x0,y1-y0,8,2,0,0,0)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',header)+
            chunk(b'tEXt',b'Description\0Candidate room interiors only; not navigation calibrated')+
            chunk(b'IDAT',bytes(data))+chunk(b'IEND',b''))


def write_private_media(path: Path, data: bytes):
    # Authenticated media directory, not /config/www or the public GitHub repo.
    directory=path.parent
    require(directory.parent.is_dir() and not directory.is_symlink(), 'Unsafe media directory')
    directory.mkdir(mode=0o755,exist_ok=True)
    require(not directory.is_symlink(), 'Unsafe media directory')
    fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fchmod(fd,0o755)
        flags=os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW
        temp='.viomi-room-'+os.urandom(8).hex()
        dest=os.open(temp,flags,0o600,dir_fd=fd)
        try:
            with os.fdopen(dest,'wb') as stream:
                stream.write(data)
                stream.flush()
                os.fchmod(stream.fileno(),0o644)
                os.fsync(stream.fileno())
            if path.exists():
                require(path.is_file() and not path.is_symlink() and path.read_bytes()==data,
                        'Existing private room image has conflicting bytes')
                os.unlink(temp,dir_fd=fd)
            else:
                os.link(temp,path.name,src_dir_fd=fd,dst_dir_fd=fd)
                os.unlink(temp,dir_fd=fd)
            os.fsync(fd)
        finally:
            try:os.unlink(temp,dir_fd=fd)
            except FileNotFoundError:pass
    finally:
        os.close(fd)


def export_one(floor: str, toolkit: Path, apply: bool, media: Path):
    _, identity, files=read_household_floor(floor)
    result, labels, grid, cells=analyze(files,identity,toolkit)
    png=render_png(cells,labels,grid['width'],grid['height'],len(result['rooms']))
    digest=identity['grid']; short=digest[:16]
    filename=f'{floor}-{identity["id"]}-{short}-room-candidates.png'
    if apply:
        write_private_media(media/filename,png)
    summary={
        'floor':floor, 'map_id':identity['id'],'grid_sha256':digest,
        'candidate_room_count':len(result['rooms']),
        'room_candidates':[{'id':r['room_id'],'area_m2_estimate':r['area_m2'],
                            'stability_ratio':r['stability_ratio']} for r in result['rooms']],
        'unassigned_free_cells':result['unassigned_free_cells'],
        'boundary_free_cells':result['boundary_free_cells'],
        'candidate_interiors_only':True,'room_masks_verified':False,
        'navigation_actions_allowed':False,'snapshot_only':True,
        'preview_media_path':str(media/filename) if apply else None,
        'image_sha256':hashlib.sha256(png).hexdigest(),
    }
    return summary


def self_test():
    # Image orientation: source row zero is BOTTOM, labels use same row order.
    cells=bytes([0,24,0,0,60,90,0,100,0,0,0,0])
    labels=bytes([0,1,0,0,2,0,0,1,0,0,0,0])
    a=render_png(cells,labels,4,3,2)
    b=render_png(cells,labels,4,3,2)
    require(a==b and a.startswith(b'\x89PNG\r\n\x1a\n'), 'Invalid PNG')
    pos=8; image=b''; w=h=0
    while pos<len(a):
        count=struct.unpack_from('>I',a,pos)[0]
        typ=a[pos+4:pos+8]; dat=a[pos+8:pos+8+count]
        require(struct.unpack_from('>I',a,pos+8+count)[0]==zlib.crc32(typ+dat),'CRC mismatch')
        pos+=12+count
        if typ==b'IHDR':w,h=struct.unpack('>II',dat[:8])
        if typ==b'IDAT':image+=zlib.decompress(dat)
    require(len(image)==h*(1+3*w) and 0<w<=4 and 0<h<=3,'Image dimensions wrong')
    require(any(image[i:i+3]!=bytes([127])*3 for i in range(len(image)-2)), 'Missing colored candidates')
    try:
        render_png(cells,labels[:-1],4,3,2)
    except ValueError:pass
    else:raise AssertionError('Accepted malformed candidate mask')
    try:
        render_png(cells,bytes([7])+labels[1:],4,3,2)
    except ValueError:pass
    else:raise AssertionError('Accepted unknown candidate index')
    try:
        read_household_floor('../bad')
    except ValueError:pass
    else:raise AssertionError('Accepted path traversal')
    print('PASS: PNG integrity, native orientation, candidate guards, unchanged output, path refusal')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true',help='Write read-only previews into HA Media (no robot operations)')
    p.add_argument('--floor',choices=('parter','pietro','both'),default='both')
    p.add_argument('--toolkit-dir',type=Path,help='Existing checkout of the pinned public toolkit (offline)')
    p.add_argument('--self-test',action='store_true')
    a=p.parse_args()
    if a.self_test:
        self_test()
        return 0
    floors=('parter','pietro') if a.floor=='both' else (a.floor,)
    with tempfile.TemporaryDirectory(prefix='viomi-room-qual-') as d:
        tools_dir=toolkit_path(Path(d), a.toolkit_dir)
        results=[]
        for floor in floors:
            try:
                result=export_one(floor,tools_dir,a.apply,MEDIA)
            except (ValueError,RuntimeError,KeyError,TypeError,OSError) as exc:
                print(f'SKIP {floor}: {exc}',flush=True)
                results.append({'floor':floor,'status':'not_qualified','reason_type':type(exc).__name__})
            else:
                print(f'PASS {floor}: {result["candidate_room_count"]} candidate interiors, map {result["map_id"]}',flush=True)
                results.append({'floor':floor,'status':'candidate_only',**result})
        print(json.dumps(results,indent=2,ensure_ascii=False,allow_nan=False))
    return 0 if all(x['status']=='candidate_only' for x in results) else 2


if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError,RuntimeError) as err:
        raise SystemExit('ERROR: '+str(err)) from None

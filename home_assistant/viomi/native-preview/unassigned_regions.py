#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Viomi V8: identify contiguous UNASSIGNED free-space candidates.

Input: locally saved, verified parter/pietro ZIPs. Output: diagnostic hatched PNGs
in HA Media plus a private terminal summary. No robot calls or map writes.

Connected unassigned space is NOT a room and MUST NOT be used for navigation.
"""
from __future__ import annotations

from collections import deque
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import zlib

import native_room_diagnostics as native

MAX_TOTAL_CELLS = 2_000_000
MIN_AREA_M2 = 0.50
MAX_MARKED_REGIONS = 12
MISSING_PALETTE = ((226, 31, 113), (154, 60, 209), (242, 64, 46),
                   (191, 55, 169), (210, 77, 18), (166, 0, 100))


def require(ok: bool, message: str):
    if not ok:
        raise ValueError(message)


def boundaries(files: dict, map_id: int, w: int, h: int, toolkit: Path):
    """Use same opaque 5-byte packed boundary records used in native_room_masks."""
    sys.path.insert(0, str(toolkit))
    try:
        import native_mrpt
        scheme = native_mrpt.scheme_file(files['log/scheme_data.info'+str(map_id)], include_area_cells=True)
    finally:
        sys.path.remove(str(toolkit))
    require(0 < w*h <= MAX_TOTAL_CELLS, 'Grid exceeds bound')
    blocked = bytearray(w*h)
    total = 0
    for area in scheme['areas']:
        packed = area['packed_cells']
        raw = packed.get('raw')
        total += packed['count']
        require(type(raw) is bytes and len(raw)==packed['count']*5 and total<=200000,
                'Unknown native area record')
        for x,y,_ in struct.iter_unpack('<hhb',raw):
            require(0 <= x < w and 0 <= y < h, 'Boundary outside current grid')
            blocked[y*w+x]=1
    return blocked


def regions(cells: bytes, room_labels: bytes, blocked: bytes, w: int, h: int,
            resolution_m: float, min_area_m2: float = MIN_AREA_M2,
            max_regions: int = MAX_MARKED_REGIONS):
    """Four-connected free/unassigned components at the existing >16 threshold.

    This is connectivity, not segmentation into physical rooms. Reconstructs
    *none* of the unknown doorway/barrier semantics.
    """
    require(0<w*h<=MAX_TOTAL_CELLS and len(cells)==len(room_labels)==len(blocked)==w*h,
            'Array size mismatch')
    require(0 < resolution_m < 0.5 and 0.05<=min_area_m2<=100 and
            0<max_regions<=24, 'Invalid diagnostic thresholds')
    for flag in blocked:
        require(flag in (0,1),'Boundary is not boolean')
    min_count=max(1,int(min_area_m2 / (resolution_m*resolution_m) + 0.999999))
    seen=bytearray(w*h)
    all_comp=[]
    tested_unassigned=0
    for start in range(w*h):
        if seen[start] or blocked[start] or room_labels[start] or not 16<cells[start]<128:
            continue
        seen[start]=1
        queue=deque([start]);members=[]
        minx=w;maxx=-1;miny=h;maxy=-1
        strong=0
        while queue:
            p=queue.popleft();members.append(p)
            x=p%w;y=p//w
            minx=min(minx,x);maxx=max(maxx,x);miny=min(miny,y);maxy=max(maxy,y)
            if cells[p] >32:strong+=1
            for n in ((p-1 if x else -1), (p+1 if x<w-1 else -1),
                      (p-w if y else -1),(p+w if y<h-1 else -1)):
                if n>=0 and not seen[n] and not blocked[n] and not room_labels[n] and 16<cells[n]<128:
                    seen[n]=1
                    queue.append(n)
        tested_unassigned+=len(members)
        if len(members)>=min_count:
            all_comp.append((len(members),strong,(minx,h-maxy-1,maxx+1,h-miny),members))
    all_comp.sort(key=lambda t:(-t[0],t[2][1],t[2][0]))
    marked=bytearray(w*h)
    summary=[]
    for i,(size,strong,box,members) in enumerate(all_comp[:max_regions],1):
        for p in members: marked[p]=i
        summary.append({'candidate_id':'U'+str(i),'cells':size,
                        'area_m2_estimate':round(size*resolution_m**2,3),
                        'strong_probability_fraction':round(strong/size,3),
                        'image_bbox_pixels':list(box),
                        'connected_free_space_not_verified_room':True})
    return {
        'threshold_free_logodds':16,
        'min_area_m2':min_area_m2,
        'all_eligible_unassigned_cells':tested_unassigned,
        'unassigned_area_m2_estimate':round(tested_unassigned*resolution_m**2,3),
        'large_component_count':len(all_comp),
        'displayed_component_count':len(summary),
        'rooms_unverified':True,
        'navigation_actions_allowed':False,
        'candidates':summary
    },bytes(marked)


def render_png(cells: bytes, room_labels: bytes, missing_labels: bytes, w: int, h: int):
    """Keep the old room colors, hatch unassigned free regions in magenta/violet.

    Underlying native cells are untouched. All remaining cells retain the
    standard MRPT grayscale, including boundary cells and unknown gray.
    """
    require(0<w*h<=MAX_TOTAL_CELLS and len(cells)==len(room_labels)==len(missing_labels)==w*h,
            'Render arrays mismatch')
    require(not any(n>MAX_MARKED_REGIONS for n in missing_labels), 'Invalid region index')
    require(not any(missing_labels[i] and room_labels[i] for i in range(w*h)),
            'Unassigned mask overlaps an existing room')
    x0,y0,x1,y1=native.crop_box(cells,room_labels,w,h)
    require(x1>x0 and y1>y0, 'Invalid crop')
    compressor=zlib.compressobj(level=6)
    data=bytearray()
    for row in range(y0,y1):
        y=h-1-row
        line=bytearray(b'\0')
        for x in range(x0,x1):
            i=y*w+x; g=native.LUT[cells[i]]
            if room_labels[i]:
                color=native.PALETTE[(room_labels[i]-1)%len(native.PALETTE)]
                rgb=tuple(int(.55*c+.45*g+.5) for c in color)
            elif missing_labels[i]:
                color=MISSING_PALETTE[(missing_labels[i]-1)%len(MISSING_PALETTE)]
                # Explicit hatching distinguishes unqualified free-space from
                # the solid room candidate colors, also in low saturation.
                alpha=.80 if (x+y)%11<4 else .60
                rgb=tuple(int(alpha*c+(1-alpha)*g+.5) for c in color)
            else:
                rgb=(g,g,g)
            line.extend(rgb)
        data.extend(compressor.compress(line))
    data.extend(compressor.flush())
    header=struct.pack('>IIBBBBB',x1-x0,y1-y0,8,2,0,0,0)
    return (b'\x89PNG\r\n\x1a\n'+native.chunk(b'IHDR',header)+
            native.chunk(b'tEXt',b'Description\0Hatched U=unassigned connected free-space; NOT verified room')+
            native.chunk(b'IDAT',bytes(data))+native.chunk(b'IEND',b''))


def export_one(floor: str, tools: Path, apply: bool, media: Path):
    _,identity,files=native.read_household_floor(floor)
    report, labels, grid, cells=native.analyze(files,identity,tools)
    w=grid['width'];h=grid['height'];scheme_res=grid['bounds_and_resolution_raw'][-1]
    require(type(scheme_res) in (float,int) and 0<scheme_res<0.5, 'Invalid grid resolution')
    blocked=boundaries(files,identity['id'],w,h,tools)
    summary,missing=regions(cells,labels,blocked,w,h,scheme_res)
    image=render_png(cells,labels,missing,w,h)
    name=f'{floor}-{identity["id"]}-{identity["grid"][:16]}-unassigned-diagnostic.png'
    if apply:native.write_private_media(media/name,image)
    return {'floor':floor, 'map_id':identity['id'],
            'native_grid_sha256':identity['grid'],
            'known_room_candidate_count':len(report['rooms']),
            **summary,
            'image_sha256':hashlib.sha256(image).hexdigest(),
            'media_file':str(media/name) if apply else None}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--floor',choices=('parter','pietro','both'),default='both')
    p.add_argument('--toolkit-dir',type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='viomi-missing-diagnostic-') as name:
        tools=native.toolkit_path(Path(name),args.toolkit_dir)
        result=[]
        for floor in (('parter','pietro') if args.floor=='both' else (args.floor,)):
            try:
                out=export_one(floor,tools,args.apply,native.MEDIA)
            except (ValueError,RuntimeError,KeyError,TypeError,OSError) as exc:
                print(f'SKIP {floor}: {exc}',flush=True)
                result.append({'floor':floor,'status':'not_qualified','reason_type':type(exc).__name__})
            else:
                print(f'PASS {floor}: {out["large_component_count"]} large unassigned components; '
                      f'{out["unassigned_area_m2_estimate"]} m² estimated total free unassigned',flush=True)
                result.append({'floor':floor,'status':'diagnostic_only',**out})
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        return 0 if all(x['status']=='diagnostic_only' for x in result) else 2


if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,RuntimeError,OSError) as exc:
        raise SystemExit('ERROR: '+str(exc)) from None

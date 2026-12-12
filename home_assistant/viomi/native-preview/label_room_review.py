#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Label candidate rooms K<device-id> and unassigned regions U1, U2... in private HA Media.

Visual review only. Labels are valid ONLY for their own validated native ZIP
and its grid checksum. No map write, vacuum commands or navigation calibration.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import zlib

import native_room_diagnostics as native
import unassigned_regions as missing

GLYPHS = {
 "K":("10001","10010","10100","11000","10100","10010","10001"),
 "U":("10001","10001","10001","10001","10001","10001","01110"),
 "0":("01110","10001","10011","10101","11001","10001","01110"),
 "1":("00100","01100","00100","00100","00100","00100","01110"),
 "2":("01110","10001","00001","00010","00100","01000","11111"),
 "3":("11110","00001","00001","01110","00001","00001","11110"),
 "4":("00010","00110","01010","10010","11111","00010","00010"),
 "5":("11111","10000","10000","11110","00001","00001","11110"),
 "6":("01110","10000","10000","11110","10001","10001","01110"),
 "7":("11111","00001","00010","00100","01000","01000","01000"),
 "8":("01110","10001","10001","01110","10001","10001","01110"),
 "9":("01110","10001","10001","01111","00001","00001","01110"),
}
MIN_REGION_PIXELS=45


def require(ok, message):
    if not ok: raise ValueError(message)


def png_scanlines(png: bytes):
    """Only decode our own unfiltered RGB PNG; fail on unknown filters/format."""
    require(png.startswith(b'\x89PNG\r\n\x1a\n'), 'Not a PNG')
    off=8;w=h=0;payload=bytearray();seen=set()
    while off<len(png):
        require(off+12<=len(png), 'Truncated PNG chunk')
        n=struct.unpack_from('>I',png,off)[0]
        require(n<=16*1024*1024 and off+12+n<=len(png), 'Invalid PNG chunk length')
        tag=png[off+4:off+8];body=png[off+8:off+8+n]
        require(struct.unpack_from('>I',png,off+8+n)[0] == zlib.crc32(tag+body), 'PNG CRC mismatch')
        if tag==b'IHDR':
            require(tag not in seen and len(body)==13, 'Duplicate or invalid IHDR')
            w,h,depth,color,compress,filter_mode,interlace=struct.unpack('>IIBBBBB',body)
            require((depth,color,compress,filter_mode,interlace)==(8,2,0,0,0) and
                    0<w*h<=2_000_000, 'Unsupported PNG format')
        if tag==b'IDAT':payload.extend(body)
        if tag==b'IEND':
            require(len(body)==0 and off+12+n==len(png), 'Invalid PNG ending')
            break
        seen.add(tag);off+=12+n
    require(b'IHDR' in seen and b'IDAT' in seen and w>0 and h>0, 'Incomplete PNG')
    z=zlib.decompressobj()
    raw=z.decompress(payload, h*(3*w+1)+1)
    raw+=z.flush()
    require(z.eof and not z.unused_data and len(raw)==h*(3*w+1), 'Invalid PNG deflate data')
    rows=[]
    for row in range(h):
        chunk=raw[row*(3*w+1):(row+1)*(3*w+1)]
        require(chunk[0]==0, 'Unsupported PNG scanline filter')
        rows.append(bytearray(chunk[1:]))
    return w,h,rows


def placements(labels: bytes, unassigned: bytes, w: int, h: int, native_room_ids: list[int]):
    require(0<w*h<=2_000_000 and len(labels)==len(unassigned)==w*h, 'Grid arrays mismatch')
    require(0<len(native_room_ids)<=64 and len(set(native_room_ids))==len(native_room_ids) and
            all(type(n)==int and 0<=n<=255 for n in native_room_ids), 'Invalid native room IDs')
    populations={}
    def add(key,x,y):
        if key not in populations: populations[key]=[0,0,0,w,h,-1,-1]
        item=populations[key]
        item[0]+=1;item[1]+=x;item[2]+=y
        item[3]=min(item[3],x);item[4]=min(item[4],y)
        item[5]=max(item[5],x);item[6]=max(item[6],y)
    for i,(l,u) in enumerate(zip(labels,unassigned)):
        require(not(l and u), 'Overlapping room and unassigned labels')
        require(l<=len(native_room_ids) and u<=24, 'Unknown label index')
        x=i%w;y=h-1-i//w
        if l:add('K'+str(native_room_ids[l-1]),x,y)
        if u:add('U'+str(u),x,y)
    result={}
    for key,stats in populations.items():
        count,sum_x,sum_y,min_x,min_y,max_x,max_y=stats
        if count<MIN_REGION_PIXELS: continue
        cx,cy=sum_x/count,sum_y/count
        best=float('inf');chosen=None
        target=int(key[1:])
        for i,(l,u) in enumerate(zip(labels,unassigned)):
            if (l and key[0]=='K' and native_room_ids[l-1]==target) or (u and key[0]=='U' and u==target):
                x=i%w;y=h-1-i//w
                dist=(x-cx)**2+(y-cy)**2
                if dist<best: best=dist;chosen=(x,y)
        require(chosen is not None, 'Region has no interior pixel')
        result[key]={'pixel':chosen,'cells':count,
                     'bounds':[min_x,min_y,max_x+1,max_y+1],
                     'human_review_required':True}
    return result


def badge(rows: list[bytearray], x: int, y: int, label: str):
    """Draw a small bordered badge. No font files or imaging dependency."""
    require(label and len(label)<=4 and all(ch in GLYPHS for ch in label), 'Invalid badge label')
    h=len(rows);w=len(rows[0])//3
    scale=1 if min(w,h)<100 else 2
    bw=len(label)*(5*scale+scale)+6
    bh=7*scale+6
    x0=max(0,min(w-bw,x-bw//2));y0=max(0,min(h-bh,y-bh//2))
    def dot(px,py,rgb):
        if 0<=px<w and 0<=py<h:
            i=3*px;rows[py][i:i+3]=bytes(rgb)
    for py in range(y0,y0+bh):
        for px in range(x0,x0+bw):
            is_border=px in (x0,x0+bw-1) or py in (y0,y0+bh-1)
            dot(px,py,(0,0,0) if is_border else (251,251,251))
    xcur=x0+3
    for char in label:
        for dy,pattern in enumerate(GLYPHS[char]):
            for dx,b in enumerate(pattern):
                if b=='1':
                    for sy in range(scale):
                        for sx in range(scale):
                            dot(xcur+dx*scale+sx,y0+3+dy*scale+sy,(16,16,16))
        xcur+=6*scale


def encode_rgb(rows):
    h=len(rows);require(h>0, 'Empty image')
    w=len(rows[0])//3
    require(0<w*h<=2_000_000 and all(len(row)==3*w for row in rows), 'Invalid RGB')
    comp=zlib.compressobj(6)
    payload=bytearray()
    for row in rows: payload.extend(comp.compress(b'\0'+row))
    payload.extend(comp.flush())
    hdr=struct.pack('>IIBBBBB',w,h,8,2,0,0,0)
    return (b'\x89PNG\r\n\x1a\n'+native.chunk(b'IHDR',hdr)+
            native.chunk(b'tEXt',b'Description\0K=candidate native area, U=unassigned free-space; neither is a navigation-qualified room')+
            native.chunk(b'IDAT',bytes(payload))+native.chunk(b'IEND',b''))


def labeled_image(cells, labels, unassigned, grid, ids, png):
    w=grid['width'];h=grid['height']
    cw,ch,rows=png_scanlines(png)
    x0,y0,x1,y1=native.crop_box(cells,labels,w,h)
    require((cw,ch)==(x1-x0,y1-y0), 'PNG cropping differs from native grid')
    positions=placements(labels,unassigned,w,h,ids)
    for name,p in positions.items():
        x,y=p['pixel']
        badge(rows,x-x0,y-y0,name)
    return encode_rgb(rows),positions


def export_one(floor, toolkit, apply, media):
    _,identity,files=native.read_household_floor(floor)
    report,labels,grid,cells=native.analyze(files,identity,toolkit)
    w,h=grid['width'],grid['height']
    blocked=missing.boundaries(files,identity['id'],w,h,toolkit)
    udata,unassigned=missing.regions(cells,labels,blocked,w,h,grid['bounds_and_resolution_raw'][-1])
    ids=[room['room_id'] for room in report['rooms']]
    png=missing.render_png(cells,labels,unassigned,w,h)
    colored,positions=labeled_image(cells,labels,unassigned,grid,ids,png)
    digest=identity['grid']
    name=f'{floor}-{identity["id"]}-{digest[:16]}-review-labels.png'
    if apply:native.write_private_media(media/name,colored)
    return {
        'floor':floor, 'map_id':identity['id'],'grid_sha256':digest,
        'candidate_labels':sorted(k for k in positions if k.startswith('K')),
        'unassigned_labels':sorted(k for k in positions if k.startswith('U')),
        'candidate_count':len(report['rooms']),
        'unassigned_component_count':udata['large_component_count'],
        'manual_room_names_not_assigned':True,
        'navigation_actions_allowed':False,'snapshot_only':True,
        'media_file':str(media/name) if apply else None
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--floor',choices=('parter','pietro','both'),default='both')
    parser.add_argument('--toolkit-dir',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='viomi-review-labels-') as name:
        toolkit=native.toolkit_path(Path(name),args.toolkit_dir)
        all_results=[]
        for floor in (('parter','pietro') if args.floor=='both' else (args.floor,)):
            try: result=export_one(floor,toolkit,args.apply,native.MEDIA)
            except (ValueError,RuntimeError,KeyError,TypeError,OSError) as exc:
                print(f'SKIP {floor}: {exc}',flush=True)
                all_results.append({'floor':floor,'status':'not_qualified','reason_type':type(exc).__name__})
            else:
                print(f'PASS {floor}: {len(result["candidate_labels"])} K labels, '
                      f'{len(result["unassigned_labels"])} U labels',flush=True)
                all_results.append({'status':'labels_for_review_only',**result})
        print(json.dumps(all_results,indent=2,ensure_ascii=False))
        return 0 if all(r['status']=='labels_for_review_only' for r in all_results) else 2


if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError,RuntimeError) as exc:
        raise SystemExit('ERROR: '+str(exc)) from None

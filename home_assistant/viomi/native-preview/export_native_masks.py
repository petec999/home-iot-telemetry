#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Export read-only K/U candidate label raster for visual editing in HA.

A new private PNG binds exactly to the already displayed, human-labelled
archival preview by full SHA-256. It NEVER alters the robot, SLAM, archives,
existing previews, floor control, or existing K/U names. Not for navigation.
Without --apply it reads only and does not publish new files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import zlib

import native_room_diagnostics as native
import unassigned_regions as missing
import label_room_review as review
import manual_area_names as names
import private_named_preview as named

MEDIA = Path("/media/viomi-native-preview")
FLOORS = ("parter", "pietro")
LIMIT = 2_000_000


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode_mask(cells: bytes, rooms: bytes, unassigned: bytes,
                width: int, height: int, room_ids: list[int],
                png_width: int, png_height: int, preview_sha: str,
                grid_sha: str, floor: str):
    """Emit opaque, lossless RGB PNG at the exact full named-preview dimensions.

    RGB (id, 1, 0) = K<id>; (0, 2, id) = U<id>; (0, 0, 0) = no label.
    The original preview includes a legend below the real native image; it is
    explicitly left empty. Image-frame top-left coordinates match its pixels.
    """
    require(floor in FLOORS and len(preview_sha)==len(grid_sha)==64 and
            all(c in "0123456789abcdef" for c in preview_sha+grid_sha),
            "Invalid immutable identity")
    require(type(width) is int and type(height) is int and
            0 < width*height <= LIMIT and
            len(cells)==len(rooms)==len(unassigned)==width*height,
            "Invalid native label arrays")
    require(type(room_ids) is list and 0<len(room_ids)<=64 and
            all(type(n) is int and 0<=n<=255 for n in room_ids) and
            len(room_ids)==len(set(room_ids)),
            "Invalid native K labels")
    require(all(v<=len(room_ids) for v in rooms) and
            all(v<=24 for v in unassigned) and
            not any(a and b for a,b in zip(rooms,unassigned)),
            "Ambiguous candidate labels")
    x0,y0,x1,y1=native.crop_box(cells,rooms,width,height)
    map_w,map_h=x1-x0,y1-y0
    require(map_w>0 and map_h>0 and
            type(png_width) is int and type(png_height) is int and
            map_w<=png_width<=900 and map_h<png_height and
            png_width*png_height<=LIMIT,
            "Named preview dimensions/crop mismatch")
    compressor=zlib.compressobj(6)
    payload=bytearray()
    for row in range(png_height):
        rgb=bytearray(png_width*3)
        if row<map_h:
            original_y=height-1-(y0+row)
            for x in range(map_w):
                i=original_y*width+(x0+x)
                rid=rooms[i]
                uid=unassigned[i]
                pixel=3*x
                if rid:
                    rgb[pixel:pixel+3]=bytes((room_ids[rid-1],1,0))
                elif uid:
                    rgb[pixel:pixel+3]=bytes((0,2,uid))
        payload.extend(compressor.compress(b"\0"+rgb))
    payload.extend(compressor.flush())
    header=struct.pack(">IIBBBBB",png_width,png_height,8,2,0,0,0)
    return (b"\x89PNG\r\n\x1a\n"+
            native.chunk(b"IHDR",header)+
            native.chunk(b"tEXt",b"Description\0Viomi candidate K/U raster; visual edits ONLY; never navigation")+
            native.chunk(b"tEXt",b"ViomiSourceSHA256\0"+preview_sha.encode("ascii"))+
            native.chunk(b"tEXt",b"ViomiGridSHA256\0"+grid_sha.encode("ascii"))+
            native.chunk(b"tEXt",b"ViomiFloor\0"+floor.encode("ascii"))+
            native.chunk(b"IDAT",bytes(payload))+native.chunk(b"IEND",b""))


def snapshot(floor: str, toolkit: Path):
    require(floor in FLOORS, "Invalid archive floor")
    _, identity, archive_files = native.read_household_floor(floor)
    report, labels, grid, cells = native.analyze(archive_files,identity,toolkit)
    w,h=grid["width"],grid["height"]
    blocked=missing.boundaries(archive_files,identity["id"],w,h,toolkit)
    _,unassigned=missing.regions(cells,labels,blocked,w,h,
                                  grid["bounds_and_resolution_raw"][-1])
    ids=[room["room_id"] for room in report["rooms"]]
    positions=review.placements(labels,unassigned,w,h,ids)
    registry=names.read_registry()
    human=named.strict_registry(registry,floor,identity,list(positions))
    base=missing.render_png(cells,labels,unassigned,w,h)
    expected=named.image_with_names(base,cells,labels,grid,positions,human,floor)

    saved=MEDIA/("saved-"+floor+"-named.png")
    require(saved.is_file() and not saved.is_symlink() and
            1000<=saved.stat().st_size<=8*1024*1024,
            "Cannot verify saved named preview")
    observed=saved.read_bytes()
    require(observed==expected,"Named preview no longer matches authenticated native archive")

    img_w,img_h,_=review.png_scanlines(observed)
    preview_sha=sha(observed)
    mask=encode_mask(cells,labels,unassigned,w,h,ids,img_w,img_h,
                     preview_sha,identity["grid"],floor)
    filename="saved-"+floor+"-native-mask-"+preview_sha[:16]+".png"
    require(filename not in ("saved-parter-named.png","saved-pietro-named.png"),
            "Unsafe output name")
    return {"floor":floor,"filename":filename,
            "source_image_sha256":preview_sha,
            "native_grid_sha256":identity["grid"],
            "mask_sha256":sha(mask),
            "image_width":img_w,"image_height":img_h,
            "labels":len(positions),
            "room_navigation_authorized":False,
            "robot_commands":0,"archive_writes":0},mask


def run(floor,toolkit,apply):
    meta,mask=snapshot(floor,toolkit)
    if apply:
        native.write_private_media(MEDIA/meta["filename"],mask)
    return {"state":"exported_private_mask" if apply else "dry_run",
            **meta,"existing_files_modified":False}


def self_test():
    # 8x8 grid, crop differs from full source PNG (adds legend/padding).
    w,h=8,8
    cells=bytearray(w*h)
    rooms=bytearray(w*h)
    unused=bytearray(w*h)
    cells[(h-1-3)*w+3]=48
    rooms[(h-1-3)*w+3]=1
    cells[(h-1-4)*w+4]=48
    unused[(h-1-4)*w+4]=2
    from hashlib import sha256
    result=encode_mask(bytes(cells),bytes(rooms),bytes(unused),w,h,
                       [11],14,18,"a"*64,"b"*64,"parter")
    x,y,rows=review.png_scanlines(result)
    require((x,y)==(14,18) and
            any(b"\x0b\x01\x00" in row for row in rows) and
            any(b"\x00\x02\x02" in row for row in rows) and
            b"ViomiSourceSHA256\0"+b"a"*64 in result and
            not any(rows[-1]),
            "Mask PNG lost room identity, alignment or immutable binding")
    try:
        encode_mask(bytes(cells),bytes(rooms),bytes(rooms),w,h,
                    [11],14,18,"a"*64,"b"*64,"parter")
    except ValueError:
        pass
    else:
        raise AssertionError("Overlapping K/U native labels accepted")
    try:
        encode_mask(bytes(cells),bytes(rooms),bytes(unused),w,h,
                    [11],14,18,"a"*64,"b"*64,"../pietro")
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid archive floor accepted")
    print("PASS: exact named-PNG dimensions, private K/U identities, immutable hash, no overlap")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--floor",choices=FLOORS,default="parter")
    parser.add_argument("--toolkit-dir",type=Path)
    parser.add_argument("--apply",action="store_true",
                        help="Publish NEW immutable private mask PNG only")
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    with tempfile.TemporaryDirectory(prefix="viomi-native-mask-export-") as tmp:
        toolkit=native.toolkit_path(Path(tmp),args.toolkit_dir)
        print(json.dumps(run(args.floor,toolkit,args.apply),
                         ensure_ascii=False,sort_keys=True))
    return 0


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (ValueError,OSError,RuntimeError,KeyError,TypeError) as err:
        raise SystemExit("ERROR: "+(str(err) if isinstance(err,ValueError) else
                                    type(err).__name__)) from None

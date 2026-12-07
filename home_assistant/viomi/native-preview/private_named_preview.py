#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render private, diagnostic Viomi room names onto independently verified native maps.

No commands to the vacuum and no HA API access. Consumes the PRIVATE name
registry and the TWO existing, validated floor archives. All generated images
remain under authenticated Home Assistant Media. The navigation map is untouched.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import zlib

import native_room_diagnostics as native
import unassigned_regions as missing
import label_room_review as review
import manual_area_names as names

BASE = Path("/config/viomi-map-manager")
INDEX = BASE / "named-preview-index-v1.json"
IMAGE_DIR = Path("/media/viomi-native-preview")
FORMAT = "viomi-private-named-preview-v1"
MAX_IMAGE = 8 * 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}\Z")
FONT = {
"A":("01110","10001","10001","11111","10001","10001","10001"),
"B":("11110","10001","10001","11110","10001","10001","11110"),
"C":("01111","10000","10000","10000","10000","10000","01111"),
"D":("11110","10001","10001","10001","10001","10001","11110"),
"E":("11111","10000","10000","11110","10000","10000","11111"),
"F":("11111","10000","10000","11110","10000","10000","10000"),
"G":("01111","10000","10000","10111","10001","10001","01111"),
"H":("10001","10001","10001","11111","10001","10001","10001"),
"I":("01110","00100","00100","00100","00100","00100","01110"),
"J":("00001","00001","00001","00001","10001","10001","01110"),
"K":("10001","10010","10100","11000","10100","10010","10001"),
"L":("10000","10000","10000","10000","10000","10000","11111"),
"M":("10001","11011","10101","10101","10001","10001","10001"),
"N":("10001","11001","10101","10011","10001","10001","10001"),
"O":("01110","10001","10001","10001","10001","10001","01110"),
"P":("11110","10001","10001","11110","10000","10000","10000"),
"Q":("01110","10001","10001","10001","10101","10010","01101"),
"R":("11110","10001","10001","11110","10100","10010","10001"),
"S":("01111","10000","10000","01110","00001","00001","11110"),
"T":("11111","00100","00100","00100","00100","00100","00100"),
"U":("10001","10001","10001","10001","10001","10001","01110"),
"V":("10001","10001","10001","10001","10001","01010","00100"),
"W":("10001","10001","10001","10101","10101","10101","01010"),
"X":("10001","10001","01010","00100","01010","10001","10001"),
"Y":("10001","10001","01010","00100","00100","00100","00100"),
"Z":("11111","00001","00010","00100","01000","10000","11111"),
"0":("01110","10011","10101","10101","10101","11001","01110"),
"1":("00100","01100","00100","00100","00100","00100","01110"),
"2":("01110","10001","00001","00010","00100","01000","11111"),
"3":("11110","00001","00001","01110","00001","00001","11110"),
"4":("00010","00110","01010","10010","11111","00010","00010"),
"5":("11111","10000","10000","11110","00001","00001","11110"),
"6":("01110","10000","10000","11110","10001","10001","01110"),
"7":("11111","00001","00010","00100","01000","01000","01000"),
"8":("01110","10001","10001","01110","10001","10001","01110"),
"9":("01110","10001","10001","01111","00001","00001","01110"),
" ":("00000",)*7,
"-":("00000","00000","00000","11111","00000","00000","00000"),
":":("00000","00100","00100","00000","00100","00100","00000"),
"/":("00001","00001","00010","00100","01000","10000","10000"),
"?":("01110","10001","00001","00010","00100","00000","00100"),
"Ł":("10000","10000","10100","11000","10000","10000","11111"),
"Ó":("00100","01000","01110","10001","10001","10001","01110"),
}
FOLD = str.maketrans({"Ą":"A","Ć":"C","Ę":"E","Ń":"N","Ś":"S","Ź":"Z","Ż":"Z"})


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def glyphs(text: str):
    normalized = text.upper().translate(FOLD)
    return [FONT.get(ch, FONT["?"]) for ch in normalized]


def width(text: str):
    return max(0, len(text) * 6 - 1)


def text_at(rows: list[bytearray], x: int, y: int, text: str, *, color=(20,28,34)):
    h, w = len(rows), len(rows[0]) // 3
    for glyph in glyphs(text):
        for iy, line in enumerate(glyph):
            py=y+iy
            if py < 0 or py >= h: continue
            for ix, pixel in enumerate(line):
                px=x+ix
                if pixel == "1" and 0 <= px < w:
                    offset=px*3
                    rows[py][offset:offset+3]=bytes(color)
        x+=6


def background(rows, x, y, w, h, color=(255,255,255), border=(55,67,75)):
    for py in range(max(y,0),min(y+h,len(rows))):
        for px in range(max(x,0),min(x+w,len(rows[0])//3)):
            rgb=border if px in (x,x+w-1) or py in (y,y+h-1) else color
            rows[py][px*3:px*3+3]=bytes(rgb)


def image_with_names(base_png: bytes, grid_cells: bytes, room_labels: bytes,
                     grid: dict, placements: dict, human: dict, floor: str):
    """Draw location K/U badges and a readable full-name legend INSIDE PNG.

    Do not assert that diagnostic components are physical/navigation rooms.
    """
    w,h,rows=review.png_scanlines(base_png)
    box=native.crop_box(grid_cells,room_labels,grid["width"],grid["height"])
    x0,y0,x1,y1=box
    require((w,h)==(x1-x0,y1-y0) and floor in ("parter","pietro"),
            "Named preview geometry differs from validated native grid")
    require(set(placements)==set(human) and 1<=len(human)<=64,
            "The named snapshot differs from the computed K/U labels")
    # Keep K/U ID at its actual cell; whole names are listed below the map.
    for code, position in sorted(placements.items()):
        x,y=position["pixel"]
        review.badge(rows, x-x0, y-y0, code)
    records=[(code,human[code].upper().translate(FOLD)) for code in sorted(human)]
    maxwidth=max(width(code+" "+name) for code,name in records)
    canvas_w=max(w,min(900,maxwidth+20))
    # If an exceptionally long name doesn't fit, break only at spaces.
    lines=[]
    for code,name in records:
        prefix=code+" "
        words=name.split()
        group=prefix
        for word in words:
            value=group+("" if group.endswith(" ") else " ")+word
            if width(value) > canvas_w-20 and group.strip()!=code:
                lines.append(group.rstrip())
                group="  "+word
            else:
                group=value
        if group.strip(): lines.append(group.rstrip())
    height=25+len(lines)*13+23
    require(height<400 and 0<canvas_w<=900 and (h+height)*canvas_w<=2_000_000,
            "Named preview exceeds size limit")
    if w<canvas_w:
        new_rows=[bytearray(b"\xf3\xf5\xf7"*(canvas_w//2) +
                            row + b"\xf3\xf5\xf7"*(canvas_w-canvas_w//2)) for row in rows] if False else None
        # Left-aligned source, no coordinate change to the original floor pixels.
        rows=[row+bytearray(b"\xf3\xf5\xf7"*(canvas_w-w)) for row in rows]
    for _ in range(height): rows.append(bytearray(b"\xf8\xfa\xfb"*canvas_w))
    background(rows,4,h+4,canvas_w-8,height-8,color=(248,250,251),border=(94,109,119))
    text_at(rows,12,h+10,"NAZWY - "+("PARTER" if floor=="parter" else "PIETRO"))
    for i,line in enumerate(lines):
        text_at(rows,12,h+25+13*i,line)
    text_at(rows,12,h+25+13*len(lines),"PODGLAD K/U - BEZ STEROWANIA")
    png=review.encode_rgb(rows)
    require(png.startswith(b"\x89PNG\r\n\x1a\n") and len(png)<MAX_IMAGE,"Invalid generated image")
    return png


def strict_registry(registry: dict, floor: str, identity: dict, known: list[str]):
    fingerprint=names.key(floor,identity["id"],identity["grid"])
    names.parse_document(registry)
    entry=registry["snapshots"].get(fingerprint)
    require(entry is not None and set(entry["names"])==set(known),"Not all names are registered for this native map")
    return entry["names"]


def generate():
    require(BASE.is_dir() and not BASE.is_symlink() and
            not (native.FLOORS/"pending.json").exists(), "Unsafe or busy floor-control")
    with tempfile.TemporaryDirectory(prefix="viomi-private-name-preview-") as directory:
        toolkit=native.toolkit_path(Path(directory),None)
        require(not names.LOCK.is_symlink(),"Unsafe registry lock")
        with names.LOCK.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            registry=names.read_registry()
            original=names.FILE.read_bytes()
            require(sha(original) == sha(names.FILE.read_bytes()),"Name registry changed while reading")
            snapshots={}
            output=[]
            for floor in ("parter","pietro"):
                _,identity,files=native.read_household_floor(floor)
                report,room_labels,grid,cells=native.analyze(files,identity,toolkit)
                blocked=missing.boundaries(files,identity["id"],grid["width"],grid["height"],toolkit)
                _,unassigned=missing.regions(cells,room_labels,blocked,
                        grid["width"],grid["height"],grid["bounds_and_resolution_raw"][-1])
                keys=[item["room_id"] for item in report["rooms"]]
                positions=review.placements(room_labels,unassigned,grid["width"],grid["height"],keys)
                human=strict_registry(registry,floor,identity,list(positions))
                color=missing.render_png(cells,room_labels,unassigned,grid["width"],grid["height"])
                image=image_with_names(color,cells,room_labels,grid,positions,human,floor)
                suffix=sha(original)[:12]
                filename=f"{floor}-{identity['id']}-{identity['grid'][:16]}-{suffix}-named.png"
                output.append((filename,image))
                snapshots[floor]={"map_id":identity["id"],"grid_sha256":identity["grid"],
                                  "file":filename,"image_sha256":sha(image),
                                  "label_count":len(human)}
            require(sha(names.FILE.read_bytes())==sha(original),"Name registry changed during render")
            manifest={"format":FORMAT,"registry_sha256":sha(original),"floors":snapshots}
            # Publish both immutable images BEFORE publishing index; if either
            # fails the old index remains authoritative.
            for filename,image in output:
                native.write_private_media(IMAGE_DIR/filename,image)
            require(not INDEX.is_symlink(),"Unsafe named-preview index")
            fd,tmp=tempfile.mkstemp(prefix=".named-preview-",dir=BASE)
            try:
                payload=json.dumps(manifest,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode()
                with os.fdopen(fd,"wb") as stream:
                    os.fchmod(stream.fileno(),0o600)
                    stream.write(payload);stream.flush();os.fsync(stream.fileno())
                os.replace(tmp,INDEX)
                rootfd=os.open(BASE,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                try:os.fsync(rootfd)
                finally:os.close(rootfd)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
    return [{"floor":f,"map_id":r["map_id"],"labels":r["label_count"],"image_ready":True}
            for f,r in sorted(snapshots.items())]


def selftest():
    cells=bytes([0,44,55,0,20,30,55,0,0,0,0,0]*20)
    grid={"width":12,"height":20}
    room=bytearray(240)
    for i in range(12,48):room[i]=1
    positions={"K10":{"pixel":(4,17),"cells":36,"human_review_required":True}}
    raw=missing.render_png(cells,bytes(room),bytes(240),12,20)
    labeled=image_with_names(raw,cells,bytes(room),grid,positions,{"K10":"Pokój Ady"},"parter")
    x,y,rows=review.png_scanlines(labeled)
    require(x>=12 and y>20 and b"IDAT" in labeled and labeled!=raw,"Label image regression")
    require(glyphs("ŁÓ")!=glyphs("LO"),"Polish diacritic glyph missing")
    try:image_with_names(raw,cells,bytes(room),grid,positions,{"U1":"Bad"},"parter")
    except ValueError:pass
    else:raise AssertionError("Mismatched label set was accepted")
    print("PASS: Polish bitmap glyphs, K/U labels, image legend, strict identity guards")


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    if args.self_test:selftest()
    elif args.apply:
        print(json.dumps(generate(),ensure_ascii=False))
    else:parser.error("Use --self-test or --apply")

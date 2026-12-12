#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Store a PRIVATE, checked native K11 candidate split in HA; never robot navigation.

Input: a user-exported viomi-native-candidate-split-v1 JSON file.
Reads the exact original private HA Media named-preview and mask PNGs.
Replays the pixel split independently of JS and refuses mismatched geometry.
Without --apply, performs verification only and makes NO changes.

With --apply, creates exactly two new private artifacts, never overwriting:
 - /config/viomi-map-manager/private-room-splits-v1/parter.json (0600)
 - /media/viomi-native-preview/saved-parter-native-plan-<image SHA16>.png (0644)

The second is a tiny authenticated private Media PNG carrying the versioned
JSON as base64url tEXt. It lets all authorized HA browsers fetch/read the same
plan despite /media/local deliberately not serving JSON; no unauthenticated
/config/www exposure. No private map, labels or coordinates in public source.
"""
from __future__ import annotations

import argparse
import base64
from collections import deque
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import tempfile
import zlib

MEDIA = Path("/media/viomi-native-preview")
CONFIG = Path("/config/viomi-map-manager/private-room-splits-v1")
FORMAT = "viomi-native-candidate-split-v1"
SCHEMA = frozenset((
    "format", "snapshot_only", "navigation_actions_allowed", "floor",
    "image_sha256", "mask_sha256", "source_code", "left_code", "right_name",
    "a", "b", "left_cells", "right_cells", "original_cells"
))
SHA = re.compile(r"[a-f0-9]{64}\Z")
NAME_BAD = re.compile(r"[<>{}\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
PNG = b"\x89PNG\r\n\x1a\n"
MAX_JSON = 4096
MAX_IMAGE = 8 * 1024 * 1024
MAX_PIXELS = 2_000_000


def need(ok: bool, why: str) -> None:
    if not ok:
        raise ValueError(why)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pairs_unique(pairs):
    value = {}
    for key, content in pairs:
        need(key not in value, "Repeated JSON key")
        value[key] = content
    return value


def read_plan(raw: bytes) -> dict:
    need(type(raw) is bytes and 0 < len(raw) <= MAX_JSON,
         "Invalid private project size")
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs_unique,
                     parse_constant=lambda value: need(False, "Invalid JSON constant"))
    need(type(doc) is dict and set(doc) == SCHEMA, "Unknown private project schema")
    need(doc["format"] == FORMAT and doc["snapshot_only"] is True and
         doc["navigation_actions_allowed"] is False, "Unsafe project flags")
    need(doc["floor"] == "parter" and doc["source_code"] == "K11" and
         doc["left_code"] == "K11", "Only the reviewed parter K11 project is supported")
    need(type(doc["image_sha256"]) is str and SHA.fullmatch(doc["image_sha256"]) and
         type(doc["mask_sha256"]) is str and SHA.fullmatch(doc["mask_sha256"]),
         "Invalid image/mask identity")
    name = doc["right_name"]
    need(type(name) is str and 1 <= len(name.strip()) <= 60 and
         name == name.strip() and not NAME_BAD.search(name),
         "Invalid private room name")
    for field in ("a", "b"):
        p = doc[field]
        need(type(p) is list and len(p) == 2 and
             all(type(n) in (float, int) and math.isfinite(n) for n in p),
             "Invalid cut endpoints")
    for field in ("left_cells", "right_cells", "original_cells"):
        need(type(doc[field]) is int and 0 < doc[field] <= MAX_PIXELS,
             "Invalid private area size")
    need(doc["left_cells"] + doc["right_cells"] == doc["original_cells"],
         "Area conservation check failed")
    need(doc["a"] != doc["b"], "Degenerate cut")
    return doc


def load_png(raw: bytes, *, pixels: bool):
    """Minimal strict parser for our own 8-bit RGB PNGs, no Pillow dependency."""
    need(PNG == raw[:8] and 35 < len(raw) <= MAX_IMAGE, "Invalid private PNG")
    pos = 8
    width = height = 0
    metadata = {}
    compressed = bytearray()
    has_idat = has_end = False
    while pos < len(raw):
        need(pos + 12 <= len(raw), "Truncated PNG chunk")
        length = struct.unpack_from(">I", raw, pos)[0]
        need(length <= MAX_IMAGE and pos + length + 12 <= len(raw), "Large PNG chunk")
        kind = raw[pos+4:pos+8]
        body = raw[pos+8:pos+8+length]
        need(struct.unpack_from(">I", raw, pos+8+length)[0] ==
             zlib.crc32(kind + body), "PNG checksum mismatch")
        if kind == b"IHDR":
            need(width == height == 0 and length == 13, "Duplicate PNG header")
            width, height, depth, typ, c, f, interlace = struct.unpack(">IIBBBBB", body)
            need(0 < width*height <= MAX_PIXELS and
                 (depth,typ,c,f,interlace) == (8,2,0,0,0),
                 "Unsupported private PNG pixels")
        elif kind == b"tEXt":
            key, sep, val = body.partition(b"\x00")
            need(sep and len(key) <= 64 and len(val) <= MAX_JSON*2,
                 "Invalid PNG metadata")
            if key.decode("ascii") in (
                "ViomiSourceSHA256", "ViomiMaskSHA256",
                "ViomiFloor", "ViomiGridSHA256", "ViomiPlanBase64", "ViomiPlanSHA256"
            ):
                textkey = key.decode("ascii")
                need(textkey not in metadata, "Repeated PNG identity metadata")
                metadata[textkey] = val.decode("ascii")
        elif kind == b"IDAT":
            has_idat = True
            need(len(compressed) + len(body) <= MAX_IMAGE, "Compressed PNG exceeds bound")
            if pixels:
                compressed.extend(body)
        elif kind == b"IEND":
            need(length == 0 and pos+12 == len(raw), "Trailing PNG content")
            has_end = True
        pos += 12 + length
    need(has_end and has_idat and width > 0 and height > 0, "Incomplete private PNG")
    if not pixels:
        return width, height, metadata, None
    limit = height * (1 + width*3)
    decompressor = zlib.decompressobj()
    scan = decompressor.decompress(bytes(compressed), limit+1)
    need(len(scan) == limit and decompressor.eof and
         not decompressor.unused_data and not decompressor.unconsumed_tail,
         "Malformed or oversized PNG pixel stream")
    rows = []
    step = 1 + width*3
    for y in range(height):
        row = scan[y*step:(y+1)*step]
        need(row[0] == 0, "Unexpected PNG scanline filter")
        rows.append(row[1:])
    return width, height, metadata, rows


def components(mask: bytearray, width: int, height: int,
               barrier: bytearray | None = None):
    visited = bytearray(len(mask))
    groups = []
    for seed, present in enumerate(mask):
        if not present or visited[seed] or (barrier and barrier[seed]):
            continue
        visited[seed] = 1
        queue = deque([seed])
        members = []
        sumx = 0
        while queue:
            ix = queue.popleft()
            members.append(ix)
            x, y = ix % width, ix//width
            sumx += x
            neighbors = (ix-1 if x else -1, ix+1 if x+1<width else -1,
                         ix-width if y else -1, ix+width if y+1<height else -1)
            for nxt in neighbors:
                if nxt >= 0 and mask[nxt] and not visited[nxt] and \
                        not (barrier and barrier[nxt]):
                    visited[nxt] = 1
                    queue.append(nxt)
        groups.append((sumx/len(members), members))
        need(len(groups) <= 8, "Unexpected disconnected source mask")
    return groups


def replay_cut(mask: bytearray, width: int, height: int, a, b):
    """Same 4-connected near-vertical pixel split and cut recovery as native_k_split.js."""
    need(len(mask) == width*height, "Invalid K11 mask dimensions")
    need(all(0 <= point[0] < width and 0 <= point[1] < height
             for point in (a, b)), "Cut outside archived map")
    dx, dy = b[0]-a[0], b[1]-a[1]
    need(abs(dy) >= max(12,1.3*abs(dx)), "Unsupported nonvertical cut")
    need(len(components(mask,width,height)) == 1, "K11 is not connected")
    barrier=bytearray(len(mask))
    affected=0
    total=sum(mask)
    xmin=max(0,math.floor(min(a[0],b[0])-2))
    xmax=min(width-1,math.ceil(max(a[0],b[0])+2))
    ymin=max(0,math.floor(min(a[1],b[1])-2))
    ymax=min(height-1,math.ceil(max(a[1],b[1])+2))
    for y in range(ymin,ymax+1):
        for x in range(xmin,xmax+1):
            index=y*width+x
            if not mask[index]:
                continue
            x0,y0=x+.5,y+.5
            t=max(0,min(1,((x0-a[0])*dx+(y0-a[1])*dy)/(dx*dx+dy*dy)))
            distance=math.hypot(x0-(a[0]+t*dx),y0-(a[1]+t*dy))
            if distance <= .86:
                barrier[index]=1
                affected+=1
    need(affected >= 4 and affected < min(10000,total*.12),
         "Cut does not pass through K11 correctly")
    groups=components(mask,width,height,barrier)
    need(len(groups) == 2, "Cut must make exactly two connected regions")
    need(all(len(members)>=max(40,math.floor(total*.04)) for _,members in groups),
         "Cut created a spurious tiny region")
    groups.sort(key=lambda item:item[0])
    need(groups[1][0]-groups[0][0]>=5, "Left/right regions are ambiguous")
    owner=bytearray(len(mask))
    for number,(_,members) in enumerate(groups,1):
        for i in members:
            owner[i]=number
    for i,removed in enumerate(barrier):
        if removed:
            x=i%width
            y=i//width
            linex=a[0]+dx*(y-a[1])/dy
            owner[i]=1 if x+.5<linex else 2
    need(all(bool(v)==bool(p) for v,p in zip(owner,mask)),
         "Original K11 pixels changed")
    for number in (1,2):
        region=bytearray(int(v==number) for v in owner)
        need(len(components(region,width,height))==1,
             "Detached region after cut recovery")
    return owner.count(1),owner.count(2),total


def verify(doc: dict, media: Path = MEDIA) -> tuple[bytes, dict]:
    source=media/"saved-parter-named.png"
    mask=media/("saved-parter-native-mask-"+doc["image_sha256"][:16]+".png")
    need(source.is_file() and not source.is_symlink() and
         mask.is_file() and not mask.is_symlink(), "Private source media missing")
    preview=source.read_bytes()
    pixels=mask.read_bytes()
    need(sha(preview)==doc["image_sha256"] and
         sha(pixels)==doc["mask_sha256"], "Source image or native mask drift")
    pw,ph,_,_=load_png(preview,pixels=False)
    w,h,meta,rows=load_png(pixels,pixels=True)
    need((w,h)==(pw,ph) and
         meta.get("ViomiSourceSHA256")==doc["image_sha256"] and
         meta.get("ViomiFloor")=="parter" and
         type(rows) is list, "Image/mask identity mismatch")
    k11=bytearray(w*h)
    for y,row in enumerate(rows):
        for x in range(w):
            i=y*w+x
            rgb=row[x*3:x*3+3]
            if rgb==bytes((11,1,0)):
                k11[i]=1
    need(sum(k11)==doc["original_cells"] and sum(k11)>=80,
         "K11 total differs from exported plan")
    left,right,total=replay_cut(k11,w,h,doc["a"],doc["b"])
    need((left,right,total)==(doc["left_cells"],doc["right_cells"],
                               doc["original_cells"]),
         "Actual candidate-pixel geometry differs from exported plan")
    canonical=json.dumps(doc,ensure_ascii=False,separators=(",",":"),
                         allow_nan=False).encode("utf-8")
    need(len(canonical)<=MAX_JSON, "Private project exceeds bound")
    return canonical,{"left":left,"right":right,"total":total,
                       "image_sha256":doc["image_sha256"]}


def png_chunk(tag: bytes, body: bytes) -> bytes:
    return struct.pack(">I",len(body))+tag+body+struct.pack(">I",zlib.crc32(tag+body))


def transport_png(doc: dict, canonical: bytes) -> bytes:
    """Authenticated HA Media carrier for the canonical private JSON."""
    payload=base64.urlsafe_b64encode(canonical).decode("ascii").rstrip("=")
    fields={
        "ViomiFloor":doc["floor"],
        "ViomiSourceSHA256":doc["image_sha256"],
        "ViomiMaskSHA256":doc["mask_sha256"],
        "ViomiPlanSHA256":sha(canonical),
        "ViomiPlanBase64":payload,
    }
    idat=zlib.compress(b"\x00\x00\x00\x00")
    out=PNG+png_chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))
    for key,value in fields.items():
        out+=png_chunk(b"tEXt",key.encode("ascii")+b"\x00"+value.encode("ascii"))
    return out+png_chunk(b"IDAT",idat)+png_chunk(b"IEND",b"")


def publish_new(path: Path, data: bytes, mode: int) -> str:
    parent=path.parent
    need(parent.is_dir() and not parent.is_symlink() and
         not path.is_symlink(), "Unsafe private destination")
    if path.exists():
        need(path.is_file() and path.read_bytes()==data,
             "Different project already exists; no implicit overwrite")
        return "existing_identical"
    fd, temp=tempfile.mkstemp(prefix=".viomi-plan-",dir=parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp,path)
        need(sha(path.read_bytes())==sha(data),"Published bytes differ")
        directory=os.open(parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        return "created"
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def run(raw: bytes, *, apply: bool, media: Path=MEDIA,
        config: Path=CONFIG) -> dict:
    doc=read_plan(raw)
    canonical,checked=verify(doc,media)
    carrier=transport_png(doc,canonical)
    w,h,meta,_=load_png(carrier,pixels=True)
    need((w,h)==(1,1) and meta["ViomiPlanSHA256"]==sha(canonical),
         "Plan media carrier did not self-verify")
    filename="saved-parter-native-plan-"+doc["image_sha256"][:16]+".png"
    target=media/filename
    private=config/"parter.json"
    result={
        "floor":"parter", "format":FORMAT, "state":"dry_run",
        "identity_ok":True,"geometry_replayed":True,
        "original_cells":checked["total"], "left_cells":checked["left"],
        "right_cells":checked["right"],
        "canonical_sha256":sha(canonical),"transport_sha256":sha(carrier),
        "navigation_actions_allowed":False, "robot_commands":0,
        "archive_writes":0, "existing_map_writes":0,
    }
    if apply:
        # Private metadata remains inside /config, not unauthenticated /www.
        need(config.parent.is_dir() and not config.parent.is_symlink(),
             "Private configuration root missing")
        config.mkdir(mode=0o700,exist_ok=True)
        need(config.is_dir() and not config.is_symlink(),
             "Unsafe private configuration folder")
        os.chmod(config,0o700)
        st1=publish_new(private,canonical,0o600)
        st2=publish_new(target,carrier,0o644)
        result["state"]="created_private_plan" if "created" in (st1,st2) else "existing_identical"
        result["config_file"]=str(private)
        result["private_media"]=str(target)
        need(sha(private.read_bytes())==sha(canonical) and
             sha(target.read_bytes())==sha(carrier),
             "Private plan readback mismatch")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan",type=Path,required=True,
                        help="Private JSON exported by the native K/U splitter")
    parser.add_argument("--apply",action="store_true",
                        help="Create only two previously absent private files")
    args=parser.parse_args()
    need(args.plan.is_file() and not args.plan.is_symlink() and
         0<args.plan.stat().st_size<=MAX_JSON,"Invalid input project file")
    result=run(args.plan.read_bytes(),apply=args.apply)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    try:
        main()
    except (ValueError,TypeError,KeyError,OSError,json.JSONDecodeError,
            UnicodeError,zlib.error) as error:
        print(json.dumps({"state":"refused","error":str(error)}))
        raise SystemExit(2)

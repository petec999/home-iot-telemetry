#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Optional identity-bound private named PNG for the existing HA native preview.

Never decides robot navigation, current floor or physical location. Returns a
cached image ONLY when a previously validated live map ID/grid, named snapshot
index and the local private names registry all match. Fail closed to gray map.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import zlib

BASE = Path("/config/viomi-map-manager")
INDEX = BASE / "named-preview-index-v1.json"
NAMES = BASE / "native-area-names-v1.json"
MEDIA = Path("/media/viomi-native-preview")
FORMAT = "viomi-private-named-preview-v1"
SHA = re.compile(r"[a-f0-9]{64}\Z")
FILE = re.compile(r"(parter|pietro)-([1-9][0-9]{0,9})-([a-f0-9]{16})-([a-f0-9]{12})-named\.png\Z")
LIMIT = 8 * 1024 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read_plain(path, max_bytes):
    require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= max_bytes,
            "Named preview private file unavailable or unsafe")
    return path.read_bytes()


def unique_object(items):
    result={}
    for k,v in items:
        require(k not in result, "Duplicate keys in private named-preview index")
        result[k]=v
    return result


def validated_png(data):
    require(data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) <= LIMIT, "Not a small PNG")
    require(len(data)>=33 and data[12:16]==b"IHDR", "Missing PNG IHDR")
    length=struct.unpack_from(">I",data,8)[0]
    require(length==13 and zlib.crc32(data[12:29]) == struct.unpack_from(">I",data,29)[0],
            "PNG IHDR CRC mismatch")
    w,h,depth,color,_,_,_=struct.unpack_from(">IIBBBBB",data,16)
    require(0<w*h<=2_000_000 and depth==8 and color==2 and data[-12:]==
            b"\x00\x00\x00\x00IEND\xaeB\x60\x82", "Unexpected PNG layout")


def matching_png(floor, map_id, grid):
    require(floor in ("parter","pietro") and type(map_id) is int and map_id>0
            and isinstance(grid,str) and SHA.fullmatch(grid), "Not a validated native floor")
    if not INDEX.is_file() or not NAMES.is_file(): return None
    raw=read_plain(INDEX,8192)
    manifest=json.loads(raw,object_pairs_hook=unique_object)
    require(type(manifest) is dict and set(manifest)=={"format","registry_sha256","floors"}
            and manifest["format"]==FORMAT and type(manifest["floors"]) is dict
            and set(manifest["floors"])=={"parter","pietro"},"Unknown named-preview index")
    digest=manifest["registry_sha256"]
    require(type(digest) is str and SHA.fullmatch(digest),"Missing name registry digest")
    if hashlib.sha256(read_plain(NAMES,100000)).hexdigest()!=digest: return None
    item=manifest["floors"][floor]
    require(type(item) is dict and set(item)==
            {"map_id","grid_sha256","file","image_sha256","label_count"},"Invalid index entry")
    if item["map_id"]!=map_id or item["grid_sha256"]!=grid: return None
    filename=item["file"]
    require(isinstance(filename,str),"Unexpected preview name")
    match=FILE.fullmatch(filename)
    require(match and match.group(1)==floor and int(match.group(2))==map_id
            and match.group(3)==grid[:16] and match.group(4)==digest[:12],
            "Named image file not bound to current floor and registry")
    require(type(item["label_count"]) is int and 1<=item["label_count"]<=64
            and isinstance(item["image_sha256"],str) and SHA.fullmatch(item["image_sha256"]),
            "Invalid named image metadata")
    raw=read_plain(MEDIA/filename,LIMIT)
    require(hashlib.sha256(raw).hexdigest()==item["image_sha256"],
            "Cached named preview modified after generation")
    validated_png(raw)
    return raw

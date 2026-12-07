#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Authenticated Media index of *saved* Viomi named-map snapshots.

This is NOT a current map proof and it never communicates with the robot.
The immutable floor archives, private name registry and generated PNG files
are checked before publishing the archive gallery index. May run while the
robot has only unfinished_* data. Cannot authorize room/zone cleaning.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

import native_room_diagnostics as native
import manual_area_names as names
import private_named_hook as hook

BASE = Path("/config/viomi-map-manager")
INDEX = BASE / "named-preview-index-v1.json"
REGISTRY = names.FILE
GALLERY = Path("/media/viomi-native-preview/saved-map-gallery-v1.json")
IMAGE_DIR = Path("/media/viomi-native-preview")
FORMAT = "viomi-saved-map-gallery-v1"
FLOORS = ("parter", "pietro")
MAX_OUTPUT = 8 * 1024 * 1024


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def read_private(path: Path, limit=100000):
    require(not path.is_symlink() and path.is_file() and
            0 < path.stat().st_size <= limit, "Private map metadata unavailable or unsafe")
    return path.read_bytes()


def parse_json(raw):
    return json.loads(raw, object_pairs_hook=names.unique_pairs)


def validate_archive(arch_reader, floor, entry):
    _, identity, _ = arch_reader(floor)
    require(type(identity["id"]) is int and identity["id"] == entry["map_id"] and
            identity["grid"] == entry["grid_sha256"],
            "Saved snapshot no longer matches the original verified native floor")
    return identity


def build(registry_bytes, named_index_bytes, folder: Path,
          arch_reader=native.read_household_floor):
    registry = names.parse_document(parse_json(registry_bytes))
    stored = parse_json(named_index_bytes)
    require(type(stored) is dict and set(stored)=={"format","registry_sha256","floors"} and
            stored["format"]==hook.FORMAT and
            stored["registry_sha256"]==sha(registry_bytes) and
            set(stored["floors"])==set(FLOORS),
            "Private name-index mismatch")
    result={}
    for floor in FLOORS:
        entry=stored["floors"][floor]
        require(type(entry) is dict and set(entry)==
                {"map_id","grid_sha256","file","image_sha256","label_count"},
                "Invalid private map snapshot entry")
        identity=validate_archive(arch_reader,floor,entry)
        fp=names.key(floor,identity["id"],identity["grid"])
        saved_names=registry["snapshots"].get(fp, {}).get("names", {})
        require(type(saved_names) is dict and len(saved_names)==entry["label_count"] and
                0<len(saved_names)<=64,
                "Names are missing or refer to a different floor/version")
        filename=entry["file"]
        require(type(filename) is str and filename==
                f"{floor}-{identity['id']}-{identity['grid'][:16]}-{sha(registry_bytes)[:12]}-named.png" and
                isinstance(entry["image_sha256"],str) and hook.SHA.fullmatch(entry["image_sha256"]),
                "Unexpected private PNG filename/hash")
        png=read_private(folder / filename, 8*1024*1024)
        require(sha(png)==entry["image_sha256"],"Private PNG changed after validation")
        hook.validated_png(png)
        result[floor]={"map_id":identity["id"],
                       "grid_sha256":identity["grid"],
                       "file":filename,
                       "image_sha256":entry["image_sha256"],
                       "label_count":len(saved_names)}
    return {"format":FORMAT, "snapshot_only":True,
            "navigation_actions_allowed":False,
            "robot_current_floor_verified":False,
            "registry_sha256":sha(registry_bytes), "floors":result}


def atomic_publish(path, content):
    require(0<len(content)<=MAX_OUTPUT and path.parent.is_dir() and
            not path.parent.is_symlink() and not path.is_symlink(),
            "Invalid authenticated Media gallery destination")
    if path.exists():
        require(path.is_file() and path.stat().st_size<=MAX_OUTPUT,
                "Existing gallery index is not a regular small file")
        if path.read_bytes()==content:return False
    fd, temporary=tempfile.mkstemp(prefix=".saved-maps-gallery-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),0o644)
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
        dirfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(dirfd)
        finally:os.close(dirfd)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)
    return True


def publish():
    require(BASE.is_dir() and not BASE.is_symlink(), "Invalid Viomi private root")
    require(not names.LOCK.is_symlink(), "Unexpected name registry lock")
    with names.LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        registry_bytes=read_private(REGISTRY)
        index_bytes=read_private(INDEX,8192)
        data=build(registry_bytes,index_bytes,IMAGE_DIR)
        serial=json.dumps(data,ensure_ascii=True,sort_keys=True,
                          separators=(",",":"),allow_nan=False).encode("utf-8")
        require(sha(registry_bytes)==sha(read_private(REGISTRY)) and
                sha(index_bytes)==sha(read_private(INDEX,8192)),
                "Concurrent change in private map registry")
        # Publish two stable, authenticated *historical* PNG aliases. The
        # frontend never needs a JSON resolver (Media Source serves images).
        # Each alias is replaced only after its content was independently
        # validated against the matching saved native ZIP.
        aliases={}
        for floor, item in data["floors"].items():
            alias=IMAGE_DIR / ("saved-"+floor+"-named.png")
            source=read_private(IMAGE_DIR/item["file"],8*1024*1024)
            require(sha(source)==item["image_sha256"],
                    "Source PNG changed between verification and publication")
            aliases[floor]=atomic_publish(alias,source)
        changed=atomic_publish(GALLERY,serial)
    return {"published":changed,"aliases_changed":aliases,
            "floor_count":len(data["floors"]),
            "labels":sum(x["label_count"] for x in data["floors"].values()),
            "private_media_index":str(GALLERY),
            "saved_copy_not_active_map":True,
            "robot_commands":0}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    require(args.apply, "Requires explicit --apply")
    print(json.dumps(publish(),ensure_ascii=False))


if __name__=="__main__":
    try:main()
    except (ValueError,OSError,RuntimeError) as err:
        raise SystemExit("ERROR: "+str(err)) from None

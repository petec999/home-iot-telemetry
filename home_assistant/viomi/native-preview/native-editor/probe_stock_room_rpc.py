#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""READ-ONLY static Viomi V8 3.5.3_0017 room RPC evidence in saved firmware.

Scans EXISTING extracted SquashFS images from the owner's previously saved
official stock V8 firmware (/config/viomi-firmware/offline-analysis-*/).
No robot access, no firmware load or execution, no map or HA config writes.

Uses unsquashfs -ls / -cat ONLY for RobotApp and everest-server ELF files;
does not mount or extract images to disk. Prints exact command-name presence
and aggregate dispatch-related string counts, NEVER private paths/addresses,
map IDs, key material, native map hashes or bytes of unknown strings.

Presence of 'arrange_room' or 'rename_room' does NOT prove correct V8 RPC
parameters or that a firmware handler safely changes a persisted map.
Absence of a string does NOT prove a command is unsupported (indirect calls).
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

MAX_IMAGES=6
MAX_COMPRESSED=64*1024*1024
MAX_ELF=48*1024*1024
ROOT=Path("/config/viomi-firmware")
EXPECTED_ROLES=("RobotApp","everest-server")
METHODS=("arrange_room","rename_room","map_plan",
         "get_map","set_map","set_newmap","set_resetmap")
KEYS=("pointArr","roomArr","mapID","mapId","roomID","roomId")
UNSAFE_DEFAULT=False
PARTS=re.compile(r"^[A-Za-z0-9._/+\-]{1,140}$")


def need(ok,why):
    if not ok:
        raise ValueError(why)


def match_literal(data: bytes,token: str) -> dict:
    """Bounded exact raw symbol hit; also report C-string-boundary evidence."""
    need(type(data) is bytes and len(data)<=MAX_ELF and
         type(token) is str and 0<len(token)<=40 and token.isascii(),
         "Unexpected firmware diagnostic input")
    raw=token.encode("ascii")
    offsets=[m.start() for m in re.finditer(re.escape(raw),data)]
    # Whole token bounded by non-identifier bytes. Only this is evidence,
    # never fuzzy substring inside a longer command (e.g. _arrange_room).
    def identifier(value):
        return 48<=value<=57 or 65<=value<=90 or 97<=value<=122 or value==95
    exact=[p for p in offsets if
           (p==0 or not identifier(data[p-1])) and
           (p+len(raw)==len(data) or not identifier(data[p+len(raw)]))]
    return {
        "whole_token_observed":bool(exact),
        "exact_cstring_observed":any(
            p+len(raw)<len(data) and data[p+len(raw)]==0
            and (p==0 or data[p-1] in (0,10,13,32)) for p in exact),
        "occurrences_capped":min(1000,len(exact)),
    }


def scan_binary(data:bytes,role:str)->dict:
    need(role in EXPECTED_ROLES and type(data) is bytes
         and 0<len(data)<=MAX_ELF,"Unknown firmware ELF binary")
    return {
        "role":role,
        "is_elf":data[:4]==b"\x7fELF",
        "methods":{method:match_literal(data,method) for method in METHODS},
        "parameter_key_strings":{
            key:match_literal(data,key)["whole_token_observed"] for key in KEYS
        },
        "native_rpc_dispatch_verified":False,
        "verified_v8_rpc_schema":False,
        "firmware_native_room_edit_authorized":False,
    }


def _regular(path:Path,root:Path):
    # Refuse symlinked root or files; all source paths must be underneath
    # the exact previously established firmware-analysis folder.
    need(root.is_dir() and not root.is_symlink() and
         path.is_file() and not path.is_symlink(),
         "Unexpected stock firmware directory or image")
    rel=path.relative_to(root)
    need(len(rel.parts)==2 and rel.parts[0].startswith("offline-analysis-") and
         rel.parts[1].startswith("image-") and rel.suffix==".bin" and
         all(not x.is_symlink() for x in path.parents if x!=root and
             root in x.parents),
         "Unexpected stock firmware image location")
    st=path.stat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and
         0<st.st_size<=MAX_COMPRESSED,
         "Stock firmware image too large or not regular")


def inspect_image(image:Path,root:Path,unsquashfs:str)->dict:
    _regular(image,root)
    listing=subprocess.run(
        [unsquashfs,"-processors","1","-ls",str(image)],
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        timeout=90,check=False)
    if listing.returncode:
        return {"source_is_squashfs":False,"status":"unreadable_image"}
    lines=listing.stdout.decode("utf-8","replace").splitlines()
    # Parse only listed SquashFS paths and select exact requested binary roles.
    selected={}
    for line in lines:
        if "squashfs-root/" not in line:
            continue
        path=line.split("squashfs-root/",1)[1].strip()
        if not PARTS.fullmatch(path) or ".." in Path(path).parts:
            continue
        base=path.rsplit("/",1)[-1]
        if base in EXPECTED_ROLES and base not in selected:
            selected[base]=path
    result=[]
    for role in EXPECTED_ROLES:
        if role not in selected:
            continue
        fetched=subprocess.run(
            [unsquashfs,"-processors","1","-cat",str(image),selected[role]],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            timeout=90,check=False)
        if fetched.returncode or len(fetched.stdout)>MAX_ELF:
            result.append({"role":role,"status":"binary_not_readable"})
            continue
        item=scan_binary(fetched.stdout,role)
        result.append({"status":"inspected",**item})
    return {
        "source_is_squashfs":True,
        "status":"inspected" if result else "no_requested_binaries",
        "binaries":result,
    }


def run(root:Path=ROOT)->dict:
    need(root==ROOT and root.is_dir() and not root.is_symlink(),
         "Use the preexisting offline firmware directory")
    unsquashfs=shutil.which("unsquashfs")
    need(unsquashfs is not None,"unsquashfs is not installed")
    images=sorted(root.glob("offline-analysis-*/image-*.bin"))
    need(0<len(images)<=MAX_IMAGES,"No supported or too many saved stock images")
    results=[]
    for path in images:
        try:
            results.append(inspect_image(path,root,unsquashfs))
        except (ValueError,OSError,subprocess.TimeoutExpired):
            results.append({"status":"image_unqualified"})
    found=[b for item in results for b in item.get("binaries",[])
           if b.get("status")=="inspected"]
    return {
        "format":"viomi-stock-v8-offline-room-rpc-evidence-v1",
        "source":"previously_extracted_official_stock_firmware",
        "mode":"read_only",
        "images_examined":len(images),
        "binary_roles_examined":len(found),
        "role_evidence":found,
        "room_rpc_method_observed":any(
            b["methods"]["arrange_room"]["whole_token_observed"] for b in found),
        "room_rename_method_observed":any(
            b["methods"]["rename_room"]["whole_token_observed"] for b in found),
        "native_rpc_dispatch_verified":False,
        "v8_wire_schema_verified":False,
        "firmware_native_room_edit_authorized":False,
        "files_modified":False,
        "robot_accessed":False,
        "robot_commands":0,
        "private_paths_or_hashes_reported":False,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:
        source=(b"\x7fELF\x00arrange_room\x00mapID\x00"+
                b"rename_room\x00arrange_room_extra\x00")
        item=scan_binary(source,"RobotApp")
        assert item["methods"]["arrange_room"]["whole_token_observed"]
        assert item["methods"]["rename_room"]["exact_cstring_observed"]
        assert item["parameter_key_strings"]["mapID"]
        assert not item["native_rpc_dispatch_verified"]
        assert not scan_binary(b"\x7fELF\x00extra_arrange_room\x00",
                               "everest-server")["methods"]["arrange_room"]["whole_token_observed"]
        print("PASS: strict command literal boundaries, no hardware authorization")
        return 0
    import json
    report=run()
    print(json.dumps(report,ensure_ascii=False,sort_keys=True,allow_nan=False))
    return 0 if report["binary_roles_examined"] else 2


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (ValueError,TypeError,OSError,subprocess.SubprocessError) as err:
        # Never output private filenames nor arbitrary untrusted binary bytes.
        import json
        print(json.dumps({
            "format":"viomi-stock-v8-offline-room-rpc-evidence-v1",
            "status":"refused",
            "error_type":type(err).__name__,
            "firmware_native_room_edit_authorized":False,
            "robot_accessed":False,
        }))
        raise SystemExit(2)

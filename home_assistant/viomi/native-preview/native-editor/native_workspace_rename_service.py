#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-pinned, read-only service for native room-name previews.

No request-controlled paths, native bytes in responses, writes or robot APIs.
Trusted private pins are installed separately by the owner after independently
regenerating the corresponding PNGs. Never learn pins from GUI input.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import zipfile
import zlib

import native_workspace_rename_intent as intent
import native_rename_preflight as archives

FLOORS=("parter","pietro")
PINS_FORMAT="viomi-native-rename-source-pins-v1"
RESULT_FORMAT="viomi-native-rename-service-result-v1"
MAX_PINS=4096


def need(ok):
    if not ok:
        raise ValueError("Unqualified private snapshot")


def _pairs(items):
    result={}
    for k,v in items:
        need(k not in result)
        result[k]=v
    return result


def _read(path,limit,private=False):
    path=Path(path)
    need(path.is_absolute() and path.resolve(strict=True)==path)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|getattr(os,"O_CLOEXEC",0))
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and 0<s.st_size<=limit and
             (not private or stat.S_IMODE(s.st_mode)&0o077==0))
        data=f.read(s.st_size+1)
        key=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_mode)
        need(len(data)==s.st_size and key(s)==key(os.fstat(f.fileno()))==key(path.lstat()))
        return data


def _pins(raw):
    need(type(raw) is bytes and 0<len(raw)<=MAX_PINS)
    v=json.loads(raw.decode("utf-8"),object_pairs_hook=_pairs,
                 parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
    need(type(v) is dict and set(v)=={"format","sources"} and v["format"]==PINS_FORMAT)
    s=v["sources"]
    need(type(s) is dict and set(s)==set(FLOORS))
    for row in s.values():
        need(type(row) is dict and set(row)=={"archive_sha256","workspace_png_sha256"}
             and all(intent.valid_sha(x) for x in row.values()))
    return s


def validate_request(request,mrpt,*,config_dir,media_dir):
    """Only fixed local floor filenames. All arguments except request are
    trusted server setup values, never websocket fields.
    """
    need(type(request) is str and 0<len(request)<=intent.MAX_INTENT)
    raw=request.encode("utf-8")
    doc=intent.parse_intent(raw)
    floor=doc["archive_label"]
    config=Path(config_dir)
    media=Path(media_dir)
    need(config.is_absolute() and media.is_absolute() and floor in FLOORS)
    pins_path=config/"viomi-map-manager"/"native-rename-source-pins-v1.json"
    pin_bytes=_read(pins_path,MAX_PINS,private=True)
    pins=_pins(pin_bytes)[floor]
    need(doc["archive_sha256"]==pins["archive_sha256"] and
         doc["workspace_png_sha256"]==pins["workspace_png_sha256"])
    archive_path=config/"viomi-map-manager"/"floor-control"/(floor+".zip")
    png_path=media/("saved-"+floor+"-native-workspace-v1.png")
    archive=_read(archive_path,archives.MAX_ARCHIVE)
    png=_read(png_path,intent.MAX_PNG)
    result=intent.validate(raw,archive,png,mrpt,archive_label=floor,
        expected_archive_sha256=pins["archive_sha256"],
        expected_workspace_sha256=pins["workspace_png_sha256"])
    # The response must describe exactly the snapshot just checked.
    need(_read(pins_path,MAX_PINS,private=True)==pin_bytes and
         _read(archive_path,archives.MAX_ARCHIVE)==archive and
         _read(png_path,intent.MAX_PNG)==png)
    for k in ("hypothetical_native_delta_verified","source_bound_ordinal_resolved",
              "trusted_source_pins_matched","all_non_name_room_fields_preserved",
              "cleaning_plan_parameters_preserved","cleaning_plan_room_count_and_order_preserved",
              "all_non_catalogue_files_preserved","source_files_unchanged"):
        need(result[k] is True)
    for k in ("firmware_map_write_authorized","navigation_authorized","persistence_verified",
              "live_map_identity_verified","private_inputs_exported"):
        need(result[k] is False)
    updates=result["exact_plan_name_mirrors_previewed"]
    need(type(updates) is int and 0<=updates<=16384 and
         (doc["update_exact_plan_name_mirrors"] or updates==0))
    # Do NOT return the request, private hashes, IDs, names, filenames,
    # detailed exceptions, or the candidate catalogue.
    return {"format":RESULT_FORMAT,"hypothetical_native_delta_verified":True,
            "all_non_name_room_fields_preserved":True,
            "cleaning_plan_parameters_preserved":True,
            "source_files_unchanged":True,
            "exact_plan_name_mirrors_previewed":updates,
            "update_exact_plan_name_mirrors":doc["update_exact_plan_name_mirrors"],
            "firmware_map_write_authorized":False,"navigation_authorized":False,
            "persistence_verified":False}


def safe_validate(request,mrpt,*,config_dir,media_dir):
    """Failure payload intentionally has no exception details."""
    try:
        return validate_request(request,mrpt,config_dir=config_dir,media_dir=media_dir)
    except (OSError,ValueError,TypeError,KeyError,OverflowError,UnicodeError,RuntimeError,
            zipfile.BadZipFile,zlib.error):
        return None

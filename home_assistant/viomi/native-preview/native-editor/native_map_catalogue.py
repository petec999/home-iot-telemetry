#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Discover ALL supported native V8 0017 maps from an already-verified snapshot.

Map-agnostic read-only model: no hardcoded parter/pietro, K11, image dimensions,
number of maps, labels or room IDs. The caller supplies verified private bytes
from an independently trusted capture and the separately SHA-pinned native_mrpt
parser used by the existing project. This tool NEVER writes to a robot or HA.

A successful catalogue is NOT an authorization to mutate native rooms.
"""
from __future__ import annotations

import hashlib
import re
from typing import Mapping

import customer_map_codec as customer

MAX_FILES = 128
MAX_TOTAL = 96 * 1024 * 1024
SCHEME = re.compile(r"log/scheme_data\.info([1-9][0-9]{0,9})\Z")
NAME = "log/customer_map_list_path.plan"
SLAM = "log/carto_slam.data"
SUPPORTED_ADAPTER = "viomi-v8-stock-3.5.3_0017"
FORMAT = "viomi-native-multimap-catalogue-v1"


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def select(files: Mapping[str,bytes]):
    """Require bounded, already-materialized bytes; never follow filesystem paths."""
    need(isinstance(files,Mapping) and 1 <= len(files) <= MAX_FILES,
         "Missing or excessive private snapshot files")
    size=0
    for name,payload in files.items():
        need(type(name) is str and len(name) < 150 and
             not any(c in name for c in ("..","\\","\0","\n","\r")) and
             type(payload) is bytes and len(payload) <= customer.LIMIT,
             "Unexpected private snapshot member")
        size+=len(payload)
    need(size<=MAX_TOTAL and NAME in files and files[NAME],
         "Missing or oversized native catalogue")
    return files


def decoded_catalogue(files, decoder) -> dict:
    """Return one identity and conservative capability record per native map.

    * Independent reconstructed decoders must agree on native room counts
      and map IDs.
    * Every map ID must have a matching scheme file for its own snapshot.
    * Only the active map may be checked against carto_slam.data.
    * Unknown firmware version, duplicate maps or inconsistent structural
      records leave the map unqualified; NO automatic migration.
    """
    sources=select(files)
    need(callable(getattr(decoder,"map_list",None)) and
         callable(getattr(decoder,"scheme_file",None)) and
         callable(getattr(decoder,"grid_file",None)),
         "Pinned native MRPT decoder is required")
    base=sources[NAME]
    our=customer.catalogue(base)
    vendor=decoder.map_list(base)
    obj=customer.verified_roundtrip(base)
    need(vendor.get("version")==0 and vendor.get("all_bytes_consumed") is True
         and vendor.get("map_ids")==our["available_map_ids"] and
         vendor.get("current",{}).get("map_id")==obj.current.map_id and
         len(vendor.get("maps",[]))==len(obj.maps),
         "Independent native catalogue decoders disagree")
    for p,q in zip(obj.maps,vendor["maps"]):
        need(p.map_id==q.get("map_id") and len(p.rooms)==len(q.get("rooms",[]))
             and len(p.plans)==len(q.get("plans",[])),
             "Independent native room/plan count disagreement")

    schemes={}
    for path in sources:
        match=SCHEME.fullmatch(path)
        if match:
            mid=int(match.group(1))
            need(mid <= 0xffffffff and mid not in schemes,
                 "Duplicate or invalid native scheme filename")
            schemes[mid]=path
        elif path.startswith("log/scheme_data.info"):
            raise ValueError("Unsupported native scheme filename")
    ids=our["available_map_ids"]
    catalogue_flags=list(our["integrity_flags"])
    if obj.current.map_id not in ids:
        catalogue_flags.append("active_map_not_in_saved_list")
    if set(schemes)-set(ids):
        catalogue_flags.append("orphan_native_scheme")

    finished=None
    finished_problem=None
    if SLAM in sources:
        try:
            finished=decoder.grid_file(sources[SLAM])
            need(finished.get("complete_grid_object_validated") is True,
                 "Incomplete active grid")
        except (ValueError,TypeError,KeyError,AttributeError):
            finished_problem="invalid_active_finished_grid"
    else:
        finished_problem="missing_active_finished_grid"

    report=[]
    for plan in obj.maps:
        mid=plan.map_id
        warnings=list(catalogue_flags)
        path=schemes.get(mid)
        source_scheme=None
        parsed=None
        if not path:
            warnings.append("missing_native_scheme")
        else:
            source_scheme=sources[path]
            try:
                parsed=decoder.scheme_file(source_scheme)
                need(parsed.get("version")==1 and parsed.get("all_bytes_consumed") is True,
                     "Unsupported scheme container version")
                grid=parsed["grid"]
                need(grid.get("complete_grid_object_validated") is True,
                     "Unsupported complete native grid")
                if len(parsed["areas"]) != len(plan.rooms):
                    warnings.append("scheme_area_room_count_mismatch")
                if parsed.get("scheme_fields_4_8",[]) and \
                        any(type(v) is not int for v in parsed["scheme_fields_4_8"]):
                    warnings.append("unknown_scheme_fields")
            except (ValueError,TypeError,KeyError,AttributeError):
                parsed=None
                warnings.append("unsupported_native_scheme_grammar")
        if mid==obj.current.map_id:
            if plan!=obj.current:
                warnings.append("active_native_plan_differs_from_saved_entry")
            if finished_problem:
                warnings.append(finished_problem)
            elif parsed:
                sg=parsed["grid"]
                for key in ("width","height","bounds_and_resolution_raw","cells_sha256"):
                    if sg.get(key)!=finished.get(key):
                        warnings.append("active_scheme_slam_grid_mismatch")
                        break
        if mid==0:
            warnings.append("zero_native_map_id")

        # Identity uses the actual native source material, not PNG labels
        # or guessed physical-floor descriptions.
        digest=sha(source_scheme) if source_scheme is not None else None
        grid_digest=parsed["grid"]["cells_sha256"] if parsed else None
        identity=None
        if digest and grid_digest:
            identity=sha((
                SUPPORTED_ADAPTER + "\n" + str(mid) + "\n" +
                our["map_list_sha256"] + "\n" + digest + "\n" + grid_digest
            ).encode("ascii"))
        status=("qualified_read_only" if not warnings and parsed is not None
                else "unqualified_read_only")
        report.append({
            "map_id":mid,
            "source_identity_sha256":identity,
            "catalogue_sha256":our["map_list_sha256"],
            "scheme_sha256":digest,
            "grid_sha256":grid_digest,
            "grid_width":parsed["grid"]["width"] if parsed else None,
            "grid_height":parsed["grid"]["height"] if parsed else None,
            "observed_native_room_records":len(plan.rooms),
            "observed_native_area_records":len(parsed["areas"]) if parsed else None,
            "observed_cleaning_plans":len(plan.plans),
            "source_is_active_catalogue_map":mid==obj.current.map_id,
            "status":status,
            "issues":sorted(set(warnings)),
            "full_native_scheme_decoded":parsed is not None,
            "area_to_room_semantics_verified":False,
            "firmware_native_room_ids_verified":False,
            "native_edit_supported":False,
            "navigation_authorized":False,
        })
    return {
        "format":FORMAT,
        "adapter":SUPPORTED_ADAPTER,
        "catalogue_roundtrip_exact":our["roundtrip_byte_exact"],
        "native_map_count":len(ids),
        "active_map_id":obj.current.map_id,
        "discovered_scheme_count":len(schemes),
        "maps":report,
        "unknown_firmware_supported":False,
        "physical_floor_verified":False,
        "device_map_write_authorized":False,
        "robot_commands":0,
        "filesystem_writes":0,
        "editor_capabilities":{
            "read_native_room_records":True,
            "preview_native_edit_proposal":False,
            "split_native_room":False,
            "merge_native_rooms":False,
            "rename_native_room":False,
            "commit_native_map":False,
        },
        "qualification_note":"only customer-list exact no-op and full reconstructed scheme read; no vendor-qualified split/rewrite",
    }

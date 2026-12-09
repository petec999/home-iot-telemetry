#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""READ-ONLY private Viomi V8 door/room-ID evidence on saved native archives.

This does not call the device, send MIoT/MiIO methods, write map archives,
change Home Assistant or publish sensitive map contents. Outputs only small
aggregate counts/flags and type-only errors (no exception text).
The original complete schemes are parsed independently with the pinned
stock 0017 MRPT reader and our byte-exact container reader before comparison.

No identity, door field or candidate command is promoted to native WRITE
permission. There is no "write" or "apply" CLI argument.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile

import customer_map_codec as customers
import native_door_evidence as doors
import native_map_catalogue as catalogue
import native_scheme_container as schemes

FLOORS=("parter","pietro")
PUB_SHA="ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4"
FORMAT="viomi-private-native-door-evidence-v1"


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def pinned_decoder(directory):
    source=directory/"native_mrpt.py"
    need(source.is_file() and not source.is_symlink() and
         hashlib.sha256(source.read_bytes()).hexdigest()==PUB_SHA,
         "Reference native MRPT decoder differs")
    spec=importlib.util.spec_from_file_location("_pinned_viomi_door_evidence",source)
    need(spec is not None and spec.loader is not None,
         "Cannot load pinned reference decoder")
    value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def inspect_files(files: dict, mrpt):
    need(type(files) is dict,"Unexpected native archive data")
    sources=catalogue.select(files)
    listing=customers.verified_roundtrip(sources[catalogue.NAME])
    report=catalogue.decoded_catalogue(sources,mrpt)
    matches=[]
    for found in report["maps"]:
        mid=found["map_id"]
        native=next((x for x in listing.maps if x.map_id==mid),None)
        need(native is not None,"Catalogue entry has no native customer plan")
        blob=sources.get("log/scheme_data.info"+str(mid))
        if found["status"]!="qualified_read_only" or type(blob) is not bytes:
            matches.append({
                "status":"source_unqualified",
                "room_count":len(native.rooms),
                "issue_type":"catalogue_or_native_scheme",
                "firmware_native_room_edit_supported":False,
            })
            continue
        try:
            scheme=schemes.verified_roundtrip(blob,mrpt)
            value=doors.profile(native,scheme,mrpt)
            # Strict source data privacy: every identity, room ID and spatial
            # coordinate remains in process memory, never emitted in output.
            matches.append({
                "status":"candidate_door_structure_recognized",
                "room_count":value["room_count"],
                "area_candidate_doors":value["area_candidate_door_records"],
                "scheme_candidate_doors":value["scheme_candidate_door_records"],
                "areas_with_candidate_doors":value["areas_with_candidate_doors"],
                "exact_byte_repeat_groups_across_areas":
                    value["exact_door_pattern_repeats_between_areas"],
                "approx_endpoint_repeat_groups_across_areas":
                    value["endpoint_geometry_repeat_groups_between_areas"],
                "candidate_integer_room_id_correlations":
                    value["candidate_integer_fields_matching_existing_room_id_count"],
                "native_door_adjacency_semantics_known":False,
                "native_id_allocation_known":False,
                "firmware_native_room_edit_supported":False,
            })
        except (ValueError,TypeError,KeyError,AttributeError) as err:
            matches.append({
                "status":"door_structure_unqualified",
                "room_count":len(native.rooms),
                "issue_type":type(err).__name__,
                "firmware_native_room_edit_supported":False,
            })
    return {
        "map_count":len(matches),
        "maps":matches,
        "all_door_structures_recognized":bool(matches) and all(
            m["status"]=="candidate_door_structure_recognized" for m in matches),
        "native_id_allocation_known":False,
        "door_adjacency_semantics_known":False,
        "firmware_native_room_edit_supported":False,
        "existing_files_modified":False,
        "robot_commands":0,
    }


def run(*,floor="both",backend=None,decoder=None):
    need(floor in (*FLOORS,"both"),"Unknown requested floor")
    selected=FLOORS if floor=="both" else (floor,)
    if backend is None:
        import native_room_diagnostics as backend
    if decoder is None:
        with tempfile.TemporaryDirectory(prefix="viomi-native-door-evidence-") as tmp:
            toolkit=backend.toolkit_path(Path(tmp),None)
            decoder=pinned_decoder(toolkit)
            return run(floor=floor,backend=backend,decoder=decoder)
    results=[]
    for slot in selected:
        try:
            _,_,files=backend.read_household_floor(slot)
            results.append({"slot":slot,"status":"read_only_check",
                            **inspect_files(files,decoder)})
        except (ValueError,TypeError,KeyError,AttributeError,OSError) as exc:
            results.append({"slot":slot,"status":"unqualified_snapshot",
                            "issue_type":type(exc).__name__,
                            "all_door_structures_recognized":False,
                            "firmware_native_room_edit_supported":False})
    return {
        "format":FORMAT,
        "mode":"read_only",
        "source":"already-verified saved native archives",
        "floors":results,
        "all_floors_door_structures_recognized":bool(results) and all(
            x.get("all_door_structures_recognized") is True
            for x in results),
        "native_id_allocation_known":False,
        "door_adjacency_semantics_known":False,
        "firmware_native_room_edit_supported":False,
        "robot_accessed":False,
        "robot_commands":0,
        "existing_files_modified":False,
        "private_room_ids_reported":False,
        "private_geometry_reported":False,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--floor",choices=(*FLOORS,"both"),default="both")
    args=parser.parse_args()
    output=run(floor=args.floor)
    print(json.dumps(output,ensure_ascii=False,sort_keys=True,allow_nan=False))
    return 0 if output["all_floors_door_structures_recognized"] else 2


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (ValueError,TypeError,KeyError,AttributeError,OSError) as exc:
        # Never echo exception body: source errors may contain private data.
        print(json.dumps({
            "format":FORMAT,"status":"refused",
            "issue_type":type(exc).__name__,
            "firmware_native_room_edit_supported":False,
            "robot_accessed":False,
        }))
        raise SystemExit(2)

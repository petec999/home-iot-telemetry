#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""READ-ONLY native CCleanRoom↔CAreaGeneration correspondence audit in HA.

Read already-verified private floor ZIP snapshots through the existing
double-read household archive reader, without accessing the vacuum.
Correlate every native room ID to native area index, center/anchor, and
grid-cell-backed boundary candidates; never assume index-based pairing.

Only status/count/boolean diagnostics are printed: NO private native map IDs,
real room numbers/names, coordinate points, private hashes or raw pixels.
There is NO file, HA, firmware, robot or map write action in this script.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile

import customer_map_codec as customers
import native_area_codec as native_areas
import native_map_catalogue as catalogue
import native_room_binding as binding
import native_scheme_container as schemes

FLOORS=("parter","pietro")
PUB_SHA="ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4"
FORMAT="viomi-private-room-area-binding-audit-v1"


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def pinned_decoder(directory):
    source=directory/"native_mrpt.py"
    need(source.is_file() and not source.is_symlink() and
         hashlib.sha256(source.read_bytes()).hexdigest()==PUB_SHA,
         "Reference native MRPT decoder differs")
    spec=importlib.util.spec_from_file_location("_pinned_viomi_room_binding",source)
    need(spec is not None and spec.loader is not None,
         "Cannot load pinned reference decoder")
    value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def inspect_files(files: dict, mrpt) -> dict:
    need(type(files) is dict,"Unexpected native archive data")
    sources=catalogue.select(files)
    listing=customers.verified_roundtrip(sources[catalogue.NAME])
    report=catalogue.decoded_catalogue(sources,mrpt)
    matches=[]
    for found in report["maps"]:
        mid=found["map_id"]
        native=next((x for x in listing.maps if x.map_id==mid),None)
        need(native is not None,"Catalogue entry has no native customer plan")
        path="log/scheme_data.info"+str(mid)
        blob=sources.get(path)
        if found["status"]!="qualified_read_only" or type(blob) is not bytes:
            matches.append({
                "status":"source_unqualified",
                "room_count":len(native.rooms),
                "matched_count":0,
                "issue_type":"catalogue_or_native_scheme",
                "native_edit_supported":False,
            })
            continue
        try:
            scheme=schemes.verified_roundtrip(blob,mrpt)
            linked=binding.match(native,scheme,mrpt)
            report_counts=binding.privacy_summary(linked)
            matches.append({
                "status":"all_existing_native_room_area_links_corroborated",
                "room_count":report_counts["native_room_count"],
                "matched_count":report_counts["unique_room_matches"],
                "boundary_point_count":report_counts["boundary_point_count"],
                "candidate_door_count":report_counts["candidate_door_count"],
                "all_anchors_corroborated":
                    report_counts["all_reference_anchors_corroborated"],
                "all_native_plan_references_known":
                    report_counts["cleaning_plan_rooms_reference_known_ids"],
                "native_edit_supported":False,
            })
        except (ValueError,TypeError,KeyError,AttributeError) as err:
            matches.append({
                "status":"binding_unqualified",
                "room_count":len(native.rooms),
                "matched_count":0,
                "issue_type":type(err).__name__,
                "native_edit_supported":False,
            })
    return {
        "map_count":len(matches),
        "maps":matches,
        "all_room_area_links_corroborated":bool(matches) and all(
            m["status"]=="all_existing_native_room_area_links_corroborated"
            for m in matches),
        "native_edit_supported":False,
        "room_id_allocation_verified":False,
        "door_adjacency_semantics_verified":False,
        "robot_commands":0,
        "existing_files_modified":False,
    }


def run(*,floor="both",backend=None,decoder=None):
    need(floor in (*FLOORS,"both"),"Unknown requested floor")
    selected=FLOORS if floor=="both" else (floor,)
    if backend is None:
        import native_room_diagnostics as backend
    if decoder is None:
        with tempfile.TemporaryDirectory(prefix="viomi-native-room-link-audit-") as tmp:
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
                            "all_room_area_links_corroborated":False,
                            "native_edit_supported":False})
    return {
        "format":FORMAT,
        "source":"already-verified native floor snapshots",
        "mode":"read_only",
        "floors":results,
        "all_floor_links_corroborated":bool(results) and all(
            x.get("all_room_area_links_corroborated") is True
            for x in results),
        "firmware_native_room_add_or_split_supported":False,
        "native_map_rewrite_authorized":False,
        "robot_accessed":False,
        "robot_commands":0,
        "existing_files_modified":False,
        "private_room_ids_reported":False,
        "private_coordinates_reported":False,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--floor",choices=(*FLOORS,"both"),default="both")
    args=parser.parse_args()
    output=run(floor=args.floor)
    print(json.dumps(output,ensure_ascii=False,sort_keys=True,allow_nan=False))
    return 0 if output["all_floor_links_corroborated"] else 2


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (ValueError,TypeError,KeyError,AttributeError,OSError) as err:
        # Never echo exception content: may contain private native coordinates.
        print(json.dumps({
            "format":FORMAT,"status":"refused",
            "issue_type":type(err).__name__,
            "firmware_native_room_add_or_split_supported":False,
            "robot_accessed":False,
        }))
        raise SystemExit(2)

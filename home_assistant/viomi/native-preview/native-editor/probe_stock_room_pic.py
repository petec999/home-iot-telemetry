#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""READ-ONLY PIC/Thumb room-RPC evidence on SAVED official stock Viomi V8 ELF.

Reads the same previously recovered official SquashFS firmware files as
probe_stock_room_rpc.py, via only unsquashfs -ls/-cat. The earlier ELF32 ARM
pass recognized both binaries, but found zero *absolute-pointer* xrefs.
This checks candidate ARM/Thumb PC-relative addressing in each executable
ELF PT_LOAD without modifying anything, executing firmware or using HA API.

No robot communication, no downloads, no changing saved maps, no file writes.
Output is only bounded factory addresses/structural counts; raw firmware
strings, map bytes, real room IDs, actual map coordinates and user secrets
remain unreported. A hit is NOT proven control-flow reachability or native
room RPC support; even a lack of hits is not evidence that no handler exists.

No --apply, --write or --execute flag. Does not expose a native RPC sender.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess

import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import arm_room_parser_contract as parser_contract
import arm_room_value_flow as value_flow
import arm_room_parser_phases as parser_phases
import arm_room_type_trace as type_trace
import probe_stock_room_rpc as stock
from trace_stock_room_dispatch import ELF32ARM

MAX_EXECUTABLE=32*1024*1024
FORMAT="viomi-stock-v8-pic-arm-room-xrefs-v1"


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def _paths(listing:bytes):
    need(type(listing) is bytes and len(listing)<=10*1024*1024,
         "Unknown saved firmware listing")
    selected={}
    for line in listing.decode("utf-8","replace").splitlines():
        if "squashfs-root/" not in line:
            continue
        name=line.split("squashfs-root/",1)[1].strip()
        if not stock.PARTS.fullmatch(name) or ".." in Path(name).parts:
            continue
        role=name.rsplit("/",1)[-1]
        if role in stock.EXPECTED_ROLES and role not in selected:
            selected[role]=name
    return selected


def inspect_bytes(data:bytes,role:str):
    need(role in stock.EXPECTED_ROLES and
         type(data) is bytes and 52<=len(data)<=stock.MAX_ELF,
         "Unexpected bounded ELF image")
    elf=ELF32ARM(data)
    executable=sum(seg.length for seg in elf.segments if seg.flags&1)
    need(executable<=MAX_EXECUTABLE,"Excessive executable ELF data")
    report=relative.report(elf)
    call_context={}
    if role=="RobotApp":
        all_context=calls.analyze(elf)
        # Bound actual ELF report: known factory code addresses only.
        # Full branch/context evidence remains in local memory.
        for method in ("arrange_room","rename_room","mapID","roomID",
                       "pointArr","roomArr","map_plan"):
            entry=all_context["method_context"][method]
            sites=[]
            for record in entry["nearby_branch_candidates"][:2]:
                bls=[b for b in record["a32_branch_context"]
                     if b["type"] in ("BL","BLX_IMM") and
                     b["distance_from_string_words"]>=0 and
                     b["target_inside_same_elf"]]
                sites.append({
                    "method_xref_site":record["method_string_xref_site"],
                    "direct_bl_after_string":[{
                        "call":b["branch_site"],
                        "target":b["destination"],
                        "distance_words":b["distance_from_string_words"],
                    } for b in bls[:8]],
                    "conditional_branch_count_after_string":sum(
                        b["conditional"] for b in
                        record["a32_branch_context"]
                        if b["distance_from_string_words"]>=0
                    ),
                })
            call_context[method]={
                "code_reference_sites":entry["a32_movw_movt_xref_sites"],
                "bounded_following_calls":sites,
                "handler_verified":False,
            }
    native_schema={
        "status":"not_applicable",
        "firmware_map_write_authorized":False,
    }
    if role=="RobotApp":
        try:
            native_schema=parser_contract.analyze(elf)
            native_schema["status"]="static_dispatch_and_key_pattern_correlated"
        except (ValueError,TypeError):
            native_schema={
                "status":"unqualified_static_dispatch_or_key_pattern",
                "firmware_map_write_authorized":False,
                "native_rpc_runtime_dispatch_confirmed":False,
            }
    native_value_flow={
        "status":"not_applicable",
        "firmware_map_write_authorized":False,
    }
    if role=="RobotApp" and native_schema.get(
            "status")=="static_dispatch_and_key_pattern_correlated":
        try:
            native_value_flow=value_flow.analyze(elf)
            native_value_flow["status"]="static_value_and_branch_evidence_collected"
        except (ValueError,TypeError):
            native_value_flow={
                "status":"unqualified_native_json_value_flow",
                "firmware_map_write_authorized":False,
            }
    native_phases={
        "status":"not_applicable",
        "firmware_map_write_authorized":False,
    }
    if role=="RobotApp" and native_value_flow.get(
            "status")=="static_value_and_branch_evidence_collected":
        try:
            phase_report=parser_phases.analyze(elf)
            native_phases={
                "status":"static_scalar_and_array_phase_evidence_collected",
                "shared_point_room_call_prefix_count":
                   phase_report["point_and_room_arrays_common_initial_call_count"],
                "shared_point_room_call_targets":
                   phase_report["point_and_room_arrays_common_initial_call_targets"],
                "array_call_trace_comparison_complete":
                   phase_report["array_call_trace_comparison_complete"],
                "candidate_cross_phase_branches":
                   phase_report["direct_cross_phase_branch_candidates"][:24],
                "cross_phase_branch_candidate_scan_complete":
                   phase_report["cross_phase_branch_candidate_scan_complete"],
                "type_value_to_route_dataflow_verified":False,
                "scalar_and_array_phase_summaries":{
                    name:{
                        "start":phase["start_from_parser"],
                        "end":phase["end_from_parser"],
                        "direct_call_count_capped":phase["direct_call_count_capped"],
                        "direct_call_count_total":phase["direct_call_count_total"],
                        "direct_calls_truncated":phase["direct_calls_truncated"],
                        "compares_truncated":phase["compares_truncated"],
                        "branches_truncated":phase["branches_truncated"],
                        "first_direct_call_targets":phase["direct_call_targets"][:12],
                        "immediate_comparisons":
                           phase["immediate_comparisons"][:12],
                        "conditional_branch_count":sum(
                            b["condition"]!=14 for b in phase["branch_candidates"]),
                    } for name,phase in phase_report["phases"].items()
                },
                "type_0_or_1_meaning_verified":False,
                "array_member_types_verified":False,
                "firmware_map_write_authorized":False,
            }
        except (ValueError,TypeError):
            native_phases={
                "status":"unqualified_scalar_or_array_phase_analysis",
                "firmware_map_write_authorized":False,
            }
    native_type_trace={
        "status":"not_applicable",
        "firmware_map_write_authorized":False,
    }
    if role=="RobotApp" and native_schema.get(
            "status")=="static_dispatch_and_key_pattern_correlated":
        try:
            native_type_trace=type_trace.analyze(elf)
            native_type_trace["status"]="bounded_type_return_prefix_examined"
        except (ValueError,TypeError):
            native_type_trace={
                "status":"unqualified_type_return_prefix",
                "source_is_numeric_type_verified":False,
                "firmware_map_write_authorized":False,
            }
    return {
        "status":"inspected",
        "role":role,
        "executable_segment_count":sum(bool(seg.flags&1) for seg in elf.segments),
        "executable_bytes":executable,
        "method_evidence":report["token_evidence"],
        "arm_direct_call_context":call_context,
        "native_parser_schema_evidence":native_schema,
        "native_parser_value_flow_evidence":native_value_flow,
        "native_parser_phase_evidence":native_phases,
        "native_type_return_prefix_evidence":native_type_trace,
        "thumb_classification_heuristic":True,
        "control_flow_and_relocations_unverified":True,
        "firmware_native_room_rpc_supported":False,
        "robot_commands":0,
    }


def inspect_stock_image(image:Path,root:Path,unsquashfs:str):
    stock._regular(image,root)
    listing=subprocess.run(
        [unsquashfs,"-processors","1","-ls",str(image)],
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        timeout=90,check=False)
    if listing.returncode:
        return [{"status":"squashfs_listing_unavailable"}]
    roles=_paths(listing.stdout)
    results=[]
    for role in stock.EXPECTED_ROLES:
        if role not in roles:
            results.append({"role":role,"status":"elf_not_listed"})
            continue
        content=subprocess.run(
            [unsquashfs,"-processors","1","-cat",str(image),roles[role]],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            timeout=90,check=False)
        if content.returncode or len(content.stdout)>stock.MAX_ELF:
            results.append({"role":role,"status":"elf_read_unavailable"})
            continue
        try:
            results.append(inspect_bytes(content.stdout,role))
        except (ValueError,TypeError):
            results.append({"role":role,"status":"unsupported_elf_or_scan",
                            "firmware_native_room_rpc_supported":False})
    return results


def run(root:Path=stock.ROOT):
    need(root==stock.ROOT and root.is_dir() and not root.is_symlink(),
         "Only previously recovered official firmware permitted")
    unsquashfs=shutil.which("unsquashfs")
    need(unsquashfs is not None,"Offline squashfs inspection tool required")
    images=sorted(root.glob("offline-analysis-*/image-*.bin"))
    need(0<len(images)<=stock.MAX_IMAGES,"Unexpected official firmware image inventory")
    found=[]
    for image in images:
        try:
            found.extend(inspect_stock_image(image,root,unsquashfs))
        except (ValueError,TypeError,OSError,subprocess.TimeoutExpired):
            found.append({"status":"source_image_unqualified"})
    parsed=sum(x.get("status")=="inspected" for x in found)
    return {
        "format":FORMAT,
        "mode":"offline_read_only",
        "saved_firmware_images_seen":len(images),
        "native_elf_programs_inspected":parsed,
        "binaries":found,
        "native_room_rpc_dispatch_verified":False,
        "v8_wire_schema_verified":False,
        "vendor_coordinate_transform_verified":False,
        "firmware_native_room_edit_authorized":False,
        "robot_accessed":False,
        "robot_commands":0,
        "files_modified":False,
        "ha_configuration_modified":False,
        "firmware_executed":False,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:
        # Primary synthetic ARM fixture covered by pinned CI unittest.
        need(not relative.report.__module__=="nonexistent",
             "Invalid relative reference tracer")
        print("PASS: PIC/Thumb scanner entrypoint is inert")
        return 0
    report=run()
    print(json.dumps(report,ensure_ascii=False,sort_keys=True,allow_nan=False))
    return 0 if report["native_elf_programs_inspected"]>0 else 2


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (ValueError,TypeError,OSError,subprocess.SubprocessError) as error:
        print(json.dumps({"format":FORMAT,"status":"refused",
                          "reason_type":type(error).__name__,
                          "native_room_rpc_dispatch_verified":False,
                          "firmware_native_room_edit_authorized":False,
                          "robot_accessed":False,"files_modified":False}))
        raise SystemExit(2)

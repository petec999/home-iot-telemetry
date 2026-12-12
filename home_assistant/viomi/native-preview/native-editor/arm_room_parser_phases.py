#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded OFFLINE Viomi V8 0017 arrange_room scalar / array branch evidence.

Unlike naive one-field windows, this tool models the arrange_room parser as:
1) four adjacent scalar JSON key lookups, followed by SHARED validation;
2) pointArr key lookup followed by its array loop;
3) roomArr key lookup followed by its array loop.

Exact boundaries are inferred only from the six independently verified
MOVW/MOVT references and dispatcher parser entries. The actual C++ function
bounds are not proven. It recognizes A32 BL calls, CMP immediate and direct
conditional B instructions, and compares common function targets across
the two array parsing paths. Reports only factory-code addresses/counts and
whitelisted field labels, never arbitrary strings from the original ELF.

Evidence remains static and read-only; it cannot establish that type 1
means split, a real room is created, mapID matches the customer-map ID,
or points are in the correct robot coordinate frame. It has NO network,
files, subprocess, Home Assistant or robot action capability.
"""
from __future__ import annotations

from collections import Counter

import arm_room_parser_contract as parser
import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import arm_room_value_flow as value
from trace_stock_room_dispatch import ELF32ARM

MAX_PHASE_BYTES=0x2000
MAX_REPORT_CALLS=40
MAX_REPORT_COMPARES=32
MAX_REPORT_BRANCHES=40
MAX_CROSS_PHASE_ROUTES=24
FIELDS=("mapID","type","roomID","lang","pointArr","roomArr")


def need(ok,why):
    if not ok:
        raise ValueError(why)


def _phase(elf:ELF32ARM,start,end,base):
    need(type(start) is int and type(end) is int and type(base) is int
         and start%4==end%4==0 and base<=start<end<=base+MAX_PHASE_BYTES
         and elf.is_executable_va(start) and
         elf.is_executable_va(end-4),
         "Unknown bounded stock native parser region")
    bl=[]
    compares=[]
    branches=[]
    total_calls=0
    total_compares=0
    total_branches=0
    for site in range(start,end,4):
        word=relative.u32(elf,site)
        if word is None:
            continue
        decoded=calls.decode_a32_branch(word,site)
        if decoded:
            if decoded["kind"] in ("BL","BLX_IMM") and decoded["direct"]:
                total_calls+=1
                if len(bl)<MAX_REPORT_CALLS:
                    bl.append({
                        "offset_from_phase":hex(site-start),
                        "target":hex(decoded["destination"]),
                    })
            elif decoded["kind"]=="B":
                total_branches+=1
                if len(branches)<MAX_REPORT_BRANCHES:
                    branches.append({
                        "offset_from_phase":hex(site-start),
                        "condition":decoded["condition"],
                        "target":hex(decoded["destination"]),
                        "inside_firmware_code":
                          elf.is_executable_va(decoded["destination"]),
                    })
            continue
        compare=value.immediate_compare(word)
        if compare:
            total_compares+=1
            if len(compares)>=MAX_REPORT_COMPARES:
                continue
            compares.append({
                "offset_from_phase":hex(site-start),
                "operation":compare["operator"],
                "register":compare["register"],
                "constant":compare["immediate"],
                "condition":compare["condition"],
            })
    return {
        "start_from_parser":hex(start-base),
        "end_from_parser":hex(end-base),
        "bytes":end-start,
        "direct_call_count_capped":len(bl),
        "direct_call_count_total":total_calls,
        "direct_calls_truncated":total_calls>MAX_REPORT_CALLS,
        "compares_truncated":total_compares>MAX_REPORT_COMPARES,
        "branches_truncated":total_branches>MAX_REPORT_BRANCHES,
        "direct_call_targets":[entry["target"] for entry in bl],
        "direct_call_offsets":[entry["offset_from_phase"] for entry in bl],
        "immediate_comparisons":compares,
        "branch_candidates":branches,
        "complete_cfg_verified":False,
        "payload_semantics_verified":False,
    }


def _shared_prefix(a,b):
    matches=[]
    for x,y in zip(a,b):
        if x!=y:
            break
        matches.append(x)
    return matches


def _cross_phase_branches(phases,base):
    """Report only direct, cross-phase B sites, not inferred type semantics.

    A route is only a target inside another *static key-delimited span*.
    The code may be unreachable, a failure exit, or compiler tail code.
    No operand dataflow from the JSON 'type' return value is established.
    """
    ranges={
        name:(base+int(phase["start_from_parser"],16),
              base+int(phase["end_from_parser"],16))
        for name,phase in phases.items()
    }
    routes=[]
    for source_name in ("after_four_scalar_keys","pointArr"):
        start,_=ranges[source_name]
        phase=phases[source_name]
        immediate_comps={
            start+int(c["offset_from_phase"],16):c
            for c in phase["immediate_comparisons"]
            if c["condition"]==14
        }
        for item in phase["branch_candidates"]:
            target=int(item["target"],16)
            destination=next((
                name for name,(lo,hi) in ranges.items()
                if name!=source_name and lo<=target<hi),None)
            if destination is None:
                continue
            origin=start+int(item["offset_from_phase"],16)
            cmp=immediate_comps.get(origin-4)
            routes.append({
                "source_phase":source_name,
                "destination_phase":destination,
                "branch_offset_from_parser":hex(origin-base),
                "target_offset_from_parser":hex(target-base),
                "branch_condition":value.A32_CONDITIONS[item["condition"]],
                "adjacent_unconditional_compare":({
                    "operator":cmp["operation"],
                    "immediate":cmp["constant"],
                } if cmp else None),
                "type_value_proven_as_branch_operand":False,
                "branch_reachability_verified":False,
            })
    complete=not any(
        p["branches_truncated"] or p["compares_truncated"]
        for p in (phases["after_four_scalar_keys"],phases["pointArr"])
    ) and len(routes)<=MAX_CROSS_PHASE_ROUTES
    return routes[:MAX_CROSS_PHASE_ROUTES],complete


def analyze(elf:ELF32ARM):
    need(type(elf) is ELF32ARM,"Expected stock ARM32 ELF image")
    qualified=parser.analyze(elf)
    schema=qualified["arrange_parser_span"]
    need(schema["all_six_key_accessors_share_one_direct_bl_target"] is True,
         "Native stock command JSON field reads have not been qualified")
    base=int(qualified["dispatch_cases"]["arrange_room"]
             ["candidate_parser_entry"],16)
    end=int(qualified["dispatch_cases"]["rename_room"]
            ["candidate_parser_entry"],16)
    keys={}
    for name in FIELDS:
        item=schema["key_accessor_calls"][name]
        site=base+int(item["key_site_offset"],16)
        call=base+int(item["accessor_call_offset"],16)
        need(base<=site<call<end and call%4==0 and site%4==0,
             "Unexpected native stock key/accessor layout")
        keys[name]=(site,call)
    need(all(keys[FIELDS[i]][0]<keys[FIELDS[i+1]][0]
             for i in range(len(FIELDS)-1)),
         "Native stock JSON fields no longer in known order")

    # Shared scalar processing is not incorrectly attributed to lang alone.
    scalar_start=keys["lang"][1]+4
    scalar_end=keys["pointArr"][0]
    points_start=keys["pointArr"][1]+4
    points_end=keys["roomArr"][0]
    rooms_start=keys["roomArr"][1]+4
    rooms_end=end
    phases={
        "after_four_scalar_keys":_phase(elf,scalar_start,scalar_end,base),
        "pointArr":_phase(elf,points_start,points_end,base),
        "roomArr":_phase(elf,rooms_start,rooms_end,base),
    }
    prefix=_shared_prefix(phases["pointArr"]["direct_call_targets"],
                          phases["roomArr"]["direct_call_targets"])
    # A capped trace can falsely appear to have the SAME complete call
    # sequence, while an unseen helper in either array path differs.
    comparison_complete=not any(
        phase["direct_calls_truncated"] for phase in
        (phases["pointArr"],phases["roomArr"]))
    routes,routes_complete=_cross_phase_branches(phases,base)
    # The same sequence of BL targets in both branches indicates
    # shared array-parsing helpers, not identical geometry semantics.
    return {
        "format":"viomi-stock-v8-arrange-parser-phases-v1",
        "source_pattern":"six_native_keys_with_shared_accessor",
        "phases":phases,
        "point_and_room_arrays_common_initial_call_count":len(prefix),
        "point_and_room_arrays_common_initial_call_targets":prefix[:8],
        "shared_array_parsing_helpers_observed":len(prefix)>=2,
        "array_call_trace_comparison_complete":comparison_complete,
        "array_call_trace_prefix_only":not comparison_complete,
        "direct_cross_phase_branch_candidates":routes,
        "cross_phase_branch_candidate_scan_complete":routes_complete,
        "type_value_to_route_dataflow_verified":False,
        "branch_reachability_verified":False,
        "scalar_value_types_verified":False,
        "type_0_or_1_meaning_verified":False,
        "array_member_types_verified":False,
        "json_value_types_verified":False,
        "complete_native_parser_control_flow_verified":False,
        "room_edit_firmware_supported":False,
        "firmware_map_write_authorized":False,
        "files_modified":False,
        "robot_commands":0,
    }

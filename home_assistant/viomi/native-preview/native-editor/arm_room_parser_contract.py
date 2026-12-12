#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline V8 room-RPC dispatcher control and native JSON-key evidence.

On real stock 3.5.3_0017 RobotApp, the read-only xref analyses found:
  map_plan     at 0x3852b0: strcmp BL +3 words, parser BL +12 words
  arrange_room at 0x3853b0: same comparator and BL +12 -> 0x38a8e0
  rename_room  at 0x3853f0: same comparator and BL +12 -> 0x38b810

This module independently REQUIRES all three native method sites to share
that pattern before treating these addresses as candidate parser entries.
It then correlates only WHITELISTED JSON key strings referenced inside
the arrange-room parser span; unknown ASCII text is NEVER logged.

The result is static vendor-code evidence, not proof that the handler
accepts a request, persists a split, allocates a correct new room ID,
or works on a given active map. No filesystem/network/robot writes.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
from trace_stock_room_dispatch import ELF32ARM

COMMANDS=("map_plan","arrange_room","rename_room")
KEYS=("mapID","roomID","pointArr","roomArr","lang","type",
      "mapId","roomId","roomName","name")
MAX_PARSER_REGION=0x4000
MAX_KEYS_PER_KIND=24


class UnqualifiedVendorRPC(ValueError):
    pass


def need(ok,msg):
    if not ok:
        raise UnqualifiedVendorRPC(msg)


def _branch_at(elf,pc):
    word=relative.u32(elf,pc)
    return calls.decode_a32_branch(word,pc) if word is not None else None


def _mov_str_xrefs(elf,token_names):
    strings={name:set(elf.exact_literals(name)) for name in token_names}
    all_targets=set().union(*strings.values())
    xrefs=relative.matching_sites(elf,all_targets)["a32_movw_movt"]
    bytoken={}
    for name,literals in strings.items():
        bytoken[name]=sorted((pc,target) for pc,target in xrefs
                             if target in literals)
    return bytoken


def _dispatch_case(elf,site,target):
    """Known 0017 compiler pattern, calibrated against map_plan control."""
    need(calls._mov_pair_start(elf,site,target),
         "Native method string is not constructed by a valid MOVW/MOVT pair")
    comparator=_branch_at(elf,site+3*4)
    handler=_branch_at(elf,site+12*4)
    need(comparator is not None and handler is not None and
         comparator["kind"]=="BL" and handler["kind"]=="BL" and
         comparator["condition"]==handler["condition"]==14 and
         elf.is_executable_va(comparator["destination"]) and
         elf.is_executable_va(handler["destination"]),
         "Unrecognized native MiIO dispatcher comparator and parser pattern")
    return {"method_xref_site":site,
            "comparison_call_site":site+12,
            "common_comparator_target":comparator["destination"],
            "parser_call_site":site+48,
            "candidate_parser_target":handler["destination"]}


def dispatch_cases(elf):
    need(type(elf) is ELF32ARM,"Expected parsed stock ELF32 ARM")
    xrefs=_mov_str_xrefs(elf,COMMANDS)
    cases={}
    for name in COMMANDS:
        # Fail closed on ambiguous duplicates. A shared parser/library would
        # require a separate profile with its own independently tested code.
        need(len(xrefs[name])==1,"Missing or ambiguous native MiIO command case")
        site,target=xrefs[name][0]
        cases[name]=_dispatch_case(elf,site,target)
    compare_targets={case["common_comparator_target"] for case in cases.values()}
    need(len(compare_targets)==1,
         "Map-plan control and room RPC methods do not share comparison target")
    need(len({c["candidate_parser_target"] for c in cases.values()})==3,
         "Native room command cases have ambiguous parser entrypoints")
    return cases


def _range_keys(elf,lo,hi,keys):
    need(type(lo) is int and type(hi) is int and
         lo<hi<=lo+MAX_PARSER_REGION and elf.is_executable_va(lo)
         and elf.is_executable_va(hi-4),
         "Unsupported native parser code interval")
    target_names=defaultdict(set)
    for name in keys:
        for target in elf.exact_literals(name):
            target_names[target].add(name)
    found=defaultdict(list)
    for site in range((lo+3)&~3,hi-4,4):
        word=relative.u32(elf,site)
        low=relative.a32_mov_half(word) if word is not None else None
        if not low or low[0] is True:
            continue
        _,rd,low16=low
        for step in range(1,relative.WINDOW_A32+1):
            pos=site+step*4
            if pos>=hi:
                break
            follow=relative.u32(elf,pos)
            top=relative.a32_mov_half(follow) if follow is not None else None
            if top and top[0] and top[1]==rd:
                ptr=top[2]<<16|low16
                for name in target_names.get(ptr,()):
                    if len(found[name])<MAX_KEYS_PER_KIND:
                        found[name].append(site)
                # The FIRST MOVT for this register consumes this MOVW.
                # A later MOVT belongs to another instruction pair and
                # cannot be counted again as a reference by this site.
                break
    return dict(found)


def analyze(elf:ELF32ARM):
    cases=dispatch_cases(elf)
    arrange=cases["arrange_room"]["candidate_parser_target"]
    rename=cases["rename_room"]["candidate_parser_target"]
    # We only know one potential upper bound: the next function's entry.
    # No claim that either interval is an exact compiler function extent.
    need(arrange<rename and 0<rename-arrange<=MAX_PARSER_REGION,
         "Unexpected stock room parser layout")
    key_xrefs=_range_keys(elf,arrange,rename,KEYS)
    # A pointer to a JSON key string is not yet a key read. Look for an
    # actual A32 BL immediately after the MOVW/MOVT key construction;
    # if all six expected fields call the SAME resolved routine, that is
    # stronger static evidence of shared JSON field-access machinery.
    required=("mapID","type","roomID","lang","pointArr","roomArr")
    key_access={}
    for name in required:
        refs=key_xrefs.get(name,[])
        if len(refs)!=1:
            continue
        site=refs[0]
        branch=_branch_at(elf,site+12)
        if branch and branch["kind"]=="BL" and branch["condition"]==14 and \
                elf.is_executable_va(branch["destination"]):
            key_access[name]={
                "code_offset":hex(site-arrange),
                "accessor_bl_offset":hex(site+12-arrange),
                "target":branch["destination"],
            }
    common={v["target"] for v in key_access.values()}
    full_access=(len(key_access)==len(required) and len(common)==1)

    def desc(value):
        return {
            "method_xref_site":hex(value["method_xref_site"]),
            "strcmp_like_call":hex(value["comparison_call_site"]),
            "parser_bl_call":hex(value["parser_call_site"]),
            "candidate_parser_entry":hex(value["candidate_parser_target"]),
        }
    return {
        "format":"viomi-v8-static-room-parser-key-correlation-v1",
        "validated_control_case":"map_plan",
        "same_comparator_in_three_command_cases":True,
        "same_dispatch_block_shape":True,
        "dispatch_cases":{key:desc(value) for key,value in cases.items()},
        "arrange_parser_span":{
            "start":hex(arrange),
            "end_upper_bound":hex(rename),
            "bytes":rename-arrange,
            "known_key_references":{
                name:{"count":len(sites),
                      "site_offsets":[hex(site-arrange) for site in sites[:8]]}
                for name,sites in key_xrefs.items()
            },
            "unknown_vendor_keys_suppressed":True,
            "all_six_key_accessors_share_one_direct_bl_target":full_access,
            "shared_key_accessor_target":(hex(next(iter(common)))
                                          if full_access else None),
            "key_accessor_calls":{
                name:{
                    "key_site_offset":record["code_offset"],
                    "accessor_call_offset":record["accessor_bl_offset"],
                } for name,record in key_access.items()
            },
            "json_field_value_types_verified":False,
        },
        "parser_function_exact_bounds_confirmed":False,
        "native_rpc_runtime_dispatch_confirmed":False,
        "new_native_room_semantics_confirmed":False,
        "vendor_coordinate_transform_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded OFFLINE stock V8 arrange_room JSON value/control-flow evidence.

After static matching of the map_plan (control), arrange_room and rename_room
dispatch cases to the same strcmp-like BL, the stock V8 parser is known to
load six native field-name strings and to call one common JSON key accessor.

This module looks ONLY between each confirmed field access and the next
confirmed key (or a small fixed bound), and records:
* direct A32 BL targets (possible value conversion and array handlers);
* A32 CMP/TST/CMN/TEQ immediate values;
* A32 conditional/unconditional B target code addresses;
* whether an immediate comparison is DIRECTLY followed by a conditional
  branch. Nonadjacent pairs can be invalidated by intervening flag writes.

It explicitly does NOT infer JSON value TYPES from a BL address, or split
semantics from type==0/1 without tracing the state machine and persistence.
It never prints vendor strings beyond six previously whitelisted JSON keys,
never includes private map IDs, household names/geometry or credentials,
and cannot send robot commands, write files or execute stock firmware.
"""
from __future__ import annotations

import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import arm_room_parser_contract as parser
from trace_stock_room_dispatch import ELF32ARM

FIELDS=("mapID","type","roomID","lang","pointArr","roomArr")
MAX_INSTRUCTIONS=96
MAX_CALLS=24
MAX_COMPARES=24
MAX_BRANCHES=24
KNOWN_OPERATORS={8:"TST",9:"TEQ",10:"CMP",11:"CMN"}
A32_CONDITIONS={
    0:"EQ",1:"NE",2:"CS",3:"CC",4:"MI",5:"PL",6:"VS",7:"VC",
    8:"HI",9:"LS",10:"GE",11:"LT",12:"GT",13:"LE",14:"AL",
}


def need(ok,why):
    if not ok:
        raise ValueError(why)


def immediate_compare(word):
    """Recognize only A32 immediate TST/TEQ/CMP/CMN; reject non-immediate."""
    if type(word) is not int or (word>>28)==15 or (
            (word&0x0e000000)!=0x02000000):
        return None
    operator=(word>>21)&15
    s=(word>>20)&1
    if operator not in KNOWN_OPERATORS or s!=1:
        return None
    # In a compare/test instruction Rd bits are architecturally unused.
    if ((word>>12)&15)!=0:
        return None
    rotation=2*((word>>8)&15)
    imm=relative._ror(word&255,rotation)
    return {
        "operator":KNOWN_OPERATORS[operator],
        "register":(word>>16)&15,
        "immediate":imm,
        "condition":(word>>28)&15,
    }


def immediate_move(word):
    """A32 MOV/MVN immediate, used to identify possible enum constants."""
    if type(word) is not int or (word>>28)==15 or (
            (word&0x0e000000)!=0x02000000):
        return None
    operator=(word>>21)&15
    if operator not in (13,15):
        return None
    rotation=2*((word>>8)&15)
    imm=relative._ror(word&255,rotation)
    return {
        "operator":"MOV" if operator==13 else "MVN",
        "register":(word>>12)&15,
        "immediate":imm,
        "condition":(word>>28)&15,
    }


def window(elf:ELF32ARM,start:int,end:int,accessor_target:int):
    need(type(elf) is ELF32ARM and
         type(start) is int and type(end) is int and
         type(accessor_target) is int and
         start<end<=start+MAX_INSTRUCTIONS*4 and
         start%4==end%4==0 and
         elf.is_executable_va(start) and
         elf.is_executable_va(end-4),
         "Unknown bounded native JSON field window")
    calls_seen=[]
    comparisons=[]
    branches=[]
    moves=[]
    for site in range(start,end,4):
        word=relative.u32(elf,site)
        if word is None:
            continue
        a32branch=calls.decode_a32_branch(word,site)
        if a32branch:
            if a32branch["kind"] in ("BL","BLX_IMM","BLX_REGISTER"):
                if len(calls_seen)<MAX_CALLS:
                    dest=a32branch["destination"]
                    calls_seen.append({
                        "relative_instruction":(site-start)//4,
                        "kind":a32branch["kind"],
                        "target":hex(dest) if dest is not None else None,
                        "is_common_key_accessor":dest==accessor_target,
                    })
            elif a32branch["kind"]=="B" and len(branches)<MAX_BRANCHES:
                branches.append({
                    "relative_instruction":(site-start)//4,
                    "kind":a32branch["kind"],
                    "condition":A32_CONDITIONS[a32branch["condition"]],
                    "target":hex(a32branch["destination"]),
                    "target_inside_same_elf":
                        elf.is_executable_va(a32branch["destination"]),
                })
            continue
        compare=immediate_compare(word)
        if compare and len(comparisons)<MAX_COMPARES:
            comparisons.append({
                "relative_instruction":(site-start)//4,
                "operator":compare["operator"],
                "register":compare["register"],
                "immediate":compare["immediate"],
                "condition":A32_CONDITIONS[compare["condition"]],
            })
            continue
        move=immediate_move(word)
        if move and len(moves)<MAX_COMPARES and move["immediate"] in range(0,8):
            moves.append({
                "relative_instruction":(site-start)//4,
                "operator":move["operator"],
                "register":move["register"],
                "immediate":move["immediate"],
            })
    # Only an immediately adjacent B<cond> can be tied to the flags of
    # the recognized compare without decoding intervening instructions.
    # Restrict to unconditional comparisons; IT/predicated sequences require
    # full instruction and CFG analysis. This remains a *candidate* only.
    by_branch={b["relative_instruction"]:b for b in branches}
    compare_pairs=[]
    for comp in comparisons:
        branch=by_branch.get(comp["relative_instruction"]+1)
        if branch and comp["condition"]=="AL" and branch["condition"]!="AL":
            compare_pairs.append({
                "comparator":comp["operator"],
                "constant":comp["immediate"],
                "branch_condition":branch["condition"],
                "branch_offset_from_compare_words":1,
            })
    return {
        "window_instructions":(end-start)//4,
        "calls":calls_seen,
        "immediate_compares":comparisons,
        "immediate_enum_moves":moves,
        "branches":branches,
        "nearby_compare_branch_candidates":compare_pairs[:MAX_COMPARES],
        "candidate_rule":"unconditional_compare_immediately_followed_by_conditional_B",
        "full_register_dataflow_verified":False,
        "runtime_value_types_verified":False,
        "split_vs_merge_enum_confirmed":False,
    }


def analyze(elf:ELF32ARM):
    """Require the independently verified stock dispatch/key structure."""
    need(type(elf) is ELF32ARM,"Expected stock ARM32 ELF")
    base=parser.analyze(elf)
    schema=base["arrange_parser_span"]
    need(schema["all_six_key_accessors_share_one_direct_bl_target"] is True,
         "Native stock JSON accessor contract not corroborated")
    cases=base["dispatch_cases"]
    start=int(cases["arrange_room"]["candidate_parser_entry"],16)
    limit=int(cases["rename_room"]["candidate_parser_entry"],16)
    accessor=int(schema["shared_key_accessor_target"],16)
    fields=[]
    for name in FIELDS:
        obj=schema["key_accessor_calls"].get(name)
        need(type(obj) is dict,"Missing verified native JSON key")
        field=int(obj["key_site_offset"],16)+start
        call=int(obj["accessor_call_offset"],16)+start
        need(field<call<limit,"Unexpected native JSON key location")
        word=relative.u32(elf,call)
        decoded=calls.decode_a32_branch(word,call) if word is not None else None
        need(decoded is not None and decoded["kind"]=="BL"
             and decoded["destination"]==accessor,
             "Shared stock native field accessor changed")
        fields.append((field,call,name))
    fields.sort()
    result={}
    for i,(field,call,name) in enumerate(fields):
        next_field=fields[i+1][0] if i+1<len(fields) else limit
        # Bound after-field inspection to the nearest NEXT key, so calls
        # attributed to one field cannot belong to another key's parser.
        finish=min(next_field,call+4+MAX_INSTRUCTIONS*4)
        after=call+4
        if after>=finish:
            info={
                "window_instructions":0,"calls":[],"immediate_compares":[],
                "immediate_enum_moves":[],"branches":[],
                "nearby_compare_branch_candidates":[],
                "runtime_value_types_verified":False,
                "split_vs_merge_enum_confirmed":False,
            }
        else:
            info=window(elf,after,finish,accessor)
        result[name]={
            "key_offset_from_parser":hex(field-start),
            "field_accessor_call_offset":hex(call-start),
            "next_field_offset_upper_bound":hex(next_field-start),
            **info,
        }
    return {
        "format":"viomi-stock-v8-arrange-value-flow-v1",
        "known_field_count":len(result),
        "native_parser_key_access_verified":True,
        "json_field_evidence":result,
        "a32_code_windows_only_not_full_control_flow":True,
        "json_value_types_verified":False,
        "type_0_or_1_meaning_verified":False,
        "vendor_map_identity_verified":False,
        "robot_native_room_split_supported":False,
        "firmware_map_write_authorized":False,
        "firmware_executed":False,
        "robot_commands":0,
        "files_modified":False,
    }

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded read-only ARM direct-branch context around exact Viomi room RPC xrefs.

Takes an ELF32 ARM parsed from stock firmware and a PIC-relative xref site.
Locates A32 direct BL/BLX/B targets and conditional branch separators in a
small window after the MOVW/MOVT string-load pair, returning only public ELF
virtual addresses. Never executes code, calls robot APIs or writes files.

Candidates are NOT proof of reached calls. ARM branching, switch dispatch,
exception paths, compiler-optimized tail calls, thunking and indirect BLX
cannot be fully reconstructed by local static decoding alone.

Known stock V8 3.5.3_0017 research reference:
CMiioParseBuf::parseData at 0x384878; e.g., map_plan parser callsite
0x3852e0 -> 0x389cf4, set_newmap 0x3854a0 -> 0x38bc94. This module
does not trust that unverified associations apply to every firmware.
"""
from __future__ import annotations

from dataclasses import dataclass
import struct

from trace_stock_room_dispatch import ELF32ARM
import arm_relative_room_xrefs as relative

MAX_WORDS_AFTER=48
MAX_WORDS_BEFORE=4
MAX_BRANCHES=20
MASK32=0xffffffff


def signext(value,bits):
    return value-(1<<bits) if value&(1<<(bits-1)) else value


def decode_a32_branch(word,pc):
    """Report only A32 B/BL and BLX-immediate, never arbitrary PC changes."""
    if type(word) is not int or type(pc) is not int:
        return None
    cond=(word>>28)&0xf
    top=word&0x0f000000
    if cond!=15 and top in (0x0a000000,0x0b000000):
        relative_words=signext(word&0xffffff,24)
        dest=(pc+8+(relative_words<<2))&MASK32
        return {"kind":"BL" if top==0x0b000000 else "B",
                "condition":cond,
                "destination":dest,
                "direct":True}
    # ARM BLX immediate (H bit in bit 24): switches ARM to Thumb.
    if (word&0xfe000000)==0xfa000000:
        h=(word>>24)&1
        relative_halfwords=signext((word&0xffffff)<<1|h,25)
        dest=(pc+8+(relative_halfwords<<1))&MASK32
        return {"kind":"BLX_IMM","condition":15,
                "destination":dest,
                "direct":True}
    if (word&0x0ffffff0)==0x012fff30 and cond!=15:
        return {"kind":"BLX_REGISTER","condition":cond,
                "destination":None,"direct":False}
    return None


def _mov_pair_start(elf,site,token_address):
    """Require a genuine matched MOVW/MOVT pair, not a random code address."""
    word=relative.u32(elf,site)
    low=relative.a32_mov_half(word) if word is not None else None
    if low is None or low[0] is True:
        return False
    for step in range(1,relative.WINDOW_A32+1):
        next_word=relative.u32(elf,site+step*4)
        top=relative.a32_mov_half(next_word) if next_word is not None else None
        if top and top[0] is True and top[1]==low[1] and \
                ((top[2]<<16)|low[2])==token_address:
            return True
    return False


def branch_window(elf:ELF32ARM,site:int,token_address:int,
                  *,before=MAX_WORDS_BEFORE,after=MAX_WORDS_AFTER):
    if not (type(elf) is ELF32ARM and type(site) is int and
            type(token_address) is int and
            0<=before<=MAX_WORDS_BEFORE and 1<=after<=MAX_WORDS_AFTER and
            elf.is_executable_va(site) and
            _mov_pair_start(elf,site,token_address)):
        raise ValueError("Unqualified stock PIC room-command reference")
    seen=[]
    start=site-before*4
    for idx in range(before+after+1):
        pc=start+4*idx
        word=relative.u32(elf,pc)
        if word is None or not elf.is_executable_va(pc):
            continue
        found=decode_a32_branch(word,pc)
        if found is not None:
            seen.append({"site":pc,
                         "distance_words":(pc-site)//4,
                         **found})
        if len(seen)>=MAX_BRANCHES:
            break
    return {
        "string_xref_site":site,
        "branches":seen,
        "direct_bl_targets_after_xref":sorted(set(
            b["destination"] for b in seen if b["distance_words"]>=0 and
            b["kind"] in ("BL","BLX_IMM") and b["direct"]
            and elf.is_executable_va(b["destination"])
        )),
        "possible_branch_flow_confirmed":False,
    }


def analyze(elf:ELF32ARM):
    targets={name:set(elf.exact_literals(name)) for name in
             ("arrange_room","rename_room","mapID","roomID","pointArr","roomArr",
              "map_plan","set_newmap","set_cardoper")}
    hits=relative.matching_sites(elf,set().union(*targets.values()))
    bykind=hits.get("a32_movw_movt",set())
    report={}
    for token,strings in targets.items():
        matched=sorted((site,target) for site,target in bykind
                       if target in strings)
        records=[]
        for site,target in matched[:4]:
            window=branch_window(elf,site,target)
            records.append({
                "method_string_xref_site":hex(site),
                "a32_branch_context":[{
                    "branch_site":hex(r["site"]),
                    "distance_from_string_words":r["distance_words"],
                    "type":r["kind"],
                    "conditional":r["condition"]!=14,
                    "destination":(hex(r["destination"])
                                   if r["destination"] is not None else None),
                    "target_inside_same_elf":(
                        elf.is_executable_va(r["destination"])
                        if r["destination"] is not None else False),
                } for r in window["branches"]],
                "direct_call_targets_after_string":[hex(x) for x in
                     window["direct_bl_targets_after_xref"][:12]],
            })
        report[token]={
            "exact_string_literals":len(strings),
            "a32_movw_movt_xref_sites":len(matched),
            "nearby_branch_candidates":records,
            "handler_or_request_schema_verified":False,
        }
    return {
        "format":"viomi-v8-static-arm-room-rpc-call-context-v1",
        "role":"RobotApp",
        "method_context":report,
        "native_rpc_dispatch_verified":False,
        "room_edit_handler_verified":False,
        "firmware_native_room_write_authorized":False,
        "firmware_executed":False,
        "robot_commands":0,
    }

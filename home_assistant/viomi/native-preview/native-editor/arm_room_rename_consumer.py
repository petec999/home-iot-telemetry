#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded offline stock V8 rename handler and native storage evidence.

Scan all file-backed PT_LOAD segments, INCLUDING executable segments:
old ARM linkers often put rodata in RX. Report only fixed search terms,
aggregate counts and candidate factory code addresses, not arbitrary
strings. A MOVW/MOVT candidate is not proof of a reachable reference.

The branch-A span ends at the independently observed next entry;
branch B and helper spans are deliberately bounded, not full CFGs.
No firmware execution, filesystem access, network or robot actions.
"""
from __future__ import annotations

import struct
from collections import defaultdict
import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import arm_room_rename_contract as rename
from trace_stock_room_dispatch import ELF32ARM

TERMS=("customer_map_list_path","scheme_data.info","carto_slam.data",
       "resume_data.info","CCustomerMapList","CCustomerPlan","CCleanRoom",
       "CRoomCleanPlan","CSchemeData","CAreaGeneration")
MAX_HITS=64
MAX_SITES=12
MAX_SPAN=1024


def need(ok):
    if not ok:
        raise ValueError("Unqualified stock rename handler evidence")


def _literal_candidates(elf,term,*,cap=MAX_HITS):
    needle=term.encode("ascii")
    hits=set()
    rx=set()
    candidates=set()
    truncated=False
    for seg in elf.segments:
        lo,hi=seg.offset,seg.offset+seg.length
        pos=lo
        while True:
            at=elf.raw.find(needle,pos,hi)
            if at<0:
                break
            pos=at+len(needle)
            va=seg.address+at-lo
            if va in hits:
                if seg.flags&1:
                    rx.add(va)
                continue
            if len(hits)>=cap:
                truncated=True
                break
            hits.add(va)
            if seg.flags&1:
                rx.add(va)
            # Locate the complete enclosing bounded printable string.
            # A segment start is allowed as a left boundary; arbitrary
            # binary prefixes and unterminated strings are refused.
            lower=max(lo,at-192)
            left=elf.raw.rfind(b"\0",lower,at)
            if left<0 and lower!=lo:
                continue
            start=left+1 if left>=0 else lo
            right=elf.raw.find(b"\0",at+len(needle),min(hi,at+len(needle)+192))
            if right<0:
                continue
            raw=elf.raw[start:right]
            if 0<len(raw)<=256 and all(32<=v<127 for v in raw):
                candidates.add(seg.address+start-lo)
    return {"fragment_hits":len(hits),"hits_in_rx":len(rx),
            "bounded_ascii_cstring_candidates":len(candidates),
            "fragment_count_truncated":truncated},candidates


def storage_evidence(elf):
    need(type(elf) is ELF32ARM)
    summary={}
    targets=defaultdict(set)
    sites=defaultdict(set)
    overflow=set()
    for term in TERMS:
        summary[term],addresses=_literal_candidates(elf,term)
        for va in addresses:
            targets[va].add(term)
    lows={a&65535 for a in targets}
    if lows:
        for seg in elf.segments:
            if not seg.flags&1:
                continue
            lo=seg.offset+((-seg.address)%4)
            hi=seg.offset+seg.length
            hi=lo+max(0,(hi-lo)//4)*4
            for i,(word,) in enumerate(struct.iter_unpack("<I",memoryview(elf.raw)[lo:hi])):
                if word>>28!=14 or word&0x0ff00000!=0x03000000:
                    continue
                low=((word>>4)&0xf000)|(word&0xfff)
                reg=(word>>12)&15
                if low not in lows or reg==15:
                    continue
                pc=seg.address+lo-seg.offset+4*i
                for step in (1,2,3,4,5):
                    q=pc+4*step
                    if q+4>seg.address+seg.length:
                        break
                    v=relative.u32(elf,q)
                    if v is None:
                        break
                    half=relative.a32_mov_half(v)
                    if half and half[0] and half[1]==reg:
                        if v>>28==14:
                            for term in targets.get((half[2]<<16)|low,()):
                                if pc not in sites[term] and len(sites[term])>=MAX_SITES:
                                    overflow.add(term)
                                else:
                                    sites[term].add(pc)
                        break
    for term,row in summary.items():
        row["a32_mov_pair_candidates"]=[hex(pc) for pc in sorted(sites[term])]
        row["reference_list_truncated"]=term in overflow
    return {"all_file_backed_load_segments_searched":True,
            "rx_segments_included":True,"known_fragments":summary,
            "full_storage_call_flow_verified":False}


def span(elf,start,end):
    need(type(elf) is ELF32ARM and start%4==end%4==0 and
         0<end-start<=MAX_SPAN)
    owners=[s for s in elf.segments if s.flags&1 and
            s.address<=start and end<=s.address+s.length]
    need(len(owners)==1)
    raw=[]
    direct=[]
    returns=[]
    for pc in range(start,end,4):
        word=relative.u32(elf,pc)
        need(word is not None)
        raw.append(struct.pack("<I",word))
        b=calls.decode_a32_branch(word,pc)
        if b and b["direct"]:
            direct.append({"site":hex(pc),"kind":b["kind"],
                           "condition":b["condition"],"target":hex(b["destination"]),
                           "target_in_span":start<=b["destination"]<end})
        if word in (0xe12fff1e,0xe49df004) or word&0xffff8000==0xe8bd8000:
            returns.append(hex(pc))
    return {"start":hex(start),"end_exclusive":hex(end),"bytes":end-start,
            "words_le_hex":b"".join(raw).hex(),"direct_branches":direct,
            "return_candidates":returns,"exact_function_extent_verified":False,
            "runtime_reachability_verified":False}


def handler_evidence(elf):
    ev=rename.analyze(elf)
    need(ev["rename_entry"]=="0x38b810" and ev["next_parser_upper_bound"]=="0x38bc94")
    need(relative.a32_mov_half(relative.u32(elf,0x38ba1c))==(False,3,0x1107))
    for pc,dest in ((0x21b820,0x21b90c),(0x225984,0x225e58)):
        need(relative.a32_mov_half(relative.u32(elf,pc))==(False,2,0x1107)
             and relative.u32(elf,pc+4)==0xe1530002)
        b=calls.decode_a32_branch(relative.u32(elf,pc+8),pc+8)
        need(b and b["kind"]=="B" and b["condition"]==0 and b["destination"]==dest)
    a=calls.decode_a32_branch(relative.u32(elf,0x21b914),0x21b914)
    b=calls.decode_a32_branch(relative.u32(elf,0x225e5c),0x225e5c)
    need(a and a["kind"]=="BL" and a["condition"]==14 and a["destination"]==0x21d780)
    need(b and b["kind"]=="B" and b["condition"]==14 and b["destination"]==0x225f78)
    # First function bounded by the independently found adjacent entry.
    # Other windows deliberately do not assume function entry or extent.
    ranges={"branch_a_handler":(0x21d780,0x21d9e8),
            "branch_b_shared":(0x225f78,0x226040),
            "branch_a_helper":(0x21eba8,0x21ec40),
            "envelope_fallback":(0x1f9314,0x1f9364),
            "envelope_dispatch":(0x1f9804,0x1f98c4)}
    return {"windows":{name:span(elf,*bounds) for name,bounds in ranges.items()},
            "known_branch_targets_reverified":True,
            "end_to_end_consumer_verified":False,
            "persistence_verified":False}

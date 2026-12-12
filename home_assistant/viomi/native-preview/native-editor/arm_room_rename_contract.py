#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded stock V8 rename_room static call/argument evidence, not execution.

Use independently matched dispatcher cases to bound the rename parser by
the next set_newmap parser candidate. Inspect direct A32 calls, adjacent
argument setup instructions, and exact ELF dynamic import relocations.
A code interval and a nearby register constant do not prove reachability,
JSON array indices, the meaning of the second argument, or persistence.
"""
from __future__ import annotations

from collections import Counter
import struct
import re
import arm_room_parser_contract as parser
import arm_room_call_windows as calls
import arm_relative_room_xrefs as relative
from trace_stock_room_dispatch import ELF32ARM, SAFE_NAME

COMMANDS=("map_plan","arrange_room","rename_room","set_newmap")
MAX_SPAN=0x2000
MAX_CALLS=96
MAX_RELOCATIONS=100000
KEYS=("mapID","mapId","roomID","roomId","name","roomName","lang","type",
      "roomArr","pointArr")


def need(ok):
    if not ok:
        raise ValueError("Unqualified stock rename parser evidence")


def _imports(elf):
    """Only R_ARM_JUMP_SLOT entries with a defined GOT slot and safe name."""
    result={}
    ambiguous=set()
    for sec in elf.sections:
        _,kind,_,_,off,size,link,_,_,entsize=sec
        if kind!=9 or not size:
            continue
        need(entsize>=8 and size%entsize==0 and size//entsize<=MAX_RELOCATIONS and
             off+size<=len(elf.raw) and link<len(elf.sections))
        _,symtype,_,_,so,ss,sl,_,_,se=elf.sections[link]
        if symtype!=11:
            continue
        need(se>=16 and ss%se==0 and so+ss<=len(elf.raw) and sl<len(elf.sections))
        _,st,_,_,to,ts,_,_,_,_=elf.sections[sl]
        need(st==3 and to+ts<=len(elf.raw))
        for pos in range(off,off+size,entsize):
            slot,info=struct.unpack_from("<II",elf.raw,pos)
            if info&255!=22:
                continue
            index=info>>8
            need(index<ss//se)
            no,_,_,_,_,defined=struct.unpack_from("<IIIBBH",elf.raw,so+index*se)
            if defined or no>=ts or slot%4:
                continue
            end=elf.raw.find(b"\0",to+no,min(to+ts,to+no+197))
            if end<0:
                continue
            try:
                name=elf.raw[to+no:end].decode("ascii")
            except UnicodeDecodeError:
                continue
            if not SAFE_NAME.fullmatch(name):
                continue
            if slot in result and result[slot]!=name:
                ambiguous.add(slot)
            result[slot]=name
    return {slot:name for slot,name in result.items() if slot not in ambiguous}


def _immediate(word):
    return relative._ror(word&255,2*((word>>8)&15))


def _plt_slot(elf,target):
    # Recognize the classic three-instruction ARM PLT entry:
    # add ip,pc,#imm ; add ip,ip,#imm ; ldr pc,[ip,+/-imm]{!}.
    if not elf.is_executable_va(target) or not elf.is_executable_va(target+8):
        return None
    a,b,c=(relative.u32(elf,target+i) for i in (0,4,8))
    if None in (a,b,c):
        return None
    if a&0xfffff000!=0xe28fc000 or b&0xfffff000!=0xe28cc000:
        return None
    if c&0xff5ff000!=0xe51cf000:
        return None
    offset=(c&0xfff)*(1 if c&(1<<23) else -1)
    return (target+8+_immediate(a)+_immediate(b)+offset)&0xffffffff


def _setup(word):
    """Small explicit subset of register setup, never a full disassembly."""
    if word is None or word>>28!=14:
        return None
    if word&0x0ff00000==0x03a00000:
        rd=(word>>12)&15
        return ("MOV_IMM",rd,_immediate(word)) if rd!=15 else None
    if word&0x0fe00ff0==0x01a00000:
        rd=(word>>12)&15
        rm=word&15
        return ("MOV_REG",rd,rm) if rd!=15 and rm!=15 else None
    wide=relative.a32_mov_half(word)
    if wide:
        return ("MOVT" if wide[0] else "MOVW",wide[1],wide[2])
    if word&0x0e500000==0x04100000 and not word&(1<<21) and word&(1<<24):
        rd=(word>>12)&15
        rn=(word>>16)&15
        offset=(word&0xfff)*(1 if word&(1<<23) else -1)
        if rd!=15 and rn!=15:
            return ("LDR_IMM",rd,rn,offset)
    return None


def _arg_candidates(elf,pc,base):
    # Stop on anything outside our tiny known subset. A directly preceding
    # MOV immediate can be reported; no interprocedural value inference.
    result={}
    seen=set()
    for site in range(pc-4,max(base-4,pc-28),-4):
        item=_setup(relative.u32(elf,site))
        if item is None:
            break
        op,reg,*args=item
        if reg in seen:
            continue
        seen.add(reg)
        if op=="MOV_IMM" and reg in (0,1,2,3) and args[0]<=32:
            result["r"+str(reg)]=args[0]
    return result


def analyze(elf):
    need(type(elf) is ELF32ARM)
    refs=parser._mov_str_xrefs(elf,COMMANDS)
    cases={}
    for name in COMMANDS:
        need(len(refs[name])==1)
        cases[name]=parser._dispatch_case(elf,*refs[name][0])
    need(len({c["common_comparator_target"] for c in cases.values()})==1 and
         len({c["candidate_parser_target"] for c in cases.values()})==4)
    start=cases["rename_room"]["candidate_parser_target"]
    end=cases["set_newmap"]["candidate_parser_target"]
    arrange=cases["arrange_room"]["candidate_parser_target"]
    need(arrange<start<end<=start+MAX_SPAN and end%4==start%4==0 and
         elf.is_executable_va(start) and elf.is_executable_va(end-4))
    imports=_imports(elf)
    prior=set()
    for pc in range(arrange,start,4):
        word=relative.u32(elf,pc)
        branch=calls.decode_a32_branch(word,pc) if word is not None else None
        if branch and branch["kind"]=="BL":
            prior.add(branch["destination"])
    known=parser._range_keys(elf,start,end,KEYS)
    seen=Counter()
    records=[]
    total=0
    for pc in range(start,end,4):
        word=relative.u32(elf,pc)
        branch=calls.decode_a32_branch(word,pc) if word is not None else None
        if not branch or branch["kind"] not in ("BL","BLX_IMM","BLX_REGISTER"):
            continue
        total+=1
        target=branch["destination"]
        if target is not None:
            seen[target]+=1
        if len(records)>=MAX_CALLS:
            continue
        item={"offset":hex(pc-start),"kind":branch["kind"],
              "condition":branch["condition"],
              "target":hex(target) if target is not None else None,
              "also_called_in_arrange_span":target in prior,
              "nearby_small_immediate_register_assignments":_arg_candidates(elf,pc,start)}
        if target is not None:
            slot=_plt_slot(elf,target)
            if slot in imports:
                item["relocation_bound_import"]=imports[slot]
            sym=elf.function_at(target)
            if sym is not None and sym.address==target:
                item["defined_symbol"]=sym.name
        records.append(item)
    return {"format":"viomi-stock-v8-rename-parser-evidence-v1",
            "rename_entry":hex(start),"next_parser_upper_bound":hex(end),
            "candidate_span_bytes":end-start,
            "known_key_reference_counts":{k:len(v) for k,v in known.items()},
            "direct_calls_total":total,"call_list_truncated":total>MAX_CALLS,
            "call_sites":records,
            "repeated_call_targets":[{"target":hex(k),"count":v}
                   for k,v in seen.most_common(12) if v>1],
            "import_relocations_available":bool(imports),
            "exact_function_bounds_verified":False,
            "argument_register_semantics_verified":False,
            "rename_array_shape_verified":False,
            "native_map_id_equivalence_verified":False,
            "persistence_verified":False,"firmware_map_write_authorized":False,
            "firmware_executed":False,"robot_commands":0,"files_modified":False}

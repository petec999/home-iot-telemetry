#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded OFFLINE ARM/Thumb PC-relative references to V8 stock RPC strings.

Previous stock RobotApp pass found exact NUL-terminated arrange_room,
rename_room, pointArr, roomArr, mapID, roomID literals but zero *absolute*
32-bit pointers, so absolute-pointer xrefs cannot establish dispatch.

This module adds independently verified candidate forms:
* ARM A32 ADR (ADD/SUB Rd, PC, rotated immediate);
* ARM A32 LDR literal offset followed by ADD/SUB using PC;
* ARM A32 MOVW/MOVT 16+16 absolute immediate;
* Thumb16 ADR (T1), LDR literal and high-register ADD PC;
* Thumb32 LDR.W literal and high-register ADD PC.

Only genuine literal pool words in ELF PT_LOAD are read, and a candidate is
reported only if its calculated address equals the start of an exact known
NUL-terminated target string in an ELF PT_LOAD. A matching candidate proves
an address calculation, NOT control-flow reachability, accepted RPC grammar,
room editing or persistence. Thumb-mode classification is heuristic because
the stripped vendor binary has no reliable per-function mapping symbols.
Relocations, indirect calls and full data-flow are NOT fully decoded.

No shell, network, device, filesystem writes, firmware execution or HA API.
Never print unrelated literal-pool bytes, user room geometry or credentials.
"""
from __future__ import annotations

from collections import Counter
import struct

from trace_stock_room_dispatch import ELF32ARM, TOKENS, need

MAX_HITS_PER_KIND=40
WINDOW_A32=5
WINDOW_THUMB16=8
MASK32=0xffffffff


def _ror(value, shift):
    shift%=32
    return ((value>>shift)|(value<<(32-shift)))&MASK32 if shift else value


def va_bytes(elf:ELF32ARM,address:int,length:int):
    if not (type(address) is int and type(length) is int
            and 0<length<=8):
        return None
    for seg in elf.segments:
        if seg.address<=address and address+length<=seg.address+seg.length:
            p=seg.offset+(address-seg.address)
            return elf.raw[p:p+length]
    return None


def u32(elf,address):
    raw=va_bytes(elf,address,4)
    return struct.unpack("<I",raw)[0] if raw and len(raw)==4 else None


def _a32_cond(word):
    return word>>28!=0xf


def a32_adr(word,pc):
    """Return absolute candidate address from ARM immediate ADD/SUB PC."""
    if not _a32_cond(word) or (word&0x0e000000)!=0x02000000:
        return None
    op=(word>>21)&15
    s=(word>>20)&1
    rn=(word>>16)&15
    rd=(word>>12)&15
    if op not in (2,4) or s or rn!=15 or rd==15:
        return None
    imm=_ror(word&255,2*((word>>8)&15))
    return rd, ((pc+8+imm) if op==4 else (pc+8-imm))&MASK32


def a32_mov_half(word):
    if not _a32_cond(word):
        return None
    kind=word&0x0ff00000
    if kind not in (0x03000000,0x03400000):
        return None
    rd=(word>>12)&15
    if rd==15:
        return None
    imm=((word>>4)&0xf000)|(word&0xfff)
    return kind==0x03400000,rd,imm


def a32_literal_address(word,pc):
    # ARM LDR Rd, [PC, +/- immediate], pre-indexed, word.
    if not _a32_cond(word) or (word&0x0f7f0000)!=0x051f0000:
        return None
    rd=(word>>12)&15
    if rd==15:
        return None
    disp=(word&0xfff)*(1 if word&(1<<23) else -1)
    return rd,(pc+8+disp)&MASK32


def a32_pc_register_add(word,loaded):
    # ADD/SUB Rd, PC, Rm; no shifts; or commutative ADD Rd, Rn, PC.
    if not _a32_cond(word) or (word&0x0e000000)!=0x00000000:
        return None
    op=(word>>21)&15
    if op not in (2,4) or word&(1<<20):
        return None
    rd=(word>>12)&15
    rn=(word>>16)&15
    rm=word&15
    shift=(word>>4)&255
    if shift!=0 or rd==15:
        return None
    if rn==15 and rm==loaded:
        return op==4
    if op==4 and rn==loaded and rm==15:
        return True
    return None


def _thumb16_adr(halfword,pc):
    if (halfword&0xf800)!=0xa000:
        return None
    return (((pc+4)&~3)+((halfword&0xff)<<2))&MASK32


def _thumb16_ldr(halfword,pc):
    if (halfword&0xf800)!=0x4800:
        return None
    return (halfword>>8)&7, (((pc+4)&~3)+((halfword&0xff)<<2))&MASK32


def _thumb16_add_pc(halfword,loaded):
    # Thumb-1 ADD (high registers) encoding 010001 00 H1 H2 Rm Rd.
    if (halfword&0xff00)!=0x4400:
        return False
    source=((halfword>>6)&1)*8+((halfword>>3)&7)
    dest=((halfword>>7)&1)*8+(halfword&7)
    return dest==loaded and source==15


def _thumb32_ldr(hw1,hw2,pc):
    # T32 LDR literal positive/negative T2. First halfword F8DF or F85F.
    if hw1 not in (0xf8df,0xf85f):
        return None
    rt=hw2>>12
    if rt==15:
        return None
    disp=hw2&0xfff
    address=((pc+4)&~3)+(disp if hw1==0xf8df else -disp)
    return rt,address&MASK32


def _add_hit(hits,kind,site,target):
    key=(kind,site,target)
    if len(hits[kind])<MAX_HITS_PER_KIND:
        hits[kind].add((site,target))


def matching_sites(elf:ELF32ARM,targets):
    """Statically correlate only exact known mapped string addresses."""
    need(type(elf) is ELF32ARM and isinstance(targets,(set,frozenset)),
         "Invalid ELF/string target collection")
    targetset=set(targets)
    need(len(targetset)<=128 and all(type(v) is int and 0<=v<=MASK32
                                    for v in targetset),
         "Invalid bounded target set")
    hits={kind:set() for kind in (
        "a32_adr","a32_ldr_add_pc","a32_movw_movt",
        "thumb16_adr","thumb16_ldr_pointer",
        "thumb16_ldr_add_pc","thumb32_ldr_pointer",
        "thumb32_ldr_add_pc")}
    if not targetset:
        return hits
    for seg in elf.segments:
        if not seg.flags&1:
            continue
        base=(seg.address+3)&~3
        pc=base
        end=seg.address+seg.length
        while pc+4<=end:
            word=u32(elf,pc)
            if word is None:
                break
            adr=a32_adr(word,pc)
            if adr and adr[1] in targetset:
                _add_hit(hits,"a32_adr",pc,adr[1])
            load=a32_literal_address(word,pc)
            if load is not None:
                reg,pool=load
                value=u32(elf,pool)
                if value is not None:
                    # Only paired ADD/SUB using THIS literal register.
                    for step in range(1,WINDOW_A32+1):
                        follow=u32(elf,pc+4*step)
                        if follow is None:
                            break
                        add=a32_pc_register_add(follow,reg)
                        if add is None:
                            continue
                        address=(pc+4*step+8+value*(1 if add else -1))&MASK32
                        if address in targetset:
                            _add_hit(hits,"a32_ldr_add_pc",pc,address)
            mov=a32_mov_half(word)
            if mov is not None and mov[0] is False:
                _,rd,low=mov
                for step in range(1,WINDOW_A32+1):
                    follow=u32(elf,pc+step*4)
                    if follow is None:break
                    high=a32_mov_half(follow)
                    if high and high[0] and high[1]==rd:
                        target=(high[2]<<16)|low
                        if target in targetset:
                            _add_hit(hits,"a32_movw_movt",pc,target)
            pc+=4

        # Thumb can start at any halfword offset. This is intentionally a
        # heuristic scan and is NOT labelled a control-flow verified match.
        pc=(seg.address+1)&~1
        while pc+2<=end:
            data=va_bytes(elf,pc,2)
            if data is None:break
            hw=struct.unpack("<H",data)[0]
            target=_thumb16_adr(hw,pc)
            if target in targetset:
                _add_hit(hits,"thumb16_adr",pc,target)
            for form in ("t16","t32"):
                if form=="t16":
                    load=_thumb16_ldr(hw,pc)
                    inst_size=2
                else:
                    other=va_bytes(elf,pc+2,2)
                    load=_thumb32_ldr(hw,struct.unpack("<H",other)[0],pc) if other else None
                    inst_size=4
                if load is None:
                    continue
                reg,pool=load
                value=u32(elf,pool)
                if value is None:
                    continue
                if value in targetset:
                    kind="thumb16_ldr_pointer" if form=="t16" else "thumb32_ldr_pointer"
                    _add_hit(hits,kind,pc,value)
                # Thumb16 high-reg ADD Rd,PC can be paired to literal load.
                for step in range(0,WINDOW_THUMB16):
                    pos=pc+inst_size+step*2
                    raw=va_bytes(elf,pos,2)
                    if raw is None:break
                    h=struct.unpack("<H",raw)[0]
                    if _thumb16_add_pc(h,reg):
                        target=(value+pos+4)&MASK32
                        if target in targetset:
                            kind="thumb16_ldr_add_pc" if form=="t16" else "thumb32_ldr_add_pc"
                            _add_hit(hits,kind,pc,target)
            pc+=2
    return hits


def report(elf:ELF32ARM):
    # Scan executable segments just ONCE for all exact strings. A single
    # firmware image may contain millions of ARM words: repeated per-token
    # disassembly would be wasteful and amplify DoS risk on malformed ELF.
    literal_index={token:set(elf.exact_literals(token)) for token in TOKENS}
    all_literals=set().union(*literal_index.values())
    hits=matching_sites(elf,all_literals)
    result={}
    for token,literals in literal_index.items():
        local={kind:{(site,target) for site,target in occurrences
                     if target in literals}
               for kind,occurrences in hits.items()}
        result[token]={
            "exact_nul_literals":len(literals),
            "candidate_addressing":{k:len(v) for k,v in local.items()},
            "candidate_site_addresses":{
                k:[hex(x[0]) for x in sorted(v)[:8]]
                for k,v in local.items() if v},
            "native_rpc_dispatch_verified":False,
            "room_edit_firmware_supported":False,
        }
    return {
        "format":"viomi-v8-static-arm-relative-xrefs-v1",
        "processor":"elf32-arm-little-endian",
        "token_evidence":result,
        "thumb_discovery_heuristic":True,
        "relocations_and_control_flow_unverified":True,
        "native_rpc_dispatch_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

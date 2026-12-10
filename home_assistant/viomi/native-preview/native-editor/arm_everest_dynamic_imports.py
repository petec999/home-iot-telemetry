#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline ARM ELF import resolution without section headers.

For factory ELF32 ARM only, resolve classic 3-word PLT stubs via the
file-backed PT_DYNAMIC, DT_JMPREL and dynamic symbol/string tables.
Use actual relocation records, not guessed library function names.
Never load or execute the ELF. Return bounded static evidence only.
"""
from __future__ import annotations

import struct
import re
from collections import Counter

import arm_relative_room_xrefs as relative
from trace_stock_room_dispatch import ELF32ARM, SAFE_NAME

PT_DYNAMIC=2
DT_NULL=0
DT_STRTAB=5
DT_SYMTAB=6
DT_STRSZ=10
DT_SYMENT=11
DT_PLTRELSZ=2
DT_PLTREL=20
DT_JMPREL=23
DT_REL=17
DT_RELA=7
R_ARM_JUMP_SLOT=22
MAX_DYNAMIC=4096
MAX_RELOCS=65536
MAX_STRTAB=16*1024*1024
MAX_SYMBOL_INDEX=200000
MAX_SITES=20
MAX_SPAN=1024
TARGETS=(0x206e9c,0x207190,0x20593c,0x205bb8,0x205fa8,0x206e60,
         0x20716c,0x205570,0x6a854c,0x2b5f28,0x24b564,0x256884,
         0x2b9edc,0x220b50)
STORAGE_WINDOWS={"catalogue_path":("customer_map_list_path",0x24cf40),
                 "scheme_path_1":("scheme_data.info",0x24eba0),
                 "scheme_path_2":("scheme_data.info",0x255b54)}


def need(ok):
    if not ok:
        raise ValueError("Unqualified stock dynamic import evidence")


def mapped(elf,addr,length):
    need(type(addr) is int and type(length) is int and
         0<=addr<=0xffffffff and 0<length<=MAX_STRTAB and
         addr+length<=0x100000000)
    owners=[s for s in elf.segments if
            s.address<=addr and addr+length<=s.address+s.length]
    need(len(owners)==1)
    seg=owners[0]
    p=seg.offset+addr-seg.address
    return elf.raw[p:p+length]


def dynamic_entries(elf):
    need(type(elf) is ELF32ARM)
    header=struct.unpack_from("<16sHHIIIIIHHHHHH",elf.raw,0)
    phoff,phentsize,phnum=header[5],header[9],header[10]
    # Header indices: e_phoff=5, e_phentsize=9, e_phnum=10.
    rows=[]
    for i in range(phnum):
        p=phoff+i*phentsize
        kind,off,va,_,size,memsz,_,_=struct.unpack_from("<8I",elf.raw,p)
        if kind==PT_DYNAMIC:
            need(0<size<=8*MAX_DYNAMIC and size%8==0 and size<=memsz
                 and off+size<=len(elf.raw))
            raw=elf.raw[off:off+size]
            need(mapped(elf,va,size)==raw)
            rows.append(raw)
    if not rows:
        return None
    need(len(rows)==1)
    tags={}
    for tag,val in struct.iter_unpack("<II",rows[0]):
        if tag==DT_NULL:
            return tags
        if tag in (DT_STRTAB,DT_SYMTAB,DT_STRSZ,DT_SYMENT,
                   DT_PLTRELSZ,DT_PLTREL,DT_JMPREL):
            need(tag not in tags or tags[tag]==val)
            tags[tag]=val
    raise ValueError("Missing bounded dynamic terminator")


def import_slots(elf):
    tags=dynamic_entries(elf)
    if tags is None:
        return {"status":"no_pt_dynamic"},{}
    required={DT_STRTAB,DT_SYMTAB,DT_STRSZ,DT_SYMENT,
              DT_PLTRELSZ,DT_PLTREL,DT_JMPREL}
    if not required<=tags.keys():
        return {"status":"incomplete_dynamic_import_tags"},{}
    need(tags[DT_SYMENT]==16 and 0<tags[DT_STRSZ]<=MAX_STRTAB)
    need(tags[DT_PLTREL] in (DT_REL,DT_RELA))
    entry=8 if tags[DT_PLTREL]==DT_REL else 12
    size=tags[DT_PLTRELSZ]
    need(size%entry==0 and 0<size<=MAX_RELOCS*entry)
    table=mapped(elf,tags[DT_JMPREL],size)
    names=mapped(elf,tags[DT_STRTAB],tags[DT_STRSZ])
    slots={}
    seen=set()
    counts=Counter()
    for pos in range(0,size,entry):
        slot,info=struct.unpack_from("<II",table,pos)
        typ=info&255
        counts[typ]+=1
        if typ!=R_ARM_JUMP_SLOT:
            continue
        need(slot%4==0 and slot not in seen)
        seen.add(slot)
        # Import relocation may target zero-filled GOT storage in a
        # PT_LOAD memsz tail, so do not insist the slot has file bytes.
        index=info>>8
        need(0<index<=MAX_SYMBOL_INDEX)
        sym=mapped(elf,tags[DT_SYMTAB]+16*index,16)
        nameoff,_,_,_,_,shndx=struct.unpack("<IIIBBH",sym)
        need(nameoff<len(names))
        # Only undefined symbols are imported; keep defined targets
        # separate and never assign their names to an imported stub.
        if shndx!=0:
            continue
        end=names.find(b"\0",nameoff,min(len(names),nameoff+196))
        if end<0:
            continue
        try:
            name=names[nameoff:end].decode("ascii")
        except UnicodeDecodeError:
            continue
        if SAFE_NAME.fullmatch(name):
            slots[slot]=name
    return {"status":"parsed_dynamic_relocations",
            "jump_slot_relocations":counts[R_ARM_JUMP_SLOT],
            "named_undefined_jump_slots":len(slots),
            "section_headers_required":False},slots


def classic_plt_slot(elf,pc):
    if pc%4 or not elf.is_executable_va(pc) or not elf.is_executable_va(pc+11):
        return None
    a,b,c=(relative.u32(elf,pc+i) for i in (0,4,8))
    if None in (a,b,c):
        return None
    # ADD ip,pc,#rotimm; ADD ip,ip,#rotimm;
    # LDR pc,[ip,+/-imm]! (preindex/writeback).
    if a&0xfffff000!=0xe28fc000 or b&0xfffff000!=0xe28cc000:
        return None
    if c&0xff7ff000!=0xe53cf000:
        return None
    imm=lambda w:relative._ror(w&255,2*((w>>8)&15))
    displacement=(c&0xfff)*(1 if c&(1<<23) else -1)
    return (pc+8+imm(a)+imm(b)+displacement)&0xffffffff


def resolve(elf,pc,slots):
    slot=classic_plt_slot(elf,pc)
    return {"address":hex(pc),"classic_plt_shape":slot is not None,
            "relocation_bound_import":slots.get(slot),
            "import_semantics_verified":False}


def bounded_prefix(elf,pc,size=160):
    import arm_room_rename_consumer as consumer
    need(0<size<=MAX_SPAN and size%4==0)
    return consumer.span(elf,pc,pc+size)


def relevant_symbols(elf):
    # Defined symbols are optional. Never output unrelated factory strings.
    pattern=re.compile(r"CCustomerMapList|CCustomerPlan|CCleanRoom|"
                       r"CRoomCleanPlan|CSchemeData|CAreaGeneration")
    names=[s for s in elf.symbols if pattern.search(s.name)]
    chosen=sorted(names,key=lambda s:(s.typ!=2,s.address,s.name))[:32]
    return {"count":len(names),"truncated":len(names)>len(chosen),
            "defined":[{"name":s.name,"address":hex(s.address),"size":s.size}
                       for s in chosen]}


def analyze(elf):
    import arm_room_rename_consumer as consumer
    import arm_everest_case_trace as cases
    need(type(elf) is ELF32ARM)
    storage=consumer.storage_evidence(elf)
    dyn,slots=import_slots(elf)
    selected=set(TARGETS)
    contexts={}
    for name,(term,pc) in STORAGE_WINDOWS.items():
        need(hex(pc) in storage["known_fragments"][term]["a32_mov_pair_candidates"])
        view=consumer.span(elf,pc-64,pc+160)
        contexts[name]=view
        selected.update(int(b["target"],16) for b in view["direct_branches"]
                        if b["kind"]=="BL")
    need(len(selected)<=64)
    imports={hex(pc):resolve(elf,pc,slots) for pc in sorted(selected)}
    for view in contexts.values():
        for b in view["direct_branches"]:
            row=imports.get(b["target"])
            if row and row["relocation_bound_import"]:
                b["relocation_bound_import"]=row["relocation_bound_import"]
    # Reuse known bounded prologues and low-fan-in targets. Do not
    # pretend their full extent or purpose is already established.
    entries=(0x24cd34,0x24ea98,0x255880,0x2b5f28,0x255e6c,0x2dbdc4,
             0x24e0b4,0x255bb8,0x2b6d28,0x2b6e94,0x2b6380,0x2b64ec)
    follow=[]
    for pc in entries:
        view=bounded_prefix(elf,pc,160)
        for b in view["direct_branches"]:
            if b["kind"]=="BL":
                imported=resolve(elf,int(b["target"],16),slots)
                if imported["relocation_bound_import"]:
                    b["relocation_bound_import"]=imported["relocation_bound_import"]
        follow.append(view)
    caller_targets={0x24cd34,0x24ea98,0x255880,0x2b5f28}
    return {"format":"viomi-everest-dynamic-storage-import-evidence-v1",
            "dynamic_imports":dyn,"resolved_call_target_candidates":imports,
            "storage_contexts":contexts,"bounded_followup_windows":follow,
            "direct_caller_candidates":cases._find_callers(elf,caller_targets),
            "native_defined_symbol_evidence":relevant_symbols(elf),
            "static_only":True,"persistence_verified":False,
            "firmware_map_write_authorized":False,"navigation_authorized":False,
            "robot_commands":0}

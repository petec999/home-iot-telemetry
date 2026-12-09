#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded A32 structural branch exploration; never execute vendor firmware.

Separate branch targets, call continuations and unknown PC writes.
Recognize only explicit A32 fallthrough classes. Predication is not
evaluated: both syntactically possible paths are explored. No inferred
runtime values, indirect target resolution, Thumb or save permission.
Only factory virtual addresses and bounded instruction windows leave
the analyzer; no live memory, household maps or unknown strings.
"""
from __future__ import annotations

from collections import deque, defaultdict
import struct
import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import arm_room_rename_consumer as consumer
from trace_stock_room_dispatch import ELF32ARM

MAX_STEPS=480
MAX_RANGE=8192
MAX_CALLERS=24
MAX_WINDOWS=8


def need(ok):
    if not ok:
        raise ValueError("Unqualified bounded ARM trace")


def classify(word,pc):
    """Recognize control transfers and a conservative fallthrough subset.

    Unknown ordinary opcodes stop the structural path too. Never treat
    arbitrary instruction words/data as a fully decoded disassembly.
    """
    cond=word>>28
    pred=cond!=14
    b=calls.decode_a32_branch(word,pc)
    if b:
        if b["kind"]=="B":
            return "branch",pred,b["destination"]
        if b["kind"]=="BL":
            return "call",pred,b["destination"]
        if b["kind"]=="BLX_IMM":
            return "interworking_call",False,b["destination"]
        return "indirect_call",pred,None
    if cond==15:
        return "unsupported",False,None
    if word&0x0ffffff0==0x012fff10:
        return ("return" if word&15==14 else "indirect_jump"),pred,None
    if word&0x0fffffff==0x01a0f00e:
        return "return",pred,None
    major=(word>>25)&7
    rd=(word>>12)&15
    rn=(word>>16)&15
    # Block transfers; PC in the list can change control flow on a load.
    if major==4:
        if word&(1<<20) and word&(1<<15):
            return ("return" if rn==13 else "indirect_jump"),pred,None
        if rn==15 or not word&0xffff:
            return "unsupported",pred,None
        return "fallthrough",pred,None
    # Single data transfers; reject register-controlled shifts and PC
    # writeback, and do not confuse LDR pc with an ordinary load.
    if major in (2,3):
        if major==3 and word&16:
            return "unsupported",pred,None
        if rn==15 and (word&(1<<21) or not word&(1<<24)):
            return "unsupported",pred,None
        if word&(1<<20) and rd==15:
            return ("return" if rn==13 else "indirect_jump"),pred,None
        return "fallthrough",pred,None
    # MOVW/MOVT, simple immediate or register data processing. Exclude
    # miscellaneous encodings and undefined test/compare variants.
    if word&0x0ff00000 in (0x03000000,0x03400000):
        return ("fallthrough" if rd!=15 else "unsupported"),pred,None
    if major in (0,1):
        opcode=(word>>21)&15
        s=bool(word&(1<<20))
        if major==0 and word&0x90==0x90:
            return "unsupported",pred,None
        if opcode in (8,9,10,11):
            if not s or rd!=0:
                return "unsupported",pred,None
            return "fallthrough",pred,None
        if rd==15:
            return "indirect_jump",pred,None
        # Reject the miscellaneous group where the data-processing
        # opcode interpretation is not enough (e.g. status registers).
        if major==0 and word&0x01900000==0x01000000:
            return "unsupported",pred,None
        return "fallthrough",pred,None
    return "unsupported",pred,None


def trace(elf,start,lower,upper,*,max_steps=MAX_STEPS):
    need(type(elf) is ELF32ARM and all(type(x) is int and x%4==0
         for x in (start,lower,upper)) and lower<=start<upper and
         0<upper-lower<=MAX_RANGE and 0<max_steps<=MAX_STEPS)
    owners=[s for s in elf.segments if s.flags&1 and
            s.address<=lower and upper<=s.address+s.length]
    need(len(owners)==1)
    queue=deque([start])
    visited=set()
    instruction_words={}
    transfers=[]
    stops=[]
    exits=set()
    call_targets=set()
    while queue and len(visited)<max_steps:
        pc=queue.popleft()
        if pc in visited:
            continue
        if not lower<=pc<upper or pc%4:
            exits.add(pc)
            continue
        word=relative.u32(elf,pc)
        need(word is not None)
        visited.add(pc)
        instruction_words[pc]=struct.pack("<I",word)
        kind,pred,target=classify(word,pc)
        if kind=="fallthrough":
            queue.append(pc+4)
            continue
        item={"site":hex(pc),"kind":kind,"predicated":pred,
              "target":hex(target) if target is not None else None}
        transfers.append(item)
        if kind=="branch":
            queue.append(target)
            if pred:
                queue.append(pc+4)
        elif kind=="call":
            call_targets.add(target)
            # ABI call-return continuation is a hypothesis, not proof.
            queue.append(pc+4)
        elif kind in ("interworking_call","indirect_call"):
            stops.append(item)
            # Do not silently resume an unknown callee. A predicated
            # call could have been skipped.
            if pred:
                queue.append(pc+4)
        else:
            stops.append(item)
            if pred and kind!="unsupported":
                queue.append(pc+4)
    remaining={p for p in queue if p not in visited}
    blocks=[]
    for pc in sorted(instruction_words):
        if blocks and pc==blocks[-1][0]+len(blocks[-1][1]):
            blocks[-1][1].extend(instruction_words[pc])
        else:
            blocks.append((pc,bytearray(instruction_words[pc])))
    return {"start":hex(start),"instructions_visited":len(visited),
            "words_by_contiguous_range":[{"start":hex(p),"words_le_hex":v.hex()}
                                         for p,v in blocks],
            "control_transfers":transfers,
            "unconditional_and_conditional_stop_sites":stops,
            "bounded_range_exits":[hex(p) for p in sorted(exits)],
            "a32_direct_call_targets":[hex(p) for p in sorted(call_targets)],
            "worklist_truncated":bool(remaining),
            "unvisited_frontier_count":len(remaining),
            "runtime_reachability_verified":False,
            "complete_cfg_verified":False}


def _entry_candidates(elf,site):
    """Nearby conventional prologues, NOT function boundaries."""
    out=[]
    for pc in range(site,max(site-2048,0)-4,-4):
        if not elf.is_executable_va(pc):
            break
        w=relative.u32(elf,pc)
        if w is None:
            break
        if w&0xffff4000==0xe92d4000 or w==0xe52de004:
            out.append(pc)
            if len(out)==3:
                break
    return out


def _find_callers(elf,targets):
    hits=defaultdict(list)
    counts=defaultdict(int)
    for seg in elf.segments:
        if not seg.flags&1:
            continue
        lo=seg.offset+((-seg.address)%4)
        hi=seg.offset+seg.length
        hi=lo+max(0,(hi-lo)//4)*4
        for i,(word,) in enumerate(struct.iter_unpack("<I",memoryview(elf.raw)[lo:hi])):
            if word>>28==15 or word&0x0f000000!=0x0b000000:
                continue
            pc=seg.address+lo-seg.offset+4*i
            b=calls.decode_a32_branch(word,pc)
            if b and b["destination"] in targets:
                dest=b["destination"]
                counts[dest]+=1
                if len(hits[dest])<MAX_CALLERS:
                    hits[dest].append(hex(pc))
    return {hex(p):{"direct_bl_word_count":counts[p],
                    "sites":hits[p],
                    "list_truncated":counts[p]>len(hits[p])}
            for p in sorted(targets)}


def analyze(elf):
    need(type(elf) is ELF32ARM)
    start=0x2af718
    site=0x2af0f4
    word=relative.u32(elf,site)
    cmp=relative.u32(elf,site+4)
    branch=relative.u32(elf,site+8)
    need(word is not None and cmp is not None and branch is not None)
    mov=relative.a32_mov_half(word)
    if mov and not mov[0]:
        reg,val=mov[1:]
    else:
        need(word>>28==14 and word&0x0ff00000==0x03a00000)
        reg,val=(word>>12)&15,relative._ror(word&255,2*((word>>8)&15))
    need(word>>28==14 and reg!=15 and val==0x1ce and cmp>>28==14 and
         cmp&0x0ff0fff0==0x01500000 and reg in ((cmp>>16)&15,cmp&15))
    b=calls.decode_a32_branch(branch,site+8)
    need(b and b["kind"]=="B" and b["condition"]==0 and b["destination"]==start)
    # Independent known path references must still match.
    storage=consumer.storage_evidence(elf)
    refs={"catalogue_path":("customer_map_list_path",0x24cf40),
          "scheme_path_1":("scheme_data.info",0x24eba0),
          "scheme_path_2":("scheme_data.info",0x255b54)}
    anchors={}
    entries=set()
    for name,(term,pc) in refs.items():
        need(hex(pc) in storage["known_fragments"][term]["a32_mov_pair_candidates"])
        candidates=_entry_candidates(elf,pc)
        anchors[name]={"xref":hex(pc),
                       "nearby_prologue_candidates":[hex(p) for p in candidates],
                       "context":consumer.span(elf,pc-64,pc+160)}
        entries.update(candidates[:1])
    case=trace(elf,start,0x2aee00,0x2b0800)
    callee_addresses=[int(p,16) for p in case["a32_direct_call_targets"]]
    # Keep case windows and followups bounded; no recursive broad dump.
    follow=[]
    for p in callee_addresses:
        if len(follow)>=MAX_WINDOWS:
            break
        if elf.is_executable_va(p) and elf.is_executable_va(p+127):
            follow.append(consumer.span(elf,p,p+128))
    targets=entries|set(callee_addresses[:MAX_WINDOWS])|{0x24b564,0x2b5f28}
    return {"format":"viomi-stock-v8-everest-case-structural-v1",
            "selector_eq_branch_reverified":True,
            "case_trace":case,
            "bounded_callee_windows":follow,
            "callee_followup_limit_reached":len(callee_addresses)>len(follow),
            "storage_anchors":anchors,
            "direct_caller_candidates":_find_callers(elf,targets),
            "static_only":True,"end_to_end_consumer_verified":False,
            "persistence_verified":False,"firmware_map_write_authorized":False,
            "navigation_authorized":False,"robot_commands":0}

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Strict, inert A32 single-path provenance candidates for stock V8 type.

Starts immediately AFTER the independently qualified JSON-key accessor for
'type', with its ABI return register r0 marked as *hypothetical* source.
Recognizes ONLY unconditional A32 MOV(register), MOV(immediate), MOVW/MOVT,
SP-relative STR/LDR (fixed SP), immediate compares and direct BL/B.
An unknown opcode, conditional data instruction, indirect call or B stops the
scan. Direct BL invalidates caller-saved r0-r3/r12. The trace never follows
branches, never infers JSON value type, split/join enum, or device permissions.

A syntactically traceable comparison is NOT runtime/type semantic proof:
the accessor may return a JSON handle rather than the numeric type, the
compiler may branch elsewhere, and the callee may mutate referenced memory.
No I/O, network, filesystem writes, firmware execution, or robot APIs.
"""
from __future__ import annotations

import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import arm_room_parser_contract as parser
import arm_room_value_flow as flow
from trace_stock_room_dispatch import ELF32ARM

MAX_WORDS=768
MAX_CANDIDATES=12
CALLEE_CLOBBERS=frozenset((0,1,2,3,12))
NOP=0xe1a00000


def need(ok,message):
    if not ok:
        raise ValueError(message)


def _mov_register(word):
    # A32 unconditional MOV Rd,Rm, LSL #0; reject shifts and S bit.
    if type(word) is not int or (word>>28)!=14 or (
            word&0x0fe00ff0)!=0x01a00000:
        return None
    rd=(word>>12)&15
    rm=word&15
    return (rd,rm) if rd!=15 and rm!=15 else None


def _stack_transfer(word):
    # A32 unconditional STR/LDR word [sp,+#imm], preindex no writeback.
    if type(word) is not int or (word>>28)!=14 or (
            (word>>26)&3)!=1 or ((word>>25)&1)!=0 or (
            (word>>24)&1)!=1 or ((word>>23)&1)!=1 or (
            (word>>22)&1)!=0 or ((word>>21)&1)!=0 or (
            (word>>16)&15)!=13:
        return None
    rd=(word>>12)&15
    if rd in (13,15):
        return None
    return ("LDR" if word & (1<<20) else "STR",rd,word&0xfff)


def scan(elf:ELF32ARM,start:int,end:int,accessor_target:int)->dict:
    need(type(elf) is ELF32ARM and all(type(x) is int for x in
         (start,end,accessor_target)) and start%4==end%4==0 and
         0<end-start<=MAX_WORDS*4 and
         elf.is_executable_va(start) and elf.is_executable_va(end-4),
         "Unknown bounded A32 type follow-up")
    # r0 is the conventional return register, not a proven numeric type.
    tainted={0}
    slots=set()
    candidates=[]
    reason="end_of_bounded_span"
    stop=end
    scanned=0
    for pc in range(start,end,4):
        scanned+=1
        word=relative.u32(elf,pc)
        if word is None:
            reason="unmapped_instruction";stop=pc;break
        op=calls.decode_a32_branch(word,pc)
        if op:
            if op["kind"]=="BL" and op["condition"]==14 and op["direct"]:
                tainted.difference_update(CALLEE_CLOBBERS)
                continue
            if op["kind"]=="B":
                reason="control_flow_branch";stop=pc;break
            reason="unknown_indirect_or_conditional_call";stop=pc;break

        cmp=flow.immediate_compare(word)
        if cmp:
            if cmp["condition"]!=14:
                reason="predicated_comparison";stop=pc;break
            branch_word=relative.u32(elf,pc+4) if pc+4<end else None
            b=calls.decode_a32_branch(branch_word,pc+4) if (
                branch_word is not None) else None
            if cmp["operator"]=="CMP" and cmp["register"] in tainted and (
                    b and b["kind"]=="B" and b["condition"]!=14):
                candidates.append({
                    "compare_offset_words":(pc-start)//4,
                    "register":cmp["register"],
                    "immediate":cmp["immediate"],
                    "branch_condition":flow.A32_CONDITIONS[b["condition"]],
                    "branch_target":hex(b["destination"]),
                    "type_accessor_return_is_numeric_verified":False,
                    "branch_reachability_verified":False,
                })
                if len(candidates)>=MAX_CANDIDATES:
                    reason="candidate_report_limit";stop=pc;break
            continue
        mov=_mov_register(word)
        if mov:
            rd,rm=mov
            if rm in tainted:
                tainted.add(rd)
            else:
                tainted.discard(rd)
            continue
        wide=relative.a32_mov_half(word)
        if wide is not None and (word>>28)==14:
            tainted.discard(wide[1])
            continue
        imm=flow.immediate_move(word)
        if imm and imm["condition"]==14:
            tainted.discard(imm["register"])
            continue
        mem=_stack_transfer(word)
        if mem:
            kind,reg,offset=mem
            if kind=="STR":
                if reg in tainted:
                    slots.add(offset)
                else:
                    slots.discard(offset)
            elif offset in slots:
                tainted.add(reg)
            else:
                tainted.discard(reg)
            continue
        reason="unsupported_instruction";stop=pc;break

    return {
        "format":"viomi-stock-v8-a32-type-return-prefix-v1",
        "source_assumption":"aapcs_r0_after_type_json_key_accessor",
        "source_is_numeric_type_verified":False,
        "type_return_to_compare_candidates":candidates,
        "stop_reason":reason,
        "stop_offset_words":(stop-start)//4,
        "instructions_inspected":scanned,
        "analysis_reaches_scan_end":reason=="end_of_bounded_span",
        "single_path_prefix_only":True,
        "stack_alias_and_callee_memory_effects_verified":False,
        "full_cfg_verified":False,
        "type_0_or_1_meaning_verified":False,
        "vendor_coordinate_transform_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }


def analyze(elf:ELF32ARM)->dict:
    need(type(elf) is ELF32ARM,"Expected stock A32 ELF")
    p=parser.analyze(elf)
    schema=p["arrange_parser_span"]
    need(schema["all_six_key_accessors_share_one_direct_bl_target"] is True,
         "Native type JSON key accessor is not qualified")
    base=int(p["dispatch_cases"]["arrange_room"]["candidate_parser_entry"],16)
    ty=schema["key_accessor_calls"]["type"]
    pt=schema["key_accessor_calls"]["pointArr"]
    call=base+int(ty["accessor_call_offset"],16)
    end=base+int(pt["key_site_offset"],16)
    accessor=int(schema["shared_key_accessor_target"],16)
    opcode=relative.u32(elf,call)
    b=calls.decode_a32_branch(opcode,call) if opcode is not None else None
    need(b is not None and b["kind"]=="BL" and b["condition"]==14 and
         b["destination"]==accessor,"Native type accessor changed")
    result=scan(elf,call+4,end,accessor)
    return {
        **result,
        "type_accessor_call_offset":hex(call-base),
        "scan_end_before_pointArr_offset":hex(end-base),
        "native_field_string_and_BL_verified":True,
        "firmware_executed":False,
    }

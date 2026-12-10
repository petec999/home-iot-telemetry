#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded static checkpoint evidence from the running Everest executable.

No stock virtual addresses are used for discovery. Reuse the qualified
two-sample read-only transport; analyze only stable executable file bytes
in local RAM. Output fixed semantic labels, ELF virtual addresses and counts,
never binary bytes, raw strings, process identifiers or private data.
A32 matches and nearby calls are candidates, not proven executed paths.
"""
from __future__ import annotations

from collections import defaultdict
import contextlib
import io
import json
import struct
import subprocess
import time

import observe_active_everest as active
import arm_checkpoint_calls as audit
import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import arm_everest_dynamic_imports as dynamic
from trace_stock_room_dispatch import ELF32ARM

FORMAT = "viomi-runtime-checkpoint-evidence-v1"
LOG_PREFIX = "[CEntitySlamCarto] "
LOG_MESSAGES = {
    "load_finished": "load finished slam data !",
    "save_finished": "save finished slam data !",
    "load_unfinished": "load unfinished slam data !",
    "save_unfinished": "save unfinished slam data !",
    "load_scheme": "load scheme map",
    "delete_finished": "Delete finished slam data !",
}
FILE_TERMS = {**audit.TERMS, "catalogue": "customer_map_list_path.plan",
              "catalogue_stem": "customer_map_list_path"}
IMPORTS = {
    "_ZN4mrpt5utils17CFileOutputStreamC1Ev": "output_constructor",
    "_ZN4mrpt5utils17CFileOutputStreamC2Ev": "output_constructor",
    "_ZN4mrpt5utils17CFileOutputStream4openERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEb": "output_open",
    "_ZN4mrpt5utils17CFileOutputStream4openERKSsb": "output_open",
    "_ZN4mrpt5utils7CStream11WriteObjectEPKNS0_13CSerializableE": "write_object",
    "_ZN4mrpt5utils17CFileOutputStream5closeEv": "output_close",
    "_ZN4mrpt5utils17CFileOutputStreamD1Ev": "output_destructor",
    "_ZN4mrpt4slam19COccupancyGridMap2DD1Ev": "grid_destructor",
    "_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE9_M_appendEPKcj": "string_append",
    "_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE4swapERS4_": "string_swap",
}
MAX_REFERENCES = 12
MAX_CLUSTERS = 24
MAX_EVENTS = 20000
MAX_CONTEXT_CALLS = 6
MAX_SCAN_SECONDS = 75


def need(ok, reason):
    audit.need(ok, reason)


def words(elf):
    for seg in elf.segments:
        if not seg.flags&1:
            continue
        lo=seg.offset+((-seg.address)%4)
        hi=lo+max(0,(seg.offset+seg.length-lo)//4)*4
        for i,(word,) in enumerate(struct.iter_unpack("<I",memoryview(elf.raw)[lo:hi])):
            yield seg.address+lo-seg.offset+4*i,word,seg.address+seg.length


def literal_inventory(elf):
    found,targets=audit.literal_targets(elf,FILE_TERMS)
    for name,message in LOG_MESSAGES.items():
        key="diagnostic_"+name
        addresses=set()
        # Exact known messages only, allowing observed trailing whitespace.
        for suffix in ("", " ", "\n", " \n", "\r\n", " \r\n"):
            addresses.update(elf.exact_literals(LOG_PREFIX+message+suffix))
        need(len(addresses)<=64,"runtime_literal_address_limit")
        found[key]=sorted(addresses)
        for address in addresses:
            targets[address].add(key)
    return found,targets


def writer_clusters(events):
    """Bounded nearby open/write/close triples, NOT function boundaries."""
    writes=[i for i,row in enumerate(events) if row[2]=="write_object"]
    result=[]
    count=0
    for i in writes:
        site,end,_=events[i]
        before=[row for row in events[max(0,i-24):i]
                if row[1]==end and row[2]=="output_open" and 0<site-row[0]<=256]
        after=[row for row in events[i+1:i+25]
               if row[1]==end and row[2]=="output_close" and 0<row[0]-site<=256]
        if before and after:
            count+=1
            if len(result)<MAX_CLUSTERS:
                result.append({"open_site":hex(before[-1][0]),"write_site":hex(site),
                               "close_site":hex(after[0][0]),
                               "same_function_verified":False})
    return {"candidate_count":count,"samples":result,"truncated":count>len(result)}


def analyze(binary):
    elf=ELF32ARM(binary)
    deadline=time.monotonic()+MAX_SCAN_SECONDS
    found,targets=literal_inventory(elf)
    low_targets={a&65535 for a in targets}
    refs={name:[] for name in found}
    counts=dict.fromkeys(found,0)
    # Resolve actual JMP_SLOT relocations; do not infer imports by proximity
    # or by transferring PLT addresses from the archived stock binary.
    try:
        meta,slots=dynamic.import_slots(elf)
    except (ValueError,TypeError,struct.error):
        meta,slots={"status":"unqualified_dynamic_relocations"},{}
    selected_slots={slot:IMPORTS[name] for slot,name in slots.items() if name in IMPORTS}
    stubs={}
    for i,(pc,word,end) in enumerate(words(elf)):
        if i%16384==0:
            need(time.monotonic()<deadline,"runtime_scan_deadline")
        if selected_slots and word&0xfffff000==0xe28fc000 and pc+12<=end:
            slot=dynamic.classic_plt_slot(elf,pc)
            if slot in selected_slots:
                stubs[pc]=selected_slots[slot]
                need(len(stubs)<=256,"runtime_plt_limit")
    events=[]
    def record(pc,end,address,kind):
        for label in sorted(targets.get(address,())):
            counts[label]+=1
            if len(refs[label])<MAX_REFERENCES:
                refs[label].append((pc,end,kind))
    for i,(pc,word,end) in enumerate(words(elf)):
        if i%16384==0:
            need(time.monotonic()<deadline,"runtime_scan_deadline")
        if word>>28!=15 and word&0x0f000000==0x0b000000:
            branch=calls.decode_a32_branch(word,pc)
            role=stubs.get(branch["destination"]) if branch else None
            if role:
                events.append((pc,end,role))
                need(len(events)<=MAX_EVENTS,"runtime_import_call_limit")
        if word>>28!=14:
            continue
        ldr=relative.a32_literal_address(word,pc)
        if ldr is not None:
            record(pc,end,relative.u32(elf,ldr[1]),"a32_ldr_literal_pointer")
        adr=relative.a32_adr(word,pc)
        if adr is not None:
            record(pc,end,adr[1],"a32_adr")
        if word&0x0ff00000!=0x03000000:
            continue
        low=relative.a32_mov_half(word)
        if low is None or low[2] not in low_targets:
            continue
        for step in range(1,6):
            q=pc+step*4
            if q+4>end:
                break
            follow=relative.u32(elf,q)
            if follow is None:
                break
            high=relative.a32_mov_half(follow)
            if high and high[1]==low[1]:
                if high[0] and follow>>28==14:
                    record(pc,end,(high[2]<<16)|low[2],"a32_movw_movt_candidate")
                break

    def context(pc,end,kind,diagnostic):
        row={"site":hex(pc),"kind":kind}
        if diagnostic:
            nearby=[]
            for q in range(pc+4,min(end,pc+112),4):
                word=relative.u32(elf,q)
                b=calls.decode_a32_branch(word,q) if word is not None else None
                if b and b["kind"]=="BL" and elf.is_executable_va(b["destination"]):
                    nearby.append({"site":hex(q),"target":hex(b["destination"]),
                                   "role":stubs.get(b["destination"],"local_or_unresolved"),
                                   "conditional":b["condition"]!=14})
                    if len(nearby)==MAX_CONTEXT_CALLS:
                        break
            row["nearby_call_candidates"]=nearby
        return row

    literal_report={}
    for key in found:
        literal_report[key]={"exact_literal_count":len(found[key]),
                             "reference_count":counts[key],
                             "truncated":counts[key]>len(refs[key]),
                             "samples":[context(pc,end,kind,key.startswith("diagnostic_"))
                                        for pc,end,kind in refs[key]]}
    roles=sorted(set(IMPORTS.values()))
    events.sort()
    result={"format":FORMAT,"runtime_elf_arm32":True,
            "discovery_uses_stock_virtual_addresses":False,
            "literal_evidence":literal_report,
            "dynamic_relocation_status":meta["status"],
            "relocation_import_roles":{r:sum(v==r for v in selected_slots.values()) for r in roles},
            "recognized_plt_stubs":{r:sum(v==r for v in stubs.values()) for r in roles},
            "direct_import_call_candidates":{r:sum(e[2]==r for e in events) for r in roles},
            "nearby_writer_call_triples":writer_clusters(events),
            "all_indirect_or_thumb_paths_resolved":False,
            "runtime_reachability_verified":False,
            "runtime_writer_semantics_verified":False,
            "writer_isolation_verified":False,"persistence_verified":False,
            "firmware_map_write_authorized":False,"navigation_authorized":False,
            "binary_bytes_exported":False}
    need(len(json.dumps(result,separators=(",",":")).encode())<=22000,
         "runtime_evidence_size_limit")
    return result


def main():
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            result=active.run(inspector=analyze)
        code=0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,
            struct.error,subprocess.SubprocessError) as error:
        result={"format":FORMAT,"outcome":"refused","error_type":type(error).__name__,
                "reason":error.reason if isinstance(error,audit.AuditRefusal) else "source_or_transport_refused",
                "writer_isolation_verified":False,"navigation_authorized":False,
                "firmware_map_write_authorized":False,"robot_control_commands":0,
                "robot_file_writes":0,"ha_config_writes":0,"binary_bytes_exported":False}
        code=2
    print(json.dumps(result,allow_nan=False,separators=(",",":")))
    return code


if __name__=="__main__":
    raise SystemExit(main())

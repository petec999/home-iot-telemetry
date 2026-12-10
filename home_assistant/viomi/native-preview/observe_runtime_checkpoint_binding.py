#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Focused active-ELF checkpoint and catalogue binding evidence.

All runtime locations below derive from the completed active-ELF discovery
and explicitly labelled structural hypotheses. Re-read the same two stable
executable samples using the reviewed owner transport. Verify instruction,
literal and relocation identities in RAM; never output private binaries,
hashes or identifiers. No service changes, memory reads, maps or writes.

Even all matching anchors are static evidence, not proof of control-flow
reachability, absence of indirect writers, durable persistence or permission.
"""
from __future__ import annotations

import contextlib
import io
import json
import struct
import subprocess

import observe_active_everest as active
import arm_checkpoint_calls as audit
import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import arm_everest_dynamic_imports as dynamic
from trace_stock_room_dispatch import ELF32ARM

FORMAT = "viomi-runtime-checkpoint-binding-v3"
# Hypotheses from independently discovered runtime callsites/literals:
# wrapper/stream windows moved by +0xb3d8; constructor literals +0xb3c0.
# The possible catalogue writer is a separate open/write/close triple.
WRITER = (0x4f2fbc, 0x4f3184)
CATALOGUE = (0x22eea0, 0x22ef28)
WRAPPER_WORDS = {
    "finished_load_pointer": (0x4f2a9c,0xe590506c),
    "finished_load_length": (0x4f2aa4,0xe5904070),
    "unfinished_load_pointer": (0x4f2b98,0xe5905084),
    "unfinished_load_length": (0x4f2ba0,0xe5904088),
    "finished_save_pointer": (0x4f318c,0xe590506c),
    "finished_save_length": (0x4f3194,0xe5904070),
    "unfinished_save_pointer": (0x4f3288,0xe5905084),
    "unfinished_save_length": (0x4f3290,0xe5904088),
    "finished_load_flag": (0x4f2b08,0xe3a02001),
    "unfinished_load_flag": (0x4f2c04,0xe3a02001),
    "finished_save_flag": (0x4f31f8,0xe3a02001),
    "unfinished_save_flag": (0x4f32f4,0xe3a02001),
}
WRITER_WORDS = {
    "parent_grid_pointer": (0x4f2fe8,0xe5944010),
    "open_stream_argument": (0x4f3068,0xe28d0020),
    "write_object_argument": (0x4f3084,0xe28d1fd2),
    "write_stream_argument": (0x4f3088,0xe28d0020),
    "close_stream_argument": (0x4f3090,0xe28d0020),
    "normal_return_value": (0x4f30c8,0xe3a00001),
}
PATH_WORDS = {
    "finished_field_initialization": (0x4ef5e4,0xe584306c),
    "unfinished_field_initialization": (0x4ef5e8,0xe5842084),
    "finished_path_destination": (0x4ef804,0xe1a00005),
    "unfinished_path_destination": (0x4ef910,0xe1a0000b),
}
# These are semantic ADD-immediate checks, not a single rotated encoding.
PATH_ADDS = {
    "finished_field": (0x4ef710,5,4,0x6c),
    "unfinished_field": (0x4ef850,11,4,0x84),
}
CATALOGUE_WORDS = {
    "catalogue_writer_path": (0x22eec8,0xe5941078),
    "catalogue_path_destination": (0x228f38,0xe1a0000b),
    "catalogue_path_temporary": (0x228f3c,0xe28d1050),
}
CATALOGUE_ADDS = {
    "catalogue_object": (0x22eef8,1,4,0x2c0),
    "catalogue_path_field": (0x228f08,11,4,0x78),
}
DISPATCH = {
    "load_finished": (0x29d688,0x29d6a0,0x4f2a94,"load finished slam data !"),
    "save_finished": (0x29d7b4,0x29d7cc,0x4f3184,"save finished slam data !"),
    "load_unfinished": (0x29d98c,0x29d9a4,0x4f2b90,"load unfinished slam data !"),
    "save_unfinished": (0x29d794,0x29d7ac,0x4f3280,"save unfinished slam data !"),
    "load_scheme": (0x29d9b0,0x29d9c4,0x4ede10,"load scheme map"),
    "delete_finished": (0x29d778,0x29d78c,0x4edc2c,"Delete finished slam data !"),
}
EDGES = {
    "finished_loader_to_common": (0x4f2b10,0x4f1f88),
    "unfinished_loader_to_common": (0x4f2c0c,0x4f1f88),
    "finished_writer_to_common": (0x4f3200,WRITER[0]),
    "unfinished_writer_to_common": (0x4f32fc,WRITER[0]),
}
FILE_REFS = {
    "finished_grid": (0x4ef7b8,1,"carto_slam.data"),
    "unfinished_grid": (0x4ef8c8,1,"unfinished_carto_slam.data"),
    "catalogue": (0x228f1c,1,"customer_map_list_path.plan"),
}
IMPORT_NAMES = {
    "constructor": ("_ZN4mrpt5utils17CFileOutputStreamC1Ev",
                    "_ZN4mrpt5utils17CFileOutputStreamC2Ev"),
    "open": ("_ZN4mrpt5utils17CFileOutputStream4openERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEb",
             "_ZN4mrpt5utils17CFileOutputStream4openERKSsb"),
    "write": ("_ZN4mrpt5utils7CStream11WriteObjectEPKNS0_13CSerializableE",),
    "close": ("_ZN4mrpt5utils17CFileOutputStream5closeEv",),
    "grid_destructor": ("_ZN4mrpt4slam19COccupancyGridMap2DD1Ev",),
    "stream_destructor": ("_ZN4mrpt5utils17CFileOutputStreamD1Ev",),
    "append": ("_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE9_M_appendEPKcj",),
    "swap": ("_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE4swapERS4_",),
}
STREAM_CALLS = {
    "construct": (0x4f3010,"constructor"), "open": (0x4f306c,"open"),
    "write": (0x4f308c,"write"), "close": (0x4f3094,"close"),
    "destroy_stream": (0x4f30b4,"stream_destructor"),
    "destroy_grid": (0x4f30bc,"grid_destructor"),
}
PATH_CALLS = {
    "finished_append": (0x4ef7c8,"append"), "finished_swap": (0x4ef828,"swap"),
    "unfinished_append": (0x4ef8d8,"append"), "unfinished_swap": (0x4ef934,"swap"),
}
CATALOGUE_CALLS = {
    "catalogue_construct": (0x22eec4,"constructor"),
    "catalogue_open": (0x22eee0,"open"),
    "catalogue_write": (0x22ef00,"write"),
    "catalogue_close": (0x22ef08,"close"),
    "catalogue_append": (0x228f28,"append"),
    "catalogue_swap": (0x228f40,"swap"),
}


def word_at(elf,pc):
    if not elf.is_executable_va(pc) or not elf.is_executable_va(pc+3):
        return None
    return relative.u32(elf,pc)


def match_word(elf,pc,expected):
    return word_at(elf,pc)==expected


def match_add(word,rd,rn,offset):
    return (type(word) is int and
            word&0xfffff000==(0xe2800000|(rn<<16)|(rd<<12)) and
            relative._ror(word&255,2*((word>>8)&15))==offset)


def branch_target(elf,pc):
    b=calls.decode_a32_branch(word_at(elf,pc),pc)
    if (b and b["kind"]=="BL" and b["condition"]==14 and
            elf.is_executable_va(b["destination"])):
        return b["destination"]
    return None


def match_import(elf,slots,pc,names):
    dest=branch_target(elf,pc)
    return dest is not None and dynamic.resolve(elf,dest,slots)["relocation_bound_import"] in names


def literal_pair(elf,pc,reg,literals):
    word=word_at(elf,pc)
    low=relative.a32_mov_half(word) if word is not None else None
    if not low or low[0] or low[1]!=reg or word>>28!=14:
        return False
    # Match the same bounded MOVW/MOVT candidate pattern used in V1.
    # This alone does not establish full register dataflow.
    for step in range(1,6):
        w=word_at(elf,pc+step*4)
        if w is None:
            break
        high=relative.a32_mov_half(w)
        if high and high[1]==reg:
            return bool(high[0] and w>>28==14 and
                        ((high[2]<<16)|low[2]) in literals)
    return False


def report_checks(checks):
    return {"checked":len(checks),"matched":sum(v is True for v in checks.values()),
            "all_match":bool(checks) and all(v is True for v in checks.values()),
            "failed_labels":[k for k,v in checks.items() if v is not True]}


# Focused follow-up to the five unmatched hypotheses in the completed V2.
# Preserve the original 64 checks. Do not count newly discovered targets as
# evidence that the old hypothesized addresses were correct.
MAX_STORE_WINDOW = 256
MAX_READER_WINDOW = 3072
MAX_NEARBY_CALLS = 24


def decode_store(word):
    """Unconditional A32 STR Rt,[Rn,#imm] (word, pre-index, no writeback)."""
    if type(word) is not int or word & 0xff700000 != 0xe5000000:
        return None
    rn=(word>>16)&15
    rt=(word>>12)&15
    if rn==15 or rt==15:
        return None
    offset=(word&0xfff)*(1 if word&(1<<23) else -1)
    return rn,rt,offset


def store_candidates(elf,start,end,offsets=(0x6c,0x84)):
    audit.need(start%4==end%4==0 and 0<end-start<=MAX_STORE_WINDOW,
               "store_window_bounds")
    result=[]
    for pc in range(start,end,4):
        item=decode_store(word_at(elf,pc))
        if item and item[2] in offsets:
            rn,rt,offset=item
            result.append({"site":hex(pc),"base_register":rn,
                           "source_register":rt,"field_offset":offset})
    return result


def import_role(elf,slots,target):
    if target is None:
        return "no_unconditional_direct_bl"
    info=dynamic.resolve(elf,target,slots)
    name=info["relocation_bound_import"]
    if name is None:
        return "unresolved_plt" if info["classic_plt_shape"] else "local_or_unresolved"
    for role,names in IMPORT_NAMES.items():
        if name in names:
            return role
    # Only export fixed labels for relevant imported operation families.
    # Do not export arbitrary mangled symbols or private strings.
    for prefix,role in (
        ("_ZN4mrpt5utils16CFileInputStreamC","input_constructor"),
        ("_ZN4mrpt5utils16CFileInputStream4open","input_open"),
        ("_ZN4mrpt5utils16CFileInputStream5close","input_close"),
        ("_ZN4mrpt5utils16CFileInputStreamD","input_destructor"),
        ("_ZN4mrpt5utils7CStream10ReadObject","read_object"),
        ("_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE10_M_replace","string_replace"),
        ("_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE9_M_append","append_family"),
        ("_ZNSs9_M_append","append_family"),
        ("_ZNSs6append","append_family"),
    ):
        if name.startswith(prefix):
            return role
    return "other_relocation_bound_import"


def nearby_calls(elf,slots,start,end):
    audit.need(start%4==end%4==0 and 0<end-start<=MAX_READER_WINDOW,
               "call_window_bounds")
    counts={}
    selected=[]
    for pc in range(start,end,4):
        target=branch_target(elf,pc)
        if target is None:
            continue
        role=import_role(elf,slots,target)
        counts[role]=counts.get(role,0)+1
        if role not in ("local_or_unresolved","other_relocation_bound_import",
                        "unresolved_plt") and len(selected)<MAX_NEARBY_CALLS:
            selected.append({"site":hex(pc),"role":role})
    return {"start":hex(start),"end_exclusive":hex(end),
            "role_counts":counts,"selected_sites":selected,
            "selected_sites_truncated":sum(n for r,n in counts.items() if r not in
                ("local_or_unresolved","other_relocation_bound_import","unresolved_plt"))>len(selected),
            "exact_function_bounds_verified":False}


def resolve_v2_gaps(elf,slots):
    # Directly decode the failed loader callsites without assigning an
    # expected destination. Their equality is a separate new observation.
    targets={label:branch_target(elf,EDGES[label][0]) for label in
             ("finished_loader_to_common","unfinished_loader_to_common")}
    values=list(targets.values())
    common=values[0] if values[0] is not None and values[0]==values[1] else None
    reader=None
    # Scan only if the independently decoded shared target lies in the
    # bounded preceding region. The next known wrapper is a scan boundary,
    # not a proof of function extent.
    stop=0x4f2a94
    if common is not None and 0<stop-common<=MAX_READER_WINDOW:
        try:
            audit.window(elf,common,stop)
        except ValueError:
            pass
        else:
            reader=nearby_calls(elf,slots,common,stop)
    stores=store_candidates(elf,0x4ef580,0x4ef680)
    append_site=CATALOGUE_CALLS["catalogue_append"][0]
    append_target=branch_target(elf,append_site)
    return {
        "loader_actual_direct_targets":{k:hex(v) if v is not None else None
                                        for k,v in targets.items()},
        "same_direct_loader_target_observed":common is not None,
        "shared_loader_bounded_import_inventory":reader,
        "constructor_store_candidates":stores,
        "constructor_store_window":{"start":"0x4ef580","end_exclusive":"0x4ef680"},
        "catalogue_path_call_actual_role":import_role(elf,slots,append_target),
        "catalogue_path_nearby_import_inventory":
            nearby_calls(elf,slots,0x228f1c,0x228f60),
        "original_v2_mismatches_not_reclassified_as_pass":True,
        "full_register_dataflow_verified":False,
        "exact_function_bounds_verified":False,
    }


def analyze(binary):
    elf=ELF32ARM(binary)
    try:
        meta,slots=dynamic.import_slots(elf)
    except (ValueError,TypeError,struct.error):
        meta,slots={"status":"unqualified_dynamic_relocations"},{}
    def words(table):
        return {k:match_word(elf,*v) for k,v in table.items()}
    def adds(table):
        return {k:match_add(word_at(elf,pc),rd,rn,offset)
                for k,(pc,rd,rn,offset) in table.items()}
    def imports(table):
        return {k:match_import(elf,slots,pc,IMPORT_NAMES[role])
                for k,(pc,role) in table.items()}
    dispatch={}
    for label,(pc,call,target,message) in DISPATCH.items():
        literals=set()
        for suffix in (""," ","\n"," \n","\r\n"," \r\n"):
            literals.update(elf.exact_literals("[CEntitySlamCarto] "+message+suffix))
        dispatch[label+"_literal"]=literal_pair(elf,pc,2,literals)
        dispatch[label+"_direct_call"]=branch_target(elf,call)==target
    paths={}
    for key,(pc,reg,term) in FILE_REFS.items():
        literals=set()
        for prefix in audit.PREFIXES:
            literals.update(elf.exact_literals(prefix+term))
        paths[key]=literal_pair(elf,pc,reg,literals)
    groups={
        "diagnostic_and_direct_dispatch":dispatch,
        "distinct_wrapper_fields_and_flags":words(WRAPPER_WORDS),
        "common_reader_writer_edges":{k:branch_target(elf,pc)==target
                                     for k,(pc,target) in EDGES.items()},
        "checkpoint_path_literals_and_fields":{
            **{k:v for k,v in paths.items() if k!="catalogue"},
            **words(PATH_WORDS),**adds(PATH_ADDS),**imports(PATH_CALLS)},
        "common_grid_writer_stream_calls":{**words(WRITER_WORDS),**imports(STREAM_CALLS)},
        "catalogue_writer_candidate":{
            "catalogue_literal":paths["catalogue"],**words(CATALOGUE_WORDS),
            **adds(CATALOGUE_ADDS),**imports(CATALOGUE_CALLS)},
    }
    summary={k:report_checks(v) for k,v in groups.items()}
    inventory_available=False
    direct_to_catalogue=None
    direct_calls_count=None
    try:
        audit.window(elf,*WRITER)
        targets=[branch_target(elf,pc) for pc in range(*WRITER,4)]
        targets=[x for x in targets if x is not None]
        direct_to_catalogue=CATALOGUE[0] in targets
        direct_calls_count=len(targets)
        inventory_available=True
    except ValueError:
        pass
    return {"format":FORMAT,"diagnostic_only":True,
            "dynamic_relocation_status":meta["status"],
            "anchor_groups":summary,
            "focused_v2_gap_evidence":resolve_v2_gaps(elf,slots),
            "matched_anchor_count":sum(v["matched"] for v in summary.values()),
            "total_anchor_count":sum(v["checked"] for v in summary.values()),
            "runtime_specific_checkpoint_anchors_match":all(
                v["all_match"] for k,v in summary.items() if k!="catalogue_writer_candidate"),
            "runtime_catalogue_candidate_anchors_match":summary["catalogue_writer_candidate"]["all_match"],
            "common_writer_bounded_bl_scan_available":inventory_available,
            "common_writer_unconditional_bl_count":direct_calls_count,
            "common_writer_direct_bl_to_catalogue_candidate":direct_to_catalogue,
            "all_indirect_or_thumb_paths_resolved":False,
            "full_register_dataflow_verified":False,
            "runtime_reachability_verified":False,
            "runtime_writer_semantics_verified":False,
            "writer_isolation_verified":False,"persistence_verified":False,
            "firmware_map_write_authorized":False,"navigation_authorized":False,
            "binary_bytes_exported":False}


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

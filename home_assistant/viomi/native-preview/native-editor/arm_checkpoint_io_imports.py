#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline V6: resolve the shared checkpoint writer's actual ELF imports.

Reuse the SHA-pinned factory binary and existing relocation resolver.
Compare the known generic SLAM writer and distinct customer-map-list
writer. No runtime execution, file mutation, download or device/HA access.
Absence of a direct call does not exclude indirect effects.
"""
from __future__ import annotations

from collections import Counter
import json
import shutil
import struct
import subprocess

import arm_checkpoint_calls as audit
import arm_checkpoint_squashfs as source
import arm_everest_dynamic_imports as dynamic
import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import probe_stock_room_rpc as stock

FORMAT = "viomi-stock-checkpoint-io-import-audit-v6r1"
WRITER = (0x4e7be4, 0x4e7dac)
CATALOGUE = (0x252e18, 0x252ea0)
# All exact SLAM callsites independently decoded from V3.
KNOWN = {
    "stream_constructor": (0x4e7c38, 0x205cfc),
    "path_open_candidate": (0x4e7c94, 0x206d4c),
    "object_write_candidate": (0x4e7cb4, 0x20665c),
    "stream_close_candidate": (0x4e7cbc, 0x206e0c),
    "stream_cleanup": (0x4e7cdc, 0x205498),
    "object_cleanup": (0x4e7ce4, 0x206f68),
    "finished_path_build": (0x4e4408, 0x206080),
    "unfinished_path_build": (0x4e4518, 0x206080),
    "finished_path_assignment": (0x4e4468, 0x205bb8),
    "unfinished_path_assignment": (0x4e4574, 0x205bb8),
}
CATALOGUE_SITES = (0x252e3c, 0x252e58, 0x252e78, 0x252e80)
# Exact constructor and shared writer evidence; no guessing register offsets.
WORDS = {
    0x4e4224: 0xe584306c, 0x4e4228: 0xe5842084,
    0x4e4350: 0xe284506c, 0x4e4444: 0xe1a00005,
    0x4e4490: 0xe284b084, 0x4e4550: 0xe1a0000b,
    0x4e7c10: 0xe5944010, 0x4e7c90: 0xe28d0020,
    0x4e7cac: 0xe28d1fd2, 0x4e7cb0: 0xe28d0020,
    0x4e7cb8: 0xe28d0020, 0x4e7cf0: 0xe3a00001,
}


def require(ok, label):
    audit.need(ok, label)

CATALOGUE_OBJECT_ADD = 0x252e70


def add_immediate(word, *, rd, rn, offset):
    """Match unconditional A32 ADD Rd,Rn,#imm (no flags), including
    equivalent ARM rotated-immediate encodings. Not an instruction emulator."""
    if type(word) is not int or not 0 <= word <= 0xffffffff:
        return False
    if word & 0xfffff000 != (0xe2800000 | (rn << 16) | (rd << 12)):
        return False
    return relative._ror(word & 255, 2 * ((word >> 8) & 15)) == offset


def verify_anchors(elf):
    """Retain the 12 exact V3/V5 words and independently check the
    catalogue ADD's operation, operands, condition, flags and constant.
    On failure identify only the fixed factory address, never private data."""
    for pc, expected in WORDS.items():
        require(elf.is_executable_va(pc) and relative.u32(elf, pc) == expected,
                "previous_checkpoint_instruction_mismatch_" + format(pc, "08x"))
    pc = CATALOGUE_OBJECT_ADD
    word = relative.u32(elf, pc)
    require(elf.is_executable_va(pc) and
            add_immediate(word, rd=1, rn=4, offset=0x2c0),
            "catalogue_object_add_semantics_mismatch_00252e70")
    return {"exact_checkpoint_words_verified": len(WORDS),
            "catalogue_object_add_semantics_verified": True,
            "catalogue_object_add_site": hex(pc),
            "catalogue_object_add_word": hex(word),
            "catalogue_object_offset": 0x2c0}


def direct_call(elf, slots, pc, expected=None):
    word = relative.u32(elf, pc)
    require(word is not None and elf.is_executable_va(pc),
            "callsite_unmapped_" + format(pc, "08x"))
    decoded = calls.decode_a32_branch(word, pc)
    require(decoded is not None and decoded["kind"] == "BL" and
            elf.is_executable_va(decoded["destination"]),
            "callsite_not_direct_bl_" + format(pc, "08x"))
    target = decoded["destination"]
    require(expected is None or target == expected,
            "callsite_target_mismatch_" + format(pc, "08x"))
    result = dynamic.resolve(elf, target, slots)
    return {"site": hex(pc), "target": hex(target),
            "conditional": decoded["condition"] != 14,
            "relocation_bound_import": result["relocation_bound_import"],
            "classic_plt_shape": result["classic_plt_shape"]}


def interval_calls(elf, slots, start, end):
    """Report exact direct BL callsites, not inferred control flow."""
    audit.window(elf, start, end)
    rows = []
    for pc in range(start, end, 4):
        word = relative.u32(elf, pc)
        decoded = calls.decode_a32_branch(word, pc) if word is not None else None
        if decoded is not None and decoded["kind"] == "BL":
            if elf.is_executable_va(decoded["destination"]):
                rows.append(direct_call(elf, slots, pc))
    require(len(rows) <= 128, "interval_call_count_limit")
    imports = Counter(row["relocation_bound_import"] for row in rows
                      if row["relocation_bound_import"] is not None)
    local = [row for row in rows if row["relocation_bound_import"] is None]
    return {"start": hex(start), "end_exclusive": hex(end),
            "direct_bl_count": len(rows),
            "imports": dict(sorted(imports.items())),
            "unresolved_or_local_calls": local,
            "exact_function_bounds_verified": False,
            "runtime_reachability_verified": False}


def inspect(binary):
    require(audit.sha(binary) == audit.EXPECTED, "analysis_binary_sha256_mismatch")
    elf = audit.ELF32ARM(binary)
    anchors = verify_anchors(elf)
    metadata, slots = dynamic.import_slots(elf)
    require(metadata.get("status") == "parsed_dynamic_relocations" and slots,
            "dynamic_relocations_unqualified")
    selected = {k: direct_call(elf,slots,*edge) for k,edge in KNOWN.items()}
    catalogue = [direct_call(elf,slots,pc) for pc in CATALOGUE_SITES]
    writer = interval_calls(elf,slots,*WRITER)
    other = interval_calls(elf,slots,*CATALOGUE)
    return {"format": FORMAT, "outcome": "completed",
            "factory_binary_sha_verified": True,
            "verified_instruction_count": len(WORDS) + 1,
            "anchor_evidence": anchors,
            "dynamic_import_metadata": metadata,
            "selected_checkpoint_call_imports": selected,
            "selected_catalogue_call_imports": catalogue,
            "checkpoint_writer_direct_calls": writer,
            "catalogue_writer_direct_calls": other,
            "direct_checkpoint_to_catalogue_entry_observed":
                any(row["target"] == hex(CATALOGUE[0])
                    for row in writer["unresolved_or_local_calls"]),
            "direct_call_absence_does_not_exclude_indirect_effects": True,
            "runtime_write_order_verified": False,
            "checkpoint_lifecycle_verified": False,
            "writer_isolation_verified": False,
            "persistence_verified": False,
            "firmware_map_write_authorized": False,
            "navigation_authorized": False,
            "firmware_executed": False, "robot_commands": 0,
            "map_file_writes": 0, "ha_config_writes": 0}


def run():
    stage = "locate_unsquashfs"
    evidence = {"images_seen": 0, "images_with_elf_member": 0,
                "unreadable_images": 0, "unreadable_members": 0,
                "nonmatching_sha256_members": 0, "pinned_sha256_members": 0,
                "image_inventory_unchanged": False}
    try:
        tool = shutil.which("unsquashfs")
        require(tool is not None, "unsquashfs_unavailable")
        stage = "offline_squashfs_source"
        binary, identities = source.acquire(stock.ROOT, tool, evidence)
        stage = "fixed_writer_import_resolution"
        result = inspect(binary)
        stage = "offline_source_recheck"
        require(source.inventory(stock.ROOT) == sorted(identities) and
                all(source.image_identity(p) == s for p,s in identities.items()),
                "offline_image_inventory_changed")
        result["source_evidence"] = evidence
        stage = "encode_report"
        encoded = json.dumps(result, separators=(",", ":"), allow_nan=False)
        require(len(encoded.encode()) <= audit.MAX_REPORT, "report_size")
        return 0, encoded
    except (OSError, ValueError, TypeError, KeyError, struct.error,
            RuntimeError, subprocess.SubprocessError) as error:
        return 2, json.dumps({
            "format": FORMAT, "outcome": "refused", "failed_stage": stage,
            "reason": error.reason if isinstance(error, audit.AuditRefusal)
                      else "stage_exception",
            "error_type": type(error).__name__, "source_evidence": evidence,
            "firmware_executed": False, "robot_commands": 0,
            "map_file_writes": 0, "ha_config_writes": 0,
            "firmware_map_write_authorized": False,
            "navigation_authorized": False,
        }, separators=(",", ":"), allow_nan=False)


def main():
    code, report = run()
    print(report)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Focused offline follow-up to the verified V3 checkpoint callsite audit.

Recheck the exact V3 binary pin and source identity; inspect only known
filename-reference and caller windows. The two paired read/write wrappers
use distinct object fields. This audit collects evidence for assigning
those fields and for understanding the caller conditions, not an installer.
No extraction, ELF execution, robot communication, HA API or map access.
"""
from __future__ import annotations

import json
import shutil
import struct
import subprocess

import arm_checkpoint_calls as audit
import arm_checkpoint_squashfs as source
import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls
import probe_stock_room_rpc as stock

FORMAT = "viomi-stock-checkpoint-field-binding-v1"
# Fixed sites from the successfully executed, SHA-qualified V3 report.
REFERENCES = {
    "finished_grid": (0x4e28e8, 0x4e43f8, 0x22795c),
    "unfinished_grid": (0x4e4508, 0x227dc4),
    "finished_resume": (0x227a48,),
    "unfinished_resume": (0x227cd8, 0x32c50c),
}
EDGES = (
    (0x23dd08, 0x4e76bc),
    (0x23de34, 0x4e7dac),
    (0x23e02c, 0x4e2a40),
    (0x4e7738, 0x4e6bb0),
    (0x4e7834, 0x4e6bb0),
    (0x4e7e28, 0x4e7be4),
    (0x4e7f24, 0x4e7be4),
)
# Directly disassembled V3 evidence: paired paths and identical r2 flag.
WORDS = {
    0x4e76c4: 0xe590506c, 0x4e76cc: 0xe5904070,
    0x4e77c0: 0xe5905084, 0x4e77c8: 0xe5904088,
    0x4e7db4: 0xe590506c, 0x4e7dbc: 0xe5904070,
    0x4e7eb0: 0xe5905084, 0x4e7eb8: 0xe5904088,
    0x4e7730: 0xe3a02001, 0x4e782c: 0xe3a02001,
    0x4e7e20: 0xe3a02001, 0x4e7f1c: 0xe3a02001,
}
WINDOWS = {
    "scheme_path_context": (0x4e2860, 0x4e2a40),
    "both_grid_path_contexts": (0x4e4380, 0x4e45e0),
    "global_grid_and_resume_path_context": (0x2278e0, 0x227e40),
    "unfinished_resume_context": (0x32c4c0, 0x32c600),
    "checkpoint_caller_context": (0x23dc80, 0x23e0c0),
}


def require(ok, label):
    audit.need(ok, label)


def matching_pair(elf, pc, addresses):
    """Reverify the same bounded MOVW/MOVT candidate as V3."""
    word = relative.u32(elf, pc)
    require(word is not None and word >> 28 == 14, "reference_low_word")
    low = relative.a32_mov_half(word)
    require(low is not None and not low[0], "reference_low_half")
    for step in range(1, 6):
        follow = relative.u32(elf, pc + step * 4)
        if follow is None:
            break
        high = relative.a32_mov_half(follow)
        if high is not None and high[1] == low[1]:
            require(high[0] and follow >> 28 == 14, "reference_high_half")
            address = (high[2] << 16) | low[2]
            require(address in addresses, "reference_literal_mismatch")
            return {"low_site": hex(pc), "high_site": hex(pc + step*4),
                    "register": low[1], "literal_address": hex(address)}
    raise audit.AuditRefusal("reference_pair_missing")


def verified_edges(elf, edges=EDGES):
    out = []
    for pc, dest in edges:
        word = relative.u32(elf, pc)
        b = calls.decode_a32_branch(word, pc)
        require(elf.is_executable_va(pc) and elf.is_executable_va(dest) and
                b is not None and b["kind"] == "BL" and
                b["condition"] == 14 and b["destination"] == dest,
                "previous_direct_edge_mismatch")
        out.append({"site": hex(pc), "target": hex(dest)})
    return out


def inspect(binary):
    require(audit.sha(binary) == audit.EXPECTED, "analysis_binary_sha256_mismatch")
    elf = audit.ELF32ARM(binary)
    literals, _ = audit.literal_targets(elf)
    references = {}
    for category, sites in REFERENCES.items():
        references[category] = [matching_pair(elf, pc, set(literals[category]))
                                 for pc in sites]
    edges = verified_edges(elf)
    require(all(relative.u32(elf, pc) == word for pc, word in WORDS.items()),
            "previous_wrapper_instruction_mismatch")
    windows = {label: audit.window(elf, *bounds) for label, bounds in WINDOWS.items()}
    return {"format": FORMAT, "outcome": "completed",
            "factory_binary_sha_verified": True,
            "verified_reference_pairs": references,
            "verified_direct_calls": edges,
            "verified_wrapper_instruction_count": len(WORDS),
            "candidate_windows": windows,
            "path_field_binding_verified": False,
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
        stage = "fixed_reference_and_caller_windows"
        result = inspect(binary)
        stage = "offline_source_recheck"
        require(source.inventory(stock.ROOT) == sorted(identities) and
                all(source.image_identity(p) == s for p, s in identities.items()),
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

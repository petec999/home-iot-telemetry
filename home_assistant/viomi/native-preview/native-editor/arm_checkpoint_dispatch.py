#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline V5: qualify the path constructor and separate dispatcher cases.

Only read the previously verified factory ELF from the saved SquashFS.
All requested addresses derive from the V3/V4 evidence. No live robot
access, commands, firmware execution, download, map or HA config writes.
"""
from __future__ import annotations

import json
import shutil
import struct
import subprocess

import arm_checkpoint_calls as audit
import arm_checkpoint_squashfs as source
import arm_checkpoint_field_binding as previous
import arm_relative_room_xrefs as relative
import probe_stock_room_rpc as stock

FORMAT = "viomi-stock-checkpoint-dispatch-evidence-v5"
# Confirm exact instruction words before interpreting the log candidates.
WORD_CHECKS = {
    0x4e4444: 0xe1a00005, 0x4e4468: 0xebf485d2,
    0x4e4490: 0xe284b084, 0x4e4550: 0xe1a0000b,
    0x4e4574: 0xebf4858f,
    0x23dce8: 0xe3530024, 0x23dcec: 0x1a0000d2,
    0x23dcdc: 0xe3530025, 0x23dce0: 0x0a00004d,
    0x23dd10: 0xe353003e, 0x23dd14: 0x0a000038,
    0x23dd18: 0xba0000b5,
}
EDGES = previous.EDGES + (
    (0x23de14, 0x4e7ea8),
    (0x23e00c, 0x4e77b8),
    (0x23ddf4, 0x4e285c),
    (0x23e090, 0x4e26f8),
    (0x4e4408, 0x206080),
    (0x4e4518, 0x206080),
    (0x4e4468, 0x205bb8),
    (0x4e4574, 0x205bb8),
)
# Known MOVW/MOVT addresses for the dispatcher's static diagnostic strings.
# These are compiler literals, not live logs or user/device identifiers.
LOGS = {
    "first_load_case": (0x23dcf0, 0x9090d0),
    "first_save_case": (0x23de1c, 0x909100),
    "second_load_case": (0x23dff4, 0x909130),
    "second_save_case": (0x23ddfc, 0x909164),
    "scheme_path_case": (0x23e018, 0x909274),
    "separate_finished_path_case": (0x23dde0, 0x909240),
}
WINDOWS = {
    "constructor_prefix": (0x4e3e00, 0x4e4380),
    "constructor_remaining_branches": (0x4e45e0, 0x4e47ac),
    "dispatcher_prefix": (0x23da80, 0x23dc80),
    "dispatcher_tail": (0x23e0c0, 0x23e160),
}
MAX_LOG = 192


def require(ok, label):
    audit.need(ok, label)


def fixed_cstring(elf, address):
    owners = [s for s in elf.segments if
              s.address <= address < s.address+s.length]
    require(len(owners) == 1, "log_literal_mapping")
    s = owners[0]
    offset = s.offset + address-s.address
    raw = elf.raw[offset:min(s.offset+s.length, offset+MAX_LOG+1)]
    end = raw.find(b"\0")
    require(0 < end <= MAX_LOG, "log_literal_termination")
    data = raw[:end]
    require(all(b in (9,10,13) or 32 <= b <= 126 for b in data),
            "log_literal_encoding")
    return data.decode("ascii")


def inspect(binary):
    require(audit.sha(binary) == audit.EXPECTED, "analysis_binary_sha256_mismatch")
    elf = audit.ELF32ARM(binary)
    require(all(relative.u32(elf, pc) == word for pc, word in
                {**previous.WORDS, **WORD_CHECKS}.items()),
            "previous_checkpoint_instruction_mismatch")
    edges = previous.verified_edges(elf, EDGES)
    logs = {}
    for label, (pc, address) in LOGS.items():
        pair = previous.matching_pair(elf, pc, {address})
        require(pair["register"] == 2, "diagnostic_register_mismatch")
        logs[label] = {"reference": pair, "factory_literal": fixed_cstring(elf, address)}
    return {"format": FORMAT, "outcome": "completed",
            "factory_binary_sha_verified": True,
            "verified_instruction_count": len(previous.WORDS)+len(WORD_CHECKS),
            "verified_direct_calls": edges,
            "verified_factory_diagnostic_literals": logs,
            "candidate_windows": {k: audit.window(elf,*v) for k,v in WINDOWS.items()},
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
        stage = "fixed_dispatch_and_constructor"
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

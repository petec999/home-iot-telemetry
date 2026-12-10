#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read stock checkpoint evidence from the established offline SquashFS source.

The historical ZIP assumed by V1/V2 is absent. Use the same fixed image
inventory and unsquashfs -ls/-cat mechanism as the prior stock-room audits.
Do not download firmware, extract to disk, read robot maps, execute firmware,
access a robot, or alter HA. The existing binary SHA pin remains mandatory;
a different binary is a refusal, not authority to change the pin.
"""
from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
import shutil
import stat
import struct
import subprocess
import time

import arm_checkpoint_calls as audit
import probe_stock_room_rpc as stock

FORMAT = "viomi-stock-checkpoint-squashfs-audit-v3"
MAX_LISTING = 10 * 1024 * 1024
TOTAL_READ_SECONDS = 120
ROLE = "everest-server"


def need(ok, reason):
    audit.need(ok, reason)


def image_identity(path):
    s = path.lstat()
    need(stat.S_ISREG(s.st_mode), "image_not_regular")
    return (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size,
            s.st_mtime_ns, s.st_ctime_ns)


def inventory(root):
    need(root.is_dir() and not root.is_symlink(), "offline_root_missing_or_unqualified")
    images = sorted(root.glob("offline-analysis-*/image-*.bin"))
    need(0 < len(images) <= stock.MAX_IMAGES, "offline_image_inventory_unqualified")
    for image in images:
        stock._regular(image, root)
    return images


def listed_roles(raw):
    need(type(raw) is bytes and len(raw) <= MAX_LISTING, "listing_size")
    paths = []
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line.startswith("squashfs-root/"):
            continue
        name = line[len("squashfs-root/"):].strip()
        if name.rsplit("/", 1)[-1] != ROLE:
            continue
        parts = name.split("/")
        need(stock.PARTS.fullmatch(name) is not None
             and not name.startswith(("/", "-"))
             and all(part not in ("", ".", "..") for part in parts)
             and not PurePosixPath(name).is_absolute(), "unqualified_elf_member_path")
        paths.append(name)
    need(len(paths) <= 1, "ambiguous_elf_member")
    return paths


def acquire(root, tool, evidence, *, runner=subprocess.run, clock=time.monotonic):
    images = inventory(root)
    evidence["images_seen"] = len(images)
    identities = {p: image_identity(p) for p in images}
    deadline = clock() + TOTAL_READ_SECONDS
    matched = None

    def invoke(args):
        remaining = deadline - clock()
        need(remaining > 0, "offline_read_deadline")
        return runner([tool, "-processors", "1", *args],
                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                      timeout=min(remaining, 30), check=False)

    for image in images:
        result = invoke(["-ls", str(image)])
        if result.returncode:
            evidence["unreadable_images"] += 1
            continue
        paths = listed_roles(result.stdout)
        if not paths:
            continue
        evidence["images_with_elf_member"] += 1
        result = invoke(["-cat", str(image), paths[0]])
        if result.returncode:
            evidence["unreadable_members"] += 1
            continue
        raw = result.stdout
        need(type(raw) is bytes and 52 <= len(raw) <= stock.MAX_ELF,
             "elf_member_size")
        if audit.sha(raw) != audit.EXPECTED:
            evidence["nonmatching_sha256_members"] += 1
            continue
        evidence["pinned_sha256_members"] += 1
        if matched is None:
            matched = raw
        else:
            need(matched == raw, "conflicting_pinned_binary_bytes")
    need(inventory(root) == images and
         all(image_identity(p) == identities[p] for p in images),
         "offline_image_inventory_changed")
    evidence["image_inventory_unchanged"] = True
    need(evidence["unreadable_images"] == evidence["unreadable_members"] == 0,
         "incomplete_offline_image_inspection")
    need(matched is not None, "no_member_matches_existing_sha256_pin")
    return matched, identities


def run():
    stage = "locate_unsquashfs"
    evidence = {"images_seen": 0, "images_with_elf_member": 0,
                "unreadable_images": 0, "unreadable_members": 0,
                "nonmatching_sha256_members": 0, "pinned_sha256_members": 0,
                "image_inventory_unchanged": False}
    try:
        tool = shutil.which("unsquashfs")
        need(tool is not None, "unsquashfs_unavailable")
        stage = "offline_squashfs_source"
        binary, identities = acquire(stock.ROOT, tool, evidence)
        stage = "parse_elf_and_scan"
        result = audit.analyze(binary)
        stage = "offline_source_recheck"
        need(inventory(stock.ROOT) == sorted(identities) and
             all(image_identity(p) == s for p, s in identities.items()),
             "offline_image_inventory_changed")
        result["format"] = FORMAT
        result["source_kind"] = "previously_saved_stock_squashfs"
        result["source_evidence"] = evidence
        stage = "encode_report"
        return 0, audit.bounded_report(result)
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
    code, result = run()
    print(result)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

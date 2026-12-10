#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only fresh capture vs both owner-pinned native archives.

No robot-control RPC, native-file writes, archive publication or configuration
changes. A stable capture is not physical-floor or write authorization.
The existing reviewed capture wrapper provides the authenticated SSH reader.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
from pathlib import Path
import re
import stat
import sys
import tempfile

import compare_current_saved_floor as existing

ROOT = "mnt/UDISK/"
MEMBER = re.compile(
    r"mnt/UDISK/(?:log/(?:carto_slam\.data|unfinished_carto_slam\.data|"
    r"resume_data\.info|unfinished_data\.info|customer_map_list_path\.plan|"
    r"scheme_data\.info[1-9][0-9]{0,9})|config/memory_map_specail\.ini)\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
LABELS = ("parter", "pietro")
LIMIT = 18 * 1024 * 1024


def need(ok):
    if not ok:
        raise ValueError("Unqualified fresh native capture")


def verified_members(manifest, files):
    """Check exact member inventory and digests before prefix normalization."""
    need(type(manifest) is dict and
         manifest.get("format") == "viomi-native-readonly-evidence-v1" and
         type(manifest.get("matching_read_passes")) is int and
         manifest["matching_read_passes"] == 2 and
         manifest.get("remote_write_requested") is False and
         type(files) is dict and 1 <= len(files) <= 32)
    entries = manifest.get("files")
    need(type(entries) is dict and set(entries) == set(files))
    total = 0
    for name, value in files.items():
        need(type(name) is str and MEMBER.fullmatch(name) and
             type(value) is bytes and len(value) <= 4 * 1024 * 1024)
        total += len(value)
        need(total <= LIMIT)
        row = entries[name]
        need(type(row) is dict and type(row.get("bytes")) is int and
             row["bytes"] == len(value) and
             row.get("sha256") == existing.sha(value))
    return {k[len(ROOT):]: v for k, v in files.items()}


def relation(observed, archived):
    """Only aggregate member counts; no names, IDs, hashes or map bytes."""
    common = set(observed) & set(archived)
    differing = sum(observed[k] != archived[k] for k in common)
    return {
        "exact_all_member_match": observed == archived,
        "missing_member_count": len(set(archived) - set(observed)),
        "additional_member_count": len(set(observed) - set(archived)),
        "different_common_member_count": differing,
        "catalogue_byte_identical": (
            "log/customer_map_list_path.plan" in common and
            observed["log/customer_map_list_path.plan"] ==
            archived["log/customer_map_list_path.plan"]),
    }


def pairs(items):
    result = {}
    for k, v in items:
        need(k not in result)
        result[k] = v
    return result


def read_fixed(path, limit, private=False):
    """Read only known paths, accept the documented /config root alias."""
    path = Path(path)
    config = Path("/config").resolve(strict=True)
    relative = path.relative_to("/config")
    expected = config / relative
    need(expected.resolve(strict=True) == expected)
    import os
    fd = os.open(expected, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK |
                 getattr(os, "O_CLOEXEC", 0))
    with os.fdopen(fd, "rb") as stream:
        s = os.fstat(stream.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and
             0 < s.st_size <= limit and
             (not private or stat.S_IMODE(s.st_mode) & 0o077 == 0))
        raw = stream.read(s.st_size + 1)
        identity = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode)
        need(len(raw) == s.st_size and identity(s) == identity(os.fstat(stream.fileno())) ==
             identity(expected.lstat()))
        return raw, identity(s)


def pins(raw):
    obj = json.loads(raw, object_pairs_hook=pairs,
                     parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    need(type(obj) is dict and set(obj) == {"format", "sources"} and
         obj["format"] == "viomi-native-rename-source-pins-v1" and
         type(obj["sources"]) is dict and set(obj["sources"]) == set(LABELS))
    for row in obj["sources"].values():
        need(type(row) is dict and set(row) == {"archive_sha256", "workspace_png_sha256"}
             and all(type(v) is str and SHA.fullmatch(v) for v in row.values()))
    return obj["sources"]


def main():
    existing.safe_code(existing.WRAPPER, existing.EXPECTED_CAPTURES, 250000)
    existing.safe_code(existing.CONTROL, existing.EXPECTED_CONTROL, 60000)
    floors = existing.FLOORS
    need(floors.is_dir() and not floors.is_symlink() and
         not (floors / "pending.json").exists())
    wrapper = existing.load(existing.WRAPPER, "fresh_baseline_capture")
    control = existing.load(existing.CONTROL, "fresh_baseline_control")
    pin_path = existing.BASE / "native-rename-source-pins-v1.json"
    with contextlib.redirect_stdout(sys.stderr), tempfile.TemporaryDirectory(prefix="viomi-fresh-baseline-") as tmp:
        reader = wrapper.load_modules(Path(tmp))
        # Open the existing lock without creating a new file.
        with (floors / "lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            need(not (floors / "pending.json").exists())
            pin_read = read_fixed(pin_path, 4096, private=True)
            trusted = pins(pin_read[0])
            saved_raw = {}
            saved = {}
            for label in LABELS:
                path = floors / (label + ".zip")
                saved_raw[label] = read_fixed(path, 10 * 1024 * 1024)
                need(existing.sha(saved_raw[label][0]) == trusted[label]["archive_sha256"])
                manifest, files = control.read_saved(reader, floors, label)
                saved[label] = verified_members(manifest, files)
                need(read_fixed(path, 10 * 1024 * 1024) == saved_raw[label])
            wrapper.docked()
            manifest, files = reader.c.collect(wrapper.ssh_transport(reader), "parter")
            wrapper.docked()
            need(manifest.get("transport") == "authorized-ssh")
            observed = verified_members(manifest, files)
            evidence = existing.finished_candidate_evidence(manifest, files, existing.status(manifest))
            comparisons = {label: relation(observed, saved[label]) for label in LABELS}
            need(read_fixed(pin_path, 4096, private=True) == pin_read and
                 all(read_fixed(floors / (label + ".zip"), 10 * 1024 * 1024) ==
                     saved_raw[label] for label in LABELS) and
                 not (floors / "pending.json").exists())
    print(json.dumps({
        "format": "viomi-fresh-native-baseline-audit-v1",
        "stable_two_pass_capture": True,
        "owner_pinned_archives_unchanged": True,
        "capture_member_count": len(observed),
        "finished_candidate_evidence_qualified": evidence["finished_candidate_evidence_qualified"],
        "unfinished_pair_state": evidence["unfinished_pair_state"],
        "inventory_consistent": evidence["inventory_consistent"],
        "comparisons": comparisons,
        "unique_exact_archive_match": sum(v["exact_all_member_match"] for v in comparisons.values()) == 1,
        "physical_floor_verified": False,
        "firmware_map_write_authorized": False,
        "persistence_verified": False,
        "navigation_authorized": False,
        "robot_commands": 0,
        "robot_file_writes": 0,
        "ha_config_writes": 0,
    }, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, TypeError, KeyError):
        raise SystemExit("ERROR: fresh baseline audit refused; no native write") from None

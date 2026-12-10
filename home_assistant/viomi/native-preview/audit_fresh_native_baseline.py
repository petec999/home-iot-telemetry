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
import struct
import sys
import tempfile

import compare_current_saved_floor as existing
import audit_scheme_grid_consistency as grid_audit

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



# Fixed categories, never emit native filenames with map IDs.
CATEGORIES = ("catalogue", "finished_slam", "finished_resume", "unfinished_slam",
              "unfinished_resume", "scheme", "config_marker")
FIXED = {
    "log/customer_map_list_path.plan": "catalogue",
    "log/carto_slam.data": "finished_slam",
    "log/resume_data.info": "finished_resume",
    "log/unfinished_carto_slam.data": "unfinished_slam",
    "log/unfinished_data.info": "unfinished_resume",
    "config/memory_map_specail.ini": "config_marker",
}
SCHEME = re.compile(r"log/scheme_data\.info[1-9][0-9]{0,9}\Z")


def member_category(name):
    if name in FIXED:
        return FIXED[name]
    need(SCHEME.fullmatch(name) is not None)
    return "scheme"


def member_changes(observed, archived):
    out = {k: {"equal": 0, "changed": 0, "additional": 0, "missing": 0}
           for k in CATEGORIES}
    for key in set(observed) | set(archived):
        row = out[member_category(key)]
        state = ("missing" if key not in observed else
                 "additional" if key not in archived else
                 "equal" if observed[key] == archived[key] else "changed")
        row[state] += 1
    return out


def qualification_details(manifest, files):
    """Explain every condition in the existing observational gate.

    Cross-check against the unmodified reference gate; refuse inconsistency.
    Do not export arbitrary decoder values, flags, map IDs or hashes.
    """
    st = existing.status(manifest)
    ev = existing.finished_candidate_evidence(manifest, files, st)
    mid = st["finished_map_id"]
    digest = st["finished_grid_sha256"]
    checks = {
        "valid_native_map_id": type(mid) is int and 0 < mid <= 0xffffffff,
        "finished_members_present": ev["finished_files_present"] is True,
        "unfinished_pair_not_partial": ev["unfinished_pair_state"] != "partial_pair",
        "no_unexpected_log_members": ev["unexpected_log_files_count"] == 0,
        "inventory_consistent": ev["inventory_consistent"] is True,
        "decoder_candidate_parsed": st["decoder"] == "candidate_parsed",
        "expected_storage_root": st["chosen_root"] == "mnt/UDISK",
        "scheme_matches_finished_grid": st["scheme_matches_finished_grid"] is True,
        "simulation_eligible": st["simulation_eligible"] is True,
        "no_simulation_review_flags": st["simulation_review_flags_count"] == 0,
        "finished_grid_digest_valid": type(digest) is str and SHA.fullmatch(digest) is not None,
    }
    # The reference gate's scheme-presence condition already implies a valid ID.
    need(all(checks.values()) == ev["finished_candidate_evidence_qualified"])
    count = st["simulation_review_flags_count"]
    return {
        "checks": checks,
        "failed_checks": [k for k, v in checks.items() if not v],
        "review_flag_count": count if type(count) is int and 0 <= count <= 10000 else None,
        "all_reference_conditions_pass": all(checks.values()),
    }


def unique_scheme(files):
    keys = [k for k in files if SCHEME.fullmatch(k)]
    return files[keys[0]] if len(keys) == 1 else None


def parse_grid(raw, scheme=False):
    if raw is None:
        return None
    try:
        return grid_audit.grid_prefix(raw, scheme=scheme)
    except (ValueError, TypeError, struct.error):
        return None


def grid_delta(a, b):
    """Aggregate prefix-only evidence. Never publish raster, frame or transitions."""
    if a is None or b is None:
        return {"comparable": False, "reason": "missing_or_unparsed_prefix"}
    if (a["size"], a["metric_frame"]) != (b["size"], b["metric_frame"]):
        return {"comparable": False, "reason": "different_metric_frame"}
    x, y = a["cells"], b["cells"]
    need(len(x) == len(y) and len(x) > 0)
    changed = sum(u != v for u, v in zip(x, y))
    return {"comparable": True, "same_metric_frame": True,
            "same_cells": changed == 0, "changed_cells": changed,
            "cell_count": len(x), "changed_fraction": round(changed / len(x), 6)}


def grid_evidence(observed, archived):
    o_scheme = unique_scheme(observed)
    a_scheme = unique_scheme(archived)
    of = parse_grid(observed.get("log/carto_slam.data"))
    ou = parse_grid(observed.get("log/unfinished_carto_slam.data"))
    os = parse_grid(o_scheme, scheme=True)
    af = parse_grid(archived.get("log/carto_slam.data"))
    ass = parse_grid(a_scheme, scheme=True)
    if os is not None and ass is not None:
        sections = grid_audit.compare_scheme_sections(o_scheme, a_scheme)
    else:
        sections = {"comparable": False, "reason": "missing_or_unparsed_prefix"}
    return {
        "current_finished_vs_archive_finished": grid_delta(of, af),
        "current_unfinished_vs_archive_finished": grid_delta(ou, af),
        "current_scheme_vs_archive_scheme": grid_delta(os, ass),
        "current_scheme_vs_current_finished": grid_delta(os, of),
        "current_scheme_vs_current_unfinished": grid_delta(os, ou),
        "current_finished_vs_current_unfinished": grid_delta(of, ou),
        "scheme_file_sections": sections,
        "unique_scheme_selection_is_not_identity_proof": True,
        "prefix_only_not_full_scheme_validation": True,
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


def main(section_compare=None, *, capture_inspector=None, fresh_docked=False):
    need(section_compare is None or capture_inspector is None)
    need(capture_inspector is None or fresh_docked is True)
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
            saved_evidence = {}
            for label in LABELS:
                path = floors / (label + ".zip")
                saved_raw[label] = read_fixed(path, 10 * 1024 * 1024)
                need(existing.sha(saved_raw[label][0]) == trusted[label]["archive_sha256"])
                manifest, files = control.read_saved(reader, floors, label)
                saved[label] = verified_members(manifest, files)
                saved_evidence[label] = (manifest, files)
                need(read_fixed(path, 10 * 1024 * 1024) == saved_raw[label])
            if fresh_docked:
                control.docked(wrapper)
            wrapper.docked()
            manifest, files = reader.c.collect(wrapper.ssh_transport(reader), "parter")
            if fresh_docked:
                control.docked(wrapper)
            wrapper.docked()
            need(manifest.get("transport") == "authorized-ssh")
            observed = verified_members(manifest, files)
            evidence = existing.finished_candidate_evidence(manifest, files, existing.status(manifest))
            details = qualification_details(manifest, files)
            inspected = None
            if capture_inspector is not None:
                inspected = capture_inspector(manifest, files, saved_evidence)
                need(type(inspected) is dict)
            comparisons = {label: {
                **relation(observed, saved[label]),
                "member_changes": member_changes(observed, saved[label]),
                "grid_evidence": grid_evidence(observed, saved[label]),
            } for label in LABELS}
            if section_compare is not None:
                for label in LABELS:
                    comparisons[label]["full_scheme_evidence"] = section_compare(
                        observed, saved[label])
            need(read_fixed(pin_path, 4096, private=True) == pin_read and
                 all(read_fixed(floors / (label + ".zip"), 10 * 1024 * 1024) ==
                     saved_raw[label] for label in LABELS) and
                 not (floors / "pending.json").exists())
    if capture_inspector is not None:
        print(json.dumps(inspected, allow_nan=False))
        return
    print(json.dumps({
        "format": ("viomi-fresh-native-baseline-audit-v3" if section_compare is not None
                   else "viomi-fresh-native-baseline-audit-v2"),
        "stable_two_pass_capture": True,
        "owner_pinned_archives_unchanged": True,
        "capture_member_count": len(observed),
        "finished_candidate_evidence_qualified": evidence["finished_candidate_evidence_qualified"],
        "unfinished_pair_state": evidence["unfinished_pair_state"],
        "inventory_consistent": evidence["inventory_consistent"],
        "qualification_details": details,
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

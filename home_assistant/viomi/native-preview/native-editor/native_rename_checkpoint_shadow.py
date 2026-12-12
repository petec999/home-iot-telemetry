#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Diagnostic shadow comparison on stored native snapshots only.

Reuses the original strict archive rename guard; never alters its policy.
A successful *in-memory* catalogue-only delta with divergent checkpoints
is NOT a qualified live edit, candidate installer, recovery journal, or
permission to move. The existing strict guard must still reject the
incoherent snapshot. No device or network access, no private byte output.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import zipfile

import customer_map_codec as customers
import native_map_catalogue as cat
import native_rename_preflight as preflight
import native_rename_guard as guard
import native_scheme_container as schemes
import native_room_binding as binding

FORMAT = "viomi-stored-checkpoint-rename-shadow-v1"
ROOT = Path("/config/viomi-map-manager")
FLOORS = ROOT / "floor-control"
EVIDENCE = ROOT / "evidence"
PINS = ROOT / "native-rename-source-pins-v1.json"
LABELS = ("parter", "pietro")
STAMP = re.compile(r"candidate-\d{8}T\d{12}Z-native\.zip\Z")
SHA = re.compile(r"[a-f0-9]{64}\Z")
FINISHED = frozenset((cat.SLAM, "log/resume_data.info"))
UNFINISHED = frozenset(("log/unfinished_carto_slam.data", "log/unfinished_data.info"))
MARKER = "config/memory_map_specail.ini"
GRID_ISSUE = "active_scheme_slam_grid_mismatch"
MAX_CELLS = 2_000_000


def need(ok):
    if not ok:
        raise ValueError("Unqualified stored shadow evidence")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def snapshot(files, mrpt):
    """Recognize only complete single-map inventories; preserve opaque files."""
    files = dict(cat.select(files))
    obj = customers.verified_roundtrip(files[cat.NAME])
    need(len(obj.maps) == 1 and obj.current == obj.maps[0] and obj.current.map_id > 0)
    key = "log/scheme_data.info" + str(obj.current.map_id)
    required = {cat.NAME, key} | FINISHED
    allowed = required | UNFINISHED | {MARKER}
    need(required <= files.keys() <= allowed)
    need(not (UNFINISHED & files.keys()) or UNFINISHED <= files.keys())
    need(bool(files["log/resume_data.info"]))
    if UNFINISHED <= files.keys():
        need(bool(files["log/unfinished_data.info"]))
    scheme = schemes.verified_roundtrip(files[key], mrpt)
    return files, obj, key, scheme


def grid(raw, mrpt):
    parsed, cells = mrpt.grid_cells(raw)
    need(parsed.get("complete_grid_object_validated") is True
         and type(cells) is bytes and 0 < len(cells) <= MAX_CELLS
         and len(cells) == parsed["width"] * parsed["height"])
    return (parsed["width"], parsed["height"],
            tuple(parsed["bounds_and_resolution_raw"])), cells


def grid_difference(reference, current):
    need(reference[0] == current[0] and len(reference[1]) == len(current[1]))
    return sum(a != b for a,b in zip(reference[1], current[1]))


def exact_static_scheme(reference, current, mrpt):
    # Roundtrip the entire serialized grammar, not float-value equality.
    # Only the two separately observed pose spans are normalized here.
    return schemes.encode(replace(current, first_pose=reference.first_pose,
                                  second_pose=reference.second_pose)) == schemes.encode(reference)


def association(reference, observed, mrpt):
    r, ro, rk, rs = snapshot(reference,mrpt)
    o, oo, ok, oscheme = snapshot(observed,mrpt)
    return (rk == ok and r[cat.NAME] == o[cat.NAME]
            and (MARKER in r) == (MARKER in o)
            and r.get(MARKER) == o.get(MARKER)
            and exact_static_scheme(rs,oscheme,mrpt))


def row_for(files, mrpt, mid):
    report = cat.decoded_catalogue(files,mrpt)
    rows = report["maps"]
    need(len(rows) == 1 and rows[0]["map_id"] == mid
         and rows[0]["full_native_scheme_decoded"] is True)
    return rows[0]


def trials(reference, observed, mrpt):
    """A complete in-memory experiment; no candidate bytes are returned.

    Only use a byte-exact archive catalogue and non-pose scheme match.
    Preserve the observed checkpoint bytes, not historical replacements.
    The original guard is called on both the coherent reference and the
    hypothetical observed delta; the latter must still fail closed if the
    existing strict checkpoint condition is false.
    """
    r, ro, rk, rs = snapshot(reference,mrpt)
    o, oo, ok, oscheme = snapshot(observed,mrpt)
    need(association(r,o,mrpt))
    original = dict(o)
    mid = ro.current.map_id
    refrow = row_for(r,mrpt,mid)
    live_row = row_for(o,mrpt,mid)
    need(refrow["status"] == "qualified_read_only" and not refrow["issues"])
    sg = grid(oscheme.grid_raw,mrpt)
    need(grid_difference(sg,grid(r[cat.SLAM],mrpt)) == 0)
    changed = grid_difference(sg,grid(o[cat.SLAM],mrpt))
    issues = [GRID_ISSUE] if changed else []
    need(live_row["issues"] == issues and
         live_row["status"] == ("unqualified_read_only" if changed else "qualified_read_only"))
    unfinished = UNFINISHED <= o.keys()
    unfinished_changed = (grid_difference(sg,grid(o["log/unfinished_carto_slam.data"],mrpt))
                          if unfinished else None)
    a = binding.match(oo.current,oscheme,mrpt)
    need(a.cleaning_plan_rooms_reference_known_ids and 0 < len(a.records) <= 64)
    need(len(ro.current.rooms) == len(a.records))
    checked = 0
    strict_accepts = 0
    strict_refusals = 0
    mirror_updates = 0
    for room in ro.current.rooms:
        label = "Offline shadow test"
        if room.name_bytes == label.encode():
            label = "Offline shadow alternate"
        raw_name = guard.name_bytes(label)
        for mirror in (False, True):
            replacement = customers.encode(
                preflight._candidate(ro,ro.current,room,raw_name,mirror))
            args = dict(target_map_id=mid,room_id=room.field_4,requested_name=label)
            archive_after = {**r,cat.NAME:replacement}
            verified = guard.verify(r,archive_after,mrpt,
                expected_source_identity=refrow["source_identity_sha256"],**args)
            need(verified["only_target_room_name_changed"] is True and
                 verified["all_non_catalogue_files_byte_identical"] is True and
                 verified["firmware_map_write_authorized"] is False)
            shadow = {**o,cat.NAME:replacement}
            need(set(shadow) == set(o)
                 and {k for k in o if o[k] != shadow[k]} == {cat.NAME}
                 and {**shadow,cat.NAME:o[cat.NAME]} == o)
            # Recheck the real observed scheme's room/area correspondence
            # and the full independent catalogue decoder after the delta.
            after = customers.verified_roundtrip(shadow[cat.NAME])
            need(after.current == after.maps[0])
            need(binding.match(after.current,oscheme,mrpt) == a)
            postrow = row_for(shadow,mrpt,mid)
            need(postrow["issues"] == live_row["issues"] and
                 postrow["status"] == live_row["status"])
            try:
                strict = guard.verify(o,shadow,mrpt,
                    expected_source_identity=live_row["source_identity_sha256"],**args)
            except ValueError:
                # A known existing checkpoint mismatch must remain blocked.
                need(bool(changed))
                strict_refusals += 1
            else:
                need(not changed and strict["only_target_room_name_changed"] is True
                     and strict["firmware_map_write_authorized"] is False
                     and strict["navigation_authorized"] is False)
                strict_accepts += 1
            mirror_updates += verified["exact_mirror_name_updates"]
            checked += 1
    need(checked == 2*len(a.records) and checked == strict_accepts+strict_refusals
         and o == original and dict(observed) == original)
    return {"room_count": len(a.records), "hypothetical_catalogue_only_trials": checked,
            "all_non_catalogue_bytes_preserved_in_shadow": True,
            "original_catalogue_restoration_simulated_in_memory": True,
            "observed_room_area_binding_preserved": True,
            "strict_reference_trials_passed": checked,
            "strict_observed_snapshot_trials_passed": strict_accepts,
            "strict_observed_snapshot_trials_refused": strict_refusals,
            "exact_plan_name_mirror_updates": mirror_updates,
            "scheme_vs_finished_changed_cells": changed,
            "scheme_vs_unfinished_changed_cells": unfinished_changed,
            "unfinished_pair_present": unfinished,
            "checkpoint_coherence_unchanged": True,
            "strict_checkpoint_mismatch_preserved": bool(changed),
            "resume_semantics_or_pair_atomicity_verified": False,
            "stored_snapshot_is_live_capture": False,
            "diagnostic_only": True, "candidate_bytes_exported": False,
            "firmware_map_write_authorized": False, "navigation_authorized": False,
            "persistence_verified": False, "writer_isolation_verified": False}


def fixed_file(path, limit, private=False):
    """Only fixed caller-selected private paths, no writes or symlink traversal."""
    base = Path("/config").resolve(strict=True)
    actual = base / path.relative_to("/config")
    need(actual.resolve(strict=True) == actual)
    fd = os.open(actual,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK |
                 getattr(os,"O_CLOEXEC",0))
    with os.fdopen(fd,"rb") as stream:
        s = os.fstat(stream.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and
             0 < s.st_size <= limit and
             (not private or stat.S_IMODE(s.st_mode) & 0o077 == 0))
        identity = lambda st: (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode)
        raw = stream.read(s.st_size+1)
        need(len(raw) == s.st_size and identity(s) ==
             identity(os.fstat(stream.fileno())) == identity(actual.lstat()))
        return raw,identity(s)


def source_pins(raw):
    doc = json.loads(raw,object_pairs_hook=preflight._pairs,
                     parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    need(type(doc) is dict and set(doc) == {"format","sources"} and
         doc["format"] == "viomi-native-rename-source-pins-v1" and
         type(doc["sources"]) is dict and set(doc["sources"]) == set(LABELS))
    for row in doc["sources"].values():
        need(type(row) is dict and set(row) == {"archive_sha256","workspace_png_sha256"}
             and all(type(v) is str and SHA.fullmatch(v) for v in row.values()))
    return doc["sources"]


def stored_inventory():
    base = Path("/config").resolve(strict=True)
    for path in (FLOORS,EVIDENCE):
        actual = base / path.relative_to("/config")
        need(actual.is_dir() and actual.resolve(strict=True) == actual)
    paths = sorted(p for p in EVIDENCE.iterdir() if STAMP.fullmatch(p.name))
    need(0 < len(paths) <= 256)
    return paths


def run(mrpt):
    # Select the newest stored evidence, not the most favorable result.
    # Archive manifest integrity is not attestation of live device state.
    paths = stored_inventory()
    selected = paths[-1]
    pin_read = fixed_file(PINS,4096,private=True)
    pins = source_pins(pin_read[0])
    refs = {}
    raw_refs = {}
    keys = set()
    grids = set()
    for label in LABELS:
        path = FLOORS / (label+".zip")
        raw_refs[label] = fixed_file(path,preflight.MAX_ARCHIVE)
        need(sha(raw_refs[label][0]) == pins[label]["archive_sha256"])
        refs[label] = preflight.archive_files(raw_refs[label][0])
        _,obj,key,scheme = snapshot(refs[label],mrpt)
        need(key not in keys)
        keys.add(key)
        row = row_for(refs[label],mrpt,obj.current.map_id)
        need(row["status"] == "qualified_read_only" and not row["issues"])
        refgrid = grid(scheme.grid_raw,mrpt)
        need(grid_difference(refgrid,grid(refs[label][cat.SLAM],mrpt)) == 0)
        fingerprint = (refgrid[0], sha(refgrid[1]))
        need(fingerprint not in grids)
        grids.add(fingerprint)
        need(binding.match(obj.current,scheme,mrpt).cleaning_plan_rooms_reference_known_ids)
    need(len(keys)==len(grids)==2 and refs[LABELS[0]][cat.NAME] != refs[LABELS[1]][cat.NAME])
    observed_raw = fixed_file(selected,preflight.MAX_ARCHIVE)
    observed = preflight.archive_files(observed_raw[0])
    matches = [label for label in LABELS if association(refs[label],observed,mrpt)]
    need(len(matches)==1)
    result = trials(refs[matches[0]],observed,mrpt)
    need(stored_inventory()==paths and fixed_file(PINS,4096,private=True)==pin_read
         and all(fixed_file(FLOORS/(label+".zip"),preflight.MAX_ARCHIVE)==raw_refs[label]
                 for label in LABELS)
         and fixed_file(selected,preflight.MAX_ARCHIVE)==observed_raw)
    return {"outcome":"completed","source":"newest_previously_stored_double_read_zip",
            "owner_pinned_reference_count":2,"archive_candidate":matches[0],
            "archives_unchanged":True,**result}


def main():
    flags = {"format":FORMAT,"diagnostic_only":True,
             "candidate_bytes_exported":False,"writer_isolation_verified":False,
             "physical_floor_confirmed":False,"active_floor_confirmation":False,
             "firmware_map_write_authorized":False,"navigation_authorized":False,
             "restore_authorized":False,"room_cleaning_authorized":False,
             "persistence_verified":False,"robot_commands":0,"ssh_connections":0,
             "robot_file_writes":0,"ha_config_writes":0}
    try:
        import native_mrpt
        result = run(native_mrpt)
        code = 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,
            OverflowError,UnicodeError,struct.error,zipfile.BadZipFile,ImportError):
        result = {"outcome":"refused","reason":"stored_shadow_preconditions_not_met"}
        code = 2
    print(json.dumps({**result,**flags},allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())

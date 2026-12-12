#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Independent, read-only Viomi V8 floor ARCHIVE candidate detection.

This is not Floor Control: it cannot confirm an active floor, certify the
current SLAM checkpoint, restore maps or authorize cleaning. It compares
stable scheme structure and map catalogue to TWO independently verified,
immutable owner-labelled archives while allowing the live SLAM cell values
and two scheme poses to change. Every output is descriptive, not executable.

The installed Floor Control validator remains untouched and authoritative.
Requires separately authorized double SSH read and both fresh Floor Control
and legacy docked guards.
Raw geometry, ID, hashes, positions and household names never leave HA.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import time

import audit_scheme_grid_consistency as grids
import audit_scheme_semantic_sections as schemes
import compare_current_saved_floor as prior

FLOOR_LABELS=("parter","pietro")
LOG="mnt/UDISK/log/"
CATALOG=LOG+"customer_map_list_path.plan"
STATIC_SECTIONS=("scheme_fields_4_8","pose_list","areas","walls",
                 "doors","extra_pose_list")
FORMAT="viomi-floor-archive-observation-v1"


def require(ok,reason):
    if not ok: raise ValueError(reason)


def map_scheme(files,mid):
    return files.get(LOG+"scheme_data.info"+str(mid))


def safe_manifest(manifest,files,stats):
    """Check capture provenance and recognized file layout, not navigation."""
    evidence=prior.finished_candidate_evidence(manifest,files,stats)
    require(manifest.get("matching_read_passes")==2 and
            manifest.get("transport")=="authorized-ssh" and
            manifest.get("remote_write_requested") is False,
            "No double-read authorized capture")
    require(stats["decoder"]=="candidate_parsed" and
            stats["chosen_root"]=="mnt/UDISK" and
            stats["simulation_eligible"] is True and
            stats["simulation_review_flags_count"]==0,
            "Native map analysis is not an eligible candidate")
    require(evidence["inventory_consistent"] and
            evidence["finished_files_present"] and
            evidence["unexpected_log_files_count"]==0 and
            evidence["unfinished_pair_state"] in ("absent","complete_pair"),
            "Unexpected native file inventory")
    mid=stats["finished_map_id"]
    require(type(mid) is int and 0<mid<=0xffffffff and
            type(map_scheme(files,mid)) is bytes and
            type(files.get(CATALOG)) is bytes,
            "No consistent scheme and map catalogue")
    scheme=grids.grid_prefix(map_scheme(files,mid),scheme=True)
    finished=grids.grid_prefix(files[LOG+"carto_slam.data"])
    require(scheme["size"]==finished["size"] and
            scheme["metric_frame"]==finished["metric_frame"],
            "Scheme and finished grid do not share metric frame")
    require(stats["finished_grid_sha256"]==
            hashlib.sha256(finished["cells"]).hexdigest(),
            "Native decoder and finished raw bytes disagree")
    return evidence,scheme,finished


def inspect(live,live_files,saved_archives,codec):
    """Read-only advisory, requiring BOTH distinct archived floor references.

    saved_archives: mapping of owner labels -> (already verified manifest,files).
    A map ID by itself is never enough, and exact old SLAM SHA is NOT required
    to describe a stable archival scheme candidate. This never changes the
    stronger independent navigation and restoration guards.
    """
    require(type(saved_archives) is dict and
            set(saved_archives)==set(FLOOR_LABELS),
            "Need exactly two verified owner-labelled reference archives")
    current=prior.status(live)
    evidence,scheme,finished=safe_manifest(live,live_files,current)
    cur_id=current["finished_map_id"]
    candidates=[]
    observed=[]
    ids=set()
    fingerprints=set()
    for floor in FLOOR_LABELS:
        saved,files=saved_archives[floor]
        ss=prior.status(saved)
        mid=ss["finished_map_id"]
        require(type(mid) is int and 0<mid<=0xffffffff,
                "Invalid verified floor archive ID")
        require(mid not in ids, "Saved floor identities collide")
        ids.add(mid)
        native=map_scheme(files,mid)
        require(type(native) is bytes and type(files.get(CATALOG)) is bytes,
                "Verified archive lacks a native scheme or catalogue")
        reference=grids.grid_prefix(native,scheme=True)
        reference_finished=grids.grid_prefix(files[LOG+"carto_slam.data"])
        require(grids.difference(reference,reference_finished).get("same_cells") is True,
                "Saved floor scheme grid is not its completed checkpoint")
        fingerprint=(reference["size"],reference["metric_frame"],
                     hashlib.sha256(reference["cells"]).hexdigest())
        require(fingerprint not in fingerprints,
                "Saved floor schemes are not distinct")
        fingerprints.add(fingerprint)
        id_match=cur_id==mid
        same_catalog=live_files[CATALOG]==files[CATALOG]
        same_scheme_grid=grids.difference(scheme,reference).get("same_cells") is True
        section_match=False
        pose_section_changed=None
        parser_qualified=False
        if id_match and same_catalog and same_scheme_grid:
            details=schemes.parse_full_sections(
                map_scheme(live_files,cur_id),native,codec)
            parser_qualified=(
                details.get("status")=="recognized_complete_reconstructed_grammar"
                and details.get("all_bytes_consumed_both") is True
                and details.get("grid_cells_equal") is True
                and details.get("grid_non_cell_fields_equal") is True
                and all(details.get("section_values_equal",{}).get(n) is True
                        for n in STATIC_SECTIONS)
            )
            section_match=parser_qualified
            if parser_qualified:
                pose_section_changed=(
                    details["section_values_equal"]["two_poses"] is False)
        is_candidate=id_match and same_catalog and same_scheme_grid and section_match
        if is_candidate:candidates.append(floor)
        observed.append({
            "floor":floor,
            "same_map_id":id_match,
            "same_map_catalogue":same_catalog,
            "same_static_scheme_grid":same_scheme_grid,
            "stable_scheme_sections_qualified":parser_qualified,
            "two_pose_section_changed":pose_section_changed,
            "archive_content_candidate":is_candidate,
        })
    # Never present a guess as confirmed floor or an actionable state.
    candidate=candidates[0] if len(candidates)==1 else None
    diff=grids.difference(scheme,finished)
    require(diff.get("comparable") is True, "Live scheme and SLAM frame changed")
    return {
        "format":FORMAT,
        "type":"ARCHIVE_OBSERVATION_ONLY",
        "observed_at_epoch":int(time.time()),
        "verified_archive_count":len(saved_archives),
        "two_consistent_ssh_reads":True,
        "archive_content_candidate":candidate,
        "archived_floor_comparisons":observed,
        "live_checkpoint":{
            "scheme_vs_finished_same_cells":diff["same_cells"],
            "scheme_vs_finished_changed_cells":diff["changed_cells"],
            "finished_grid_identical_to_archived":(
                diff["same_cells"] and candidate is not None),
            "unfinished_pair_state":evidence["unfinished_pair_state"],
            "checkpoint_qualified_for_navigation":False,
        },
        "physical_floor_confirmed":False,
        "active_floor_confirmation":False,
        "navigation_authorized":False,
        "restore_authorized":False,
        "room_cleaning_authorized":False,
        "robot_commands":0,"robot_file_writes":0,"ha_config_writes":0,
        "private_raw_data_in_output":False,
    }


def main():
    stage="source_integrity"
    checks=0
    captured=False
    try:
        prior.safe_code(prior.WRAPPER,prior.EXPECTED_CAPTURES,250000)
        prior.safe_code(prior.CONTROL,prior.EXPECTED_CONTROL,60000)
        stage="floor_storage"
        require(prior.FLOORS.is_dir() and not prior.FLOORS.is_symlink() and
                not (prior.FLOORS/"pending.json").exists(),
                "Floor storage is unsafe or transaction pending")
        import native_mrpt  # independently SHA-pinned by the bridge
        wrapper=prior.load(prior.WRAPPER,"identity_native_capture")
        fc=prior.load(prior.CONTROL,"identity_floor_control")
        with contextlib.redirect_stdout(sys.stderr),tempfile.TemporaryDirectory(
                prefix="viomi-id-advisory-") as work:
            stage="reader_initialization"
            reader=wrapper.load_modules(Path(work))
            stage="floor_shared_lock"
            with (prior.FLOORS/"lock").open("a") as lock:
                try: fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ValueError("Floor operation is in progress") from None
                require(not (prior.FLOORS/"pending.json").exists(),
                        "Floor transaction started during read")
                stage="first_docked_guard"
                # Installed Floor Control forces a NEW local HA report and
                # verifies its age. The legacy wrapper guard alone only reads
                # the current state and may see stale telemetry.
                fc.docked(wrapper)
                wrapper.docked()
                checks=1
                stage="authorized_native_ssh_read"
                t=wrapper.ssh_transport(reader)
                live,files=reader.c.collect(t,"parter")
                captured=True
                stage="second_docked_guard"
                fc.docked(wrapper)
                wrapper.docked()
                checks=2
                stage="verified_saved_floor_archives"
                saved={f:fc.read_saved(reader,prior.FLOORS,f)
                       for f in FLOOR_LABELS}
                stage="archive_identity_observation"
                result=inspect(live,files,saved,native_mrpt)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,
            ImportError,AttributeError,OverflowError,UnicodeError,struct.error) as error:
        print(json.dumps({
            "format":FORMAT,"type":"ARCHIVE_OBSERVATION_ONLY",
            "outcome":"refused","failed_stage":stage,
            "error_type":type(error).__name__,
            "docked_guards_passed":checks,
            "native_capture_completed":captured,
            "active_floor_confirmation":False,"navigation_authorized":False,
            "restore_authorized":False,"room_cleaning_authorized":False,
            "robot_commands":0,"robot_file_writes":0,"ha_config_writes":0,
            "private_raw_data_in_output":False,
        },ensure_ascii=False,allow_nan=False))
        return 2
    print(json.dumps({"outcome":"completed",**result},ensure_ascii=False,allow_nan=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Viomi scheme grammar qualification; report ONLY structural equality.

Requires a separately pinned copy of public native_mrpt.py from rc.28.
Uses two matched native SSH reads while docked and a verified private parter
archive. Never publishes any decoded poses, room names, coordinates, grid
bytes, map IDs, SHA of private maps, credentials, or raw metadata.

Full grammar parsing can legitimately fail on stock 0017; report that as
"unsupported_full_grammar" and do not infer file corruption. This tool is
NOT a native map state validator, restoration tool, or authorization gate.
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

import compare_current_saved_floor as prior
import audit_scheme_grid_consistency as forensic

LOG="mnt/UDISK/log/"
SECTIONS=("scheme_fields_4_8","two_poses","pose_list","areas","walls",
          "doors","extra_pose_list")
LISTS=frozenset(("two_poses","pose_list","areas","walls","doors",
                 "extra_pose_list"))
OMIT_GRID={"cells_sha256","cell_histogram"}


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def parse_full_sections(current: bytes, saved: bytes, decoder):
    """Try reconstructed CSchemeData grammar with strict prefix agreement."""
    current_prefix=forensic.grid_prefix(current,scheme=True)
    saved_prefix=forensic.grid_prefix(saved,scheme=True)
    try:
        c=decoder.scheme_file(current)
        s=decoder.scheme_file(saved)
        require(type(c) is dict and type(s) is dict and
                c.get("all_bytes_consumed") is True and
                s.get("all_bytes_consumed") is True and
                c.get("version")==s.get("version")==1,
                "Reconstructed scheme parser did not consume both objects")
        for raw,meta in ((c,current_prefix),(s,saved_prefix)):
            g=raw["grid"]
            require(g.get("complete_grid_object_validated") is True and
                    (g["width"],g["height"])==meta["size"] and
                    g["cells_sha256"]==hashlib.sha256(meta["cells"]).hexdigest(),
                    "Scheme full parser and prefix reader disagree")
        require(all(k in c and k in s for k in SECTIONS),
                "Scheme object has unexpected sections")
        section_equal={name:c[name]==s[name] for name in SECTIONS}
        list_counts={name:{"current":len(c[name]),"saved":len(s[name])}
                     for name in LISTS}
        return {
            "status":"recognized_complete_reconstructed_grammar",
            "parsed_current_and_saved":True,
            "all_bytes_consumed_both":True,
            "section_values_equal":section_equal,
            "section_counts_only":list_counts,
            "grid_cells_equal":c["grid"]["cells_sha256"]==s["grid"]["cells_sha256"],
            "grid_non_cell_fields_equal":(
                {k:v for k,v in c["grid"].items() if k not in OMIT_GRID}==
                {k:v for k,v in s["grid"].items() if k not in OMIT_GRID}),
            "vendor_runtime_semantics_proven":False,
            "navigation_authorized":False,
        }
    except (ValueError,KeyError,TypeError,IndexError,OverflowError,
            UnicodeError,struct.error):
        # Do not publish exception text, which could contain private data.
        return {
            "status":"unsupported_full_grammar",
            "parsed_current_and_saved":False,
            "reason":"reconstructed_reader_could_not_qualify_both_scheme_objects",
            "vendor_runtime_semantics_proven":False,
            "navigation_authorized":False,
        }


def report(live,lfile,saved,sfile,decoder):
    evidence=forensic.report(live,lfile,saved,sfile)
    identity=prior.status(live)["finished_map_id"]
    archived=prior.status(saved)["finished_map_id"]
    require(type(identity) is int and type(archived) is int and identity==archived,
            "Current map ID does not match preserved parter archive")
    current_scheme=lfile.get(LOG+"scheme_data.info"+str(identity))
    saved_scheme=sfile.get(LOG+"scheme_data.info"+str(archived))
    require(type(current_scheme) is bytes and type(saved_scheme) is bytes,
            "Missing scheme file in strictly inventoried capture")
    sections=parse_full_sections(current_scheme,saved_scheme,decoder)
    return {
        "format":"viomi-native-scheme-sections-v1",
        "source":"two_matching_ssh_reads_and_verified_saved_parter",
        "scheme_grid_equals_saved_parter":(
            evidence["scheme_file_sections_vs_saved"].get("grid_cells_equal")),
        "scheme_opaque_suffix_equal":(
            evidence["scheme_file_sections_vs_saved"].get("opaque_suffix_after_grid_cells_equal")),
        "full_scheme_sections":sections,
        "decoded_coordinates_or_private_names_returned":False,
        "map_files_modified":False,
        "robot_commands":0,
        "ha_config_writes":0,
        "map_current_identity_confirmed":False,
        "navigation_authorized":False,
        "restore_authorized":False,
    }


def refused(stage, error, progress):
    """Sanitized failure: keep the guard and never echo private device state."""
    return {
        "format":"viomi-native-scheme-sections-v1",
        "outcome":"refused",
        "failed_stage":stage,
        "error_type":type(error).__name__,
        "fresh_docked_checks_passed":progress["fresh_docked_checks_passed"],
        "two_pass_capture_completed":progress["two_pass_capture_completed"],
        "saved_floor_verified":progress["saved_floor_verified"],
        "full_scheme_report_completed":False,
        "private_coordinates_or_names_disclosed":False,
        "robot_commands":0,"map_files_modified":False,"ha_config_writes":0,
        "navigation_authorized":False,"restore_authorized":False,
    }


def main():
    """Return 0 for a full report or 2 for a controlled, fail-closed refusal."""
    stage="initial_source_integrity"
    progress={"fresh_docked_checks_passed":0,
              "two_pass_capture_completed":False,
              "saved_floor_verified":False}
    try:
        # Keep all installed-code, transaction and docked-state guards intact.
        prior.safe_code(prior.WRAPPER,prior.EXPECTED_CAPTURES,250000)
        prior.safe_code(prior.CONTROL,prior.EXPECTED_CONTROL,60000)
        stage="local_floor_transaction_preflight"
        require(prior.FLOORS.is_dir() and not prior.FLOORS.is_symlink(),
                "Invalid private floor-control directory")
        require(not (prior.FLOORS/"pending.json").exists(),
                "A map transaction is pending")
        stage="decoder_and_collector_load"
        import native_mrpt  # staged from immutable reviewed public commit
        wrapper=prior.load(prior.WRAPPER,"scheme_sections_native_capture")
        fc=prior.load(prior.CONTROL,"scheme_sections_floor_control")
        with contextlib.redirect_stdout(sys.stderr),tempfile.TemporaryDirectory(
                prefix="viomi-scheme-sections-") as work:
            stage="native_reader_initialization"
            reader=wrapper.load_modules(Path(work))
            stage="shared_floor_lock"
            with (prior.FLOORS/"lock").open("a") as lock:
                try: fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ValueError("Floor operation is in progress") from None
                stage="transaction_recheck"
                require(not (prior.FLOORS/"pending.json").exists(),
                        "Map transaction started during inspection")
                stage="first_docked_state_guard"
                wrapper.docked()
                progress["fresh_docked_checks_passed"]=1
                stage="authorized_ssh_transport"
                transport=wrapper.ssh_transport(reader)
                stage="two_pass_native_capture"
                live,livefiles=reader.c.collect(transport,"parter")
                progress["two_pass_capture_completed"]=True
                stage="second_docked_state_guard"
                wrapper.docked()
                progress["fresh_docked_checks_passed"]=2
                stage="saved_parter_archive_validation"
                saved,savedfiles=fc.read_saved(reader,prior.FLOORS,"parter")
                progress["saved_floor_verified"]=True
                stage="native_scheme_structure_comparison"
                result=report(live,livefiles,saved,savedfiles,native_mrpt)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,
            OverflowError,UnicodeError,ImportError,AttributeError,
            struct.error) as error:
        print(json.dumps(refused(stage,error,progress),
                         ensure_ascii=False,allow_nan=False))
        return 2
    print(json.dumps({"outcome":"completed",**result},
                     ensure_ascii=False,allow_nan=False))
    return 0

if __name__=="__main__":
    raise SystemExit(main())

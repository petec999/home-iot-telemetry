#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Viomi V8 0017 finished-map comparison after supervised cleaning.

Compares two matching live SSH read passes to separately verified saved floor
archives. Does NOT trust a source PNG image, hide unfinished_ files, edit the
decoder, confirm a floor, restore a map, or send vacuum commands.

The report shows exact finished-grid SHA equality, independently of whether
the local Floor Control schema currently accepts the native file layout.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import importlib.util
import json
import re
from pathlib import Path
import tempfile
import sys

BASE=Path("/config/viomi-map-manager")
FLOORS=BASE/"floor-control"
WRAPPER=BASE/"viomi-native-ssh-capture.py"
CONTROL=BASE/"floor-bridge-control.py"
EXPECTED_CAPTURES=frozenset((
    "7719d3aff7976abda5eb4a8be1a8768ea425c621a65b51fce9ae174c9235b4f9",
    "92a581235a7013faa52b82ff5feb959ec560c9e226f9c830a09c1e533240c7a8",
))
EXPECTED_CONTROL="b418101a46c4786f4a06161a5dc8b0d0e68d269bf8bbe0e3217b6bdf80b5d15e"
# CONTROL SHA is verified again at execution. If current installation is another
# reviewed revision, fail safely rather than reading unrelated private files.

def require(condition,message):
    if not condition: raise ValueError(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def safe_code(path, expected, limit=90000):
    require(path.is_file() and not path.is_symlink() and
            1000<path.stat().st_size<limit and path.stat().st_nlink==1,
            "Missing or unsafe installed module")
    b=path.read_bytes()
    require(sha(b) in (expected if isinstance(expected,(set,frozenset,tuple)) else (expected,)),"Installed code changed since review")
    return b

def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    require(spec and spec.loader,"Cannot import local reader")
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def status(manifest):
    analysis=manifest.get("analysis") or {}
    validation=analysis.get("candidate_validation") or {}
    optional=validation.get("parsed_optional") or {}
    unfinished=optional.get("unfinished_grid") or {}
    finished=validation.get("finished_grid") or {}
    notes=validation.get("simulation_review_flags") or []
    return {
        "decoder":analysis.get("structure_status"),
        "chosen_root":analysis.get("selected_candidate_root"),
        "finished_map_id":validation.get("map_id"),
        "finished_grid_sha256":finished.get("cells_sha256"),
        "scheme_matches_finished_grid":validation.get("scheme_matches_finished_grid"),
        "simulation_eligible":validation.get("simulation_eligible"),
        "simulation_review_flags_count":len(notes) if isinstance(notes,list) else None,
        "finished_room_count":validation.get("room_count"),
        "unfinished_grid_sha256":unfinished.get("cells_sha256"),
    }


def finished_candidate_evidence(manifest,files,stats):
    """Classify a completed-grid candidate WITHOUT accepting it for navigation.

    Inventory recognition here is intentionally independent of the installed
    Floor Control validator. That validator stays untouched and remains the
    only source of permission to control a robot. A complete unfinished pair
    is explicitly identified, not erased from the capture.
    """
    prefix="mnt/UDISK/log/"
    names={path[len(prefix):] for path in files if path.startswith(prefix)}
    required={"carto_slam.data","resume_data.info","customer_map_list_path.plan"}
    unfinished={"unfinished_carto_slam.data","unfinished_data.info"}
    map_id=stats["finished_map_id"]
    valid_id=type(map_id) is int and 0<map_id<=0xffffffff
    scheme="scheme_data.info"+str(map_id) if valid_id else None
    expected_names=required|unfinished|({scheme} if scheme else set())
    unexpected=names-expected_names
    present_unfinished=names&unfinished
    unfinished_state=("complete_pair" if unfinished<=names else
                      "partial_pair" if present_unfinished else "absent")
    inv=manifest.get("inventory") or {}
    candidates=inv.get("candidates")
    hints={"mnt/UDISK/config/"+p for p in
           ("followWall-icp-params.ini","map_builder.lua","sparse_pose_graph.lua")}
    expected_candidates={"mnt/UDISK/config/memory_map_specail.ini",*hints,
                         *{prefix+name for name in names}}
    expected_dirs={"mnt/UDISK/log":"present","mnt/UDISK/config":"present",
                   "data/log":"missing","data/config":"missing"}
    inventory_consistent=(isinstance(candidates,dict) and
        set(candidates)==expected_candidates and
        all(val=="regular" for val in candidates.values()) and
        inv.get("directories")==expected_dirs and
        not inv.get("unrepresentable_candidate_counts") and
        set(files)=={prefix+name for name in names}|
                    {"mnt/UDISK/config/memory_map_specail.ini"} and
        files.get("mnt/UDISK/config/memory_map_specail.ini")==b"")
    digest=stats["finished_grid_sha256"]
    qualified=(
        required<=names and scheme in names and
        unfinished_state!="partial_pair" and not unexpected and
        inventory_consistent and stats["decoder"]=="candidate_parsed" and
        stats["chosen_root"]=="mnt/UDISK" and
        stats["scheme_matches_finished_grid"] is True and
        stats["simulation_eligible"] is True and
        stats["simulation_review_flags_count"]==0 and
        isinstance(digest,str) and bool(re.fullmatch(r"[0-9a-f]{64}",digest))
    )
    return {
        "finished_files_present":required<=names and scheme in names,
        "unfinished_files_present":bool(present_unfinished),
        "unfinished_pair_state":unfinished_state,
        "unexpected_log_files_count":len(unexpected),
        "inventory_consistent":inventory_consistent,
        "finished_candidate_evidence_qualified":bool(qualified),
    }


def main():
    safe_code(WRAPPER,EXPECTED_CAPTURES,250000)
    safe_code(CONTROL,EXPECTED_CONTROL,60000)
    require(FLOORS.is_dir() and not FLOORS.is_symlink(),
            "Invalid private floor-control directory")
    require(not (FLOORS/"pending.json").exists(),
            "A native floor transaction is pending")
    wrapper=load(WRAPPER,"comparison_native_capture")
    fc=load(CONTROL,"comparison_floor_control")
    # Other reviewed modules (notably docked()) emit progress to stdout.
    # Keep stdout a single machine-readable JSON document; preserve logs on
    # stderr for operators and the Maintenance Bridge audit trail.
    with contextlib.redirect_stdout(sys.stderr), tempfile.TemporaryDirectory(prefix="viomi-floor-compare-") as tmp:
        reader=wrapper.load_modules(Path(tmp))
        with (FLOORS/"lock").open("a") as lock:
            try: fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Floor operation is in progress") from None
            require(not (FLOORS/"pending.json").exists(),
                    "Floor transaction started concurrently")
            wrapper.docked()
            transport=wrapper.ssh_transport(reader)
            live,files=reader.c.collect(transport,"parter")
            wrapper.docked()
            require(live.get("matching_read_passes")==2 and
                    live.get("transport")=="authorized-ssh" and
                    live.get("remote_write_requested") is False,
                    "No stable two-pass authorized SSH capture")
            live_stats=status(live)
            evidence=finished_candidate_evidence(live,files,live_stats)
            matches={}
            for floor in ("parter","pietro"):
                saved,_=fc.read_saved(reader,FLOORS,floor)
                saved_stats=status(saved)
                matches[floor]={
                    "saved_map_id":saved_stats["finished_map_id"],
                    "saved_grid_sha256":saved_stats["finished_grid_sha256"],
                    "same_map_id":saved_stats["finished_map_id"] is not None
                                  and saved_stats["finished_map_id"]==live_stats["finished_map_id"],
                    "same_finished_grid_sha256":saved_stats["finished_grid_sha256"] is not None
                                  and saved_stats["finished_grid_sha256"]==
                                      live_stats["finished_grid_sha256"],
                }
            matched=[floor for floor,values in matches.items()
                     if values["same_map_id"] and
                        values["same_finished_grid_sha256"]]
            # This is ONLY observational evidence, never active-floor proof.
            observed_floor=(matched[0] if len(matched)==1 and
                            evidence["finished_candidate_evidence_qualified"]
                            else None)
            # Report current parser's strict structural check. Failure is
            # expected if unfinished_* remains in the native live directory.
            try:
                fc.validate(live,files)
            except (ValueError,TypeError,KeyError) as error:
                strict={"accepted":False,"error_type":type(error).__name__,
                        # Hard-coded classification; never echo private paths.
                        "unfinished_files_may_block":evidence["unfinished_files_present"]}
            else:
                strict={"accepted":True,"unfinished_files_may_block":False}
    print(json.dumps({
        "format":"viomi-current-versus-saved-floor-v1",
        "capture":{"two_consistent_ssh_reads":True,
                   **evidence,"file_count":len(files)},
        "current":live_stats,
        "saved_floor_comparisons":matches,
        "observed_saved_floor_finished_grid_match":observed_floor,
        "observation_is_not_authorization":True,
        "floor_control_strict_validator":strict,
        "active_floor_confirmation":False,
        "floor_switch_or_restore_authorized":False,
        "robot_commands":0,"robot_file_writes":0,"ha_config_writes":0,
    },ensure_ascii=False,allow_nan=False))

if __name__=="__main__":
    try: main()
    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as error:
        raise SystemExit("ERROR: "+str(error)) from None

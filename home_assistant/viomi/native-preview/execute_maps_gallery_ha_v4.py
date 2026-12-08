#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One-shot reviewed gallery upgrade run *only* by an explicitly approved HA Bridge v4 plan.

This is a finite declarative task, not a generic shell or remote executor.
It loads two exact SHA-pinned companion files and uses HA's supported
lovelace/config/save WebSocket operation. No robot commands, no map writes,
no original custom JavaScript writes, no restarting HA.
Never run without per-job owner approval in the existing Bridge v4 gate.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

UPGRADE_SHA="2aa2027c8c1b09e4141cafc77acaa2b014033163c98a89c4efd55aa75c051601"
HELPER_SHA="e2db140ccf9456fd4a8de62eef700b4f98482c2356d8b8c78cc1eaaca0c1437b"
UPGRADE="upgrade_viomi_maps_dashboard.py"
HELPER="install_standard_markdown_dashboard.py"


def require(condition,message):
    if not condition:raise ValueError(message)


def verify(path,expected):
    require(path.parent==Path(__file__).resolve().parent,
            "Unexpected staged source directory")
    require(path.is_file() and not path.is_symlink() and
            path.stat().st_nlink==1 and 10000<=path.stat().st_size<=100000,
            "Unsafe or missing staged source")
    require(hashlib.sha256(path.read_bytes()).hexdigest()==expected,
            "Reviewed source checksum mismatch; refusing before HA modification")


def load():
    directory=Path(__file__).resolve().parent
    verify(directory/HELPER,HELPER_SHA)
    verify(directory/UPGRADE,UPGRADE_SHA)
    spec=importlib.util.spec_from_file_location(
        "_viomi_exact_gallery_upgrade", directory/UPGRADE)
    require(spec is not None and spec.loader is not None,
            "Verified gallery import unavailable")
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # The upgrade source independently verifies its own exact helper.
    return module


def update(module,connect):
    """Dry-run first, then one exact dashboard save with built-in backup/verify.

    If the dashboard has changed concurrently between the two operations,
    the upgrade module refuses instead of overwriting.
    """
    with module.lock():
        with connect() as ws:
            preflight=module.upgrade(ws,apply=False)
            require(preflight["result"] in ("dry_run","already_installed"),
                    "Dashboard preflight did not qualify")
            require(preflight.get("changes_to_robot") is False and
                    preflight.get("changes_to_floor_control") is False and
                    preflight.get("changes_to_js_card") is False,
                    "Unexpected impact flags")
            if preflight["result"]=="already_installed":
                return {"result":"already_installed",
                        "dashboard":preflight["dashboard"],
                        "changes_to_robot":False,
                        "changes_to_floor_control":False,
                        "changes_to_js_card":False}
            result=module.upgrade(ws,apply=True)
            require(result["result"] in ("installed","already_installed") and
                    result.get("changes_to_robot") is False and
                    result.get("changes_to_floor_control") is False and
                    result.get("changes_to_js_card") is False,
                    "Dashboard deployment was not confirmed")
            # No extra live data is included: only backup filename, view paths,
            # and flags from the already allowlisted deployment report.
            return {
                "result":result["result"],
                "dashboard":result.get("dashboard"),
                "updated_view_path":result.get("updated_view_path"),
                "full_map_subviews":result.get("full_map_subviews",[]),
                "backup_filename":result.get("backup_filename"),
                "changes_to_robot":False,
                "changes_to_floor_control":False,
                "changes_to_js_card":False,
            }


def main():
    mod=load()
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    require(type(token) is str and bool(token),
            "Bridge HA API access not granted")
    host,port,path=("supervisor",80,"/core/websocket") if os.environ.get(
        "SUPERVISOR_TOKEN") else ("homeassistant",8123,"/api/websocket")
    def connect():
        return mod.original.HASocket(host,port,token,path)
    result=update(mod,connect)
    print(json.dumps(result,sort_keys=True,ensure_ascii=True))
    return 0


def entry():
    if sys.argv[1:]==["--self-test"]:
        load()
        print("PASS: verified, exact SHA companion imports under python -I")
        return 0
    require(len(sys.argv)==1,"Unexpected command-line arguments")
    return main()

if __name__=="__main__":
    try:sys.exit(entry())
    except Exception as error:
        # Keep the error type/phase without echoing private HA dashboard JSON.
        print(json.dumps({"result":"refused","error_type":type(error).__name__,
                          "robot_commands":0,"floor_control_changed":False,
                          "map_files_modified":False},sort_keys=True))
        sys.exit(2)

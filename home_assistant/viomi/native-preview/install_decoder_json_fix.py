#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Install the exact Viomi v0.16 JSON analysis roundtrip bugfix on HA.

Requires an explicitly approved Maintenance Bridge v4 execution. Checks exact
source/digests, saves a private rollback copy, replaces only the local reader,
and restarts only the known Floor Control bridge worker. No robot control.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import stat
import time

import build_decoder_json_fix as builder
import bridge_worker_helpers as helpers

BASE=Path("/config/viomi-map-manager")
FLOORS=BASE/"floor-control"
WRAPPER=builder.INSTALLED
BRIDGE=BASE/"floor-bridge.py"
LOCK=BASE/"decoder-json-fix-install.lock"
EXPECTED_BRIDGE_SHA="f117f6010436aa13b136f3c9c3e305122afb37f812706f6476c00255ed15b12c"
EXPECTED_PATCHED_SHA="ad15582b83b2f4dab8852ad33bbd084d6a326b97e83d7638e2a25a2afe7f769b"


def require(ok,why):
    if not ok: raise RuntimeError(why)


def read_safe(path,max_bytes=250000):
    require(path.is_file() and not path.is_symlink() and
            path.stat().st_nlink==1 and
            0<path.stat().st_size<=max_bytes,
            "Unsafe installed Viomi code")
    return path.read_bytes()


def get_live_modules():
    require(builder.sha(read_safe(BRIDGE))==EXPECTED_BRIDGE_SHA,
            "Floor Control bridge differs from reviewed installation")
    mod=helpers.load(BRIDGE,"installed_floor_bridge_jsonfix")
    mod.token()
    return mod


def ready(mod):
    require(not (FLOORS/"pending.json").exists(),
            "Native map switch pending; refuse decoder update")
    helpers.can_install(mod)
    require(builder.sha(read_safe(WRAPPER))==builder.EXPECTED_INSTALLED_SHA,
            "The original native collector changed since review")
    return True


def await_worker(mod,since):
    end=time.monotonic()+95
    while time.monotonic()<end:
        try:
            status=helpers.get_report(mod)
            running=helpers.worker_pid() is not None
            if (running and status.get("t",0)>=since and
                    status.get("b")==0 and not status.get("p")):
                return status
        except (ValueError,RuntimeError,OSError):
            pass
        time.sleep(2)
    raise RuntimeError("New Floor Control worker failed to report after reload")


def run():
    require(BASE.is_dir() and not BASE.is_symlink() and
            not LOCK.is_symlink() and FLOORS.is_dir() and not FLOORS.is_symlink(),
            "Invalid private map project directory")
    mod=get_live_modules()
    with helpers.exclusive(LOCK,timeout=0),helpers.exclusive(BASE/"native-preview-install.lock",timeout=0):
        ready(mod)
        old=read_safe(WRAPPER)
        new,manifest=builder.build(old)
        require(builder.sha(new)==EXPECTED_PATCHED_SHA and
                manifest["changed_embedded_modules"]==[builder.TARGET] and
                manifest["manifest_checksum_validation_preserved"] is True and
                manifest["inventory_validation_preserved"] is True,
                "Unrecognized fixed collector bytes")
        current_mode=stat.S_IMODE(WRAPPER.stat().st_mode)
        require(current_mode in (0o600,0o640,0o644,0o664),
                "Unexpected installed collector mode")
        backup=BASE/("decoder-json-fix-backup-"+str(time.time_ns()))
        backup.mkdir(mode=0o700)
        mod.atomic(backup/"viomi-native-ssh-capture.py",old,0o600)
        require(builder.sha(read_safe(backup/"viomi-native-ssh-capture.py"))==
                builder.EXPECTED_INSTALLED_SHA,"Backup SHA verification failed")
        print("PASS: verified old bytes and private recovery copy",flush=True)
        stopped=False
        patched=False
        try:
            with helpers.exclusive(FLOORS/"lock",timeout=0):
                ready(mod)
                helpers.stop_worker()
                stopped=True
                require(read_safe(WRAPPER)==old,"Collector changed concurrently")
                mod.atomic(WRAPPER,new,current_mode)
                patched=True
                require(builder.sha(read_safe(WRAPPER))==EXPECTED_PATCHED_SHA,
                        "Updated collector SHA mismatch")
            since=int(time.time())
            mod.launch()
            report=await_worker(mod,since)
            require("Stored structural analysis differs from current decoder" not in
                    report.get("m",""),"JSON mismatch remains after patch")
            print(json.dumps({
                "result":"success",
                "decoder_fix":"canonical_json_recomputation_for_analysis",
                "changed_embedded_module":builder.TARGET,
                "new_sha256":EXPECTED_PATCHED_SHA,
                "backup":backup.name,
                "floor_status":report.get("a",""),
                "review_required":report.get("r",1),
                "message":report.get("m",""),
                "bridge_reloaded":True,
                "robot_controls":0,
                "robot_map_files_modified":False,
                "ha_core_restarted":False
            },ensure_ascii=False),flush=True)
        except BaseException:
            if stopped:
                with helpers.exclusive(FLOORS/"lock",timeout=90):
                    helpers.stop_worker()
                    now=read_safe(WRAPPER)
                    require(now in (new,old),"Concurrent collector change; manual reconciliation required")
                    if now==new:
                        mod.atomic(WRAPPER,old,current_mode)
                mod.launch()
                print("Restored original decoder and restarted Floor Control bridge.",flush=True)
            raise


if __name__=="__main__":
    try:run()
    except (ValueError,RuntimeError,OSError) as exc:
        raise SystemExit("ERROR: "+str(exc)) from None

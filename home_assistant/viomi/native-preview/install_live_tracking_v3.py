#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exact V2 -> V3 live Viomi viewer upgrade; no robot commands or map writes.

Replace the known installed JS suffix, validate the entire card, atomically
publish and cache-bust only the existing Lovelace resource. Rollback on error.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import tempfile
import time

import patch_live_tracking_v3 as patch
import patch_live_tracking_v2 as prior

BASE=Path("/config/viomi-map-manager")
JS=Path("/config/www/viomi/viomi-room-map.js")
LOCK=BASE/"live-tracking-v3-install.lock"
URL=prior.prior.RESOURCE
OLD_URL=URL+"?v=live-track-v2-"+patch.INSTALLED_V2_SHA[:16]


def require(value,message):
    if not value:raise RuntimeError(message)


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def read_card():
    require(JS.is_file() and not JS.is_symlink() and
            JS.stat().st_nlink==1 and 0<JS.stat().st_size<=260000,
            "Unexpected or unsafe installed card")
    return JS.read_bytes()


def atomic(path,payload,mode):
    require(path.parent.is_dir() and not path.parent.is_symlink() and
            not path.is_symlink(),"Unsafe viewer installation target")
    fd,temp=tempfile.mkstemp(prefix=".viomi-live-v3-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),mode)
            stream.write(payload);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
        root=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(root)
        finally:os.close(root)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def resource(ws):
    candidates=[x for x in ws.call("lovelace/resources")
                if x.get("url","").split("?",1)[0]==URL]
    require(len(candidates)==1 and
            candidates[0].get("type",candidates[0].get("res_type"))=="module" and
            isinstance(candidates[0].get("id"),str) and candidates[0]["id"],
            "Expected one unique Viomi Lovelace module")
    return candidates[0]


def socket():
    import ha_ws_client
    token=os.environ.get("SUPERVISOR_TOKEN")
    require(bool(token),"Missing authorized HA API")
    ws=ha_ws_client.WS("supervisor",80,"/core/websocket")
    try:
        require(ws.recv().get("type")=="auth_required","HA WebSocket handshake mismatch")
        ws.send({"type":"auth","access_token":token})
        require(ws.recv().get("type")=="auth_ok","HA WebSocket authentication rejected")
        return ws
    except BaseException:
        ws.close();raise


def run():
    require(BASE.is_dir() and not BASE.is_symlink() and not LOCK.is_symlink(),
            "Invalid private project directory/lock")
    with LOCK.open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        before=read_card()
        after=patch.patch(before)
        mode=stat.S_IMODE(JS.stat().st_mode)
        require(mode in (0o600,0o640,0o644,0o664),"Unexpected card permission")
        with tempfile.TemporaryDirectory(prefix="viomi-live-v3-test-") as tmp:
            candidate=Path(tmp)/"candidate.js"
            candidate.write_bytes(after)
            if shutil.which("node"):
                subprocess.run(["node","--check",str(candidate)],check=True,
                               stdout=subprocess.DEVNULL,timeout=25)
        desired=URL+"?v=live-track-v3-"+sha(after)[:16]
        ws=socket()
        try:
            original=resource(ws)
            if original["url"]==desired and before==after:
                print(json.dumps({"result":"already_installed","version":desired,
                                  "robot_commands":0,"map_files_modified":False}))
                return
            require(sha(before)==patch.INSTALLED_V2_SHA and original["url"]==OLD_URL,
                    "Installed JS or Lovelace resource differs from reviewed V2; no changes made")
            backup=BASE/("live-tracking-v3-backup-"+str(time.time_ns())+"-"+secrets.token_hex(3))
            backup.mkdir(mode=0o700)
            atomic(backup/"viomi-room-map.js",before,0o600)
            atomic(backup/"resource.json",
                   json.dumps({"id":original["id"],"old_url":original["url"],
                               "new_url":desired,"old_sha256":sha(before),
                               "new_sha256":sha(after)},sort_keys=True).encode(),0o600)
            require(read_card()==before and resource(ws)["url"]==OLD_URL,
                    "Concurrent modification of installed JS or Lovelace resource")
            changed=False
            try:
                atomic(JS,after,mode)
                changed=True
                require(sha(read_card())==sha(after),"New card SHA mismatch")
                ws.call("lovelace/resources/update",resource_id=original["id"],
                        res_type="module",url=desired)
                current=resource(ws)
                require(current["url"]==desired and current["id"]==original["id"],
                        "New Lovelace resource not confirmed")
                print(json.dumps({"result":"success","card_updated":True,
                                  "resource_updated":True,"version":desired,
                                  "backup":backup.name,
                                  "history_pairing_window_ms":2500,
                                  "implausible_jump_segments_split":True,
                                  "extra_ha_trail_off_by_default":True,
                                  "fresh_ha_poll_not_equal_fresh_raster":True,
                                  "docked_warning_without_fresh_position":True,
                                  "parter_dock_marker_available":True,
                                  "parter_dock_marker_storage":"browser_local_only",
                                  "robot_commands":0,"map_files_modified":False,
                                  "ha_restart":False},ensure_ascii=False))
            except BaseException:
                # Restore only if this exact version was applied.
                try:
                    current=resource(ws)
                    if current["id"]==original["id"] and current["url"]==desired:
                        ws.call("lovelace/resources/update",
                                resource_id=original["id"],res_type="module",url=OLD_URL)
                finally:
                    if changed and JS.exists() and not JS.is_symlink() and JS.read_bytes()==after:
                        atomic(JS,before,mode)
                raise
        finally:
            ws.close()


if __name__=="__main__":
    try:run()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as err:
        raise SystemExit("ERROR: "+str(err)) from None

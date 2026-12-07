#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Install read-only live Viomi map viewer and atomically cache-bust Lovelace JS.

Requires exact approved HA Maintenance Bridge v4 execution. No robotic commands.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import time

import patch_live_tracking_card as patch

ROOT=Path("/config/viomi-map-manager")
CARD=Path("/config/www/viomi/viomi-room-map.js")
LOCK=ROOT/"live-tracking-install.lock"
BASE_URL=patch.RESOURCE
OLD_SHA=patch.BASELINE
OLD_URLS={
    BASE_URL+"?v=native-preview-d920bc4349aaf28f",
    BASE_URL+"?v=saved-gallery-"+OLD_SHA[:16],
}
MAX_SIZE=250000
KNOWN_LEGACY=re.compile(r"\\?v=(?:native-preview|native-floors|direct-position-15s|saved-gallery)-[0-9a-f]{10,64}\\Z")


def known_resource_url(url):
    return url in OLD_URLS or (
        isinstance(url,str) and url.startswith(BASE_URL+"?v=") and
        KNOWN_LEGACY.fullmatch(url[len(BASE_URL):]) is not None
    )


def require(ok,msg):
    if not ok:
        raise RuntimeError(msg)


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def read_card():
    require(CARD.is_file() and not CARD.is_symlink() and
            CARD.stat().st_nlink==1 and 0<CARD.stat().st_size<=MAX_SIZE,
            "Unexpected or unsafe Viomi card file")
    return CARD.read_bytes()


def atomic(path,raw,mode):
    require(path.parent.is_dir() and not path.parent.is_symlink() and
            not path.is_symlink(), "Invalid private map-viewer destination")
    fd,temp=tempfile.mkstemp(prefix=".viomi-live-view-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),mode)
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
        parent=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(parent)
        finally:os.close(parent)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def resource(ws):
    items=[x for x in ws.call("lovelace/resources")
           if x.get("url","").split("?",1)[0]==BASE_URL]
    require(len(items)==1 and
            items[0].get("type",items[0].get("res_type"))=="module" and
            isinstance(items[0].get("id"),str) and items[0]["id"],
            "Expected one precise Viomi Lovelace resource")
    return items[0]


def socket():
    import ha_ws_client
    token=os.environ.get("SUPERVISOR_TOKEN")
    require(bool(token),"Only authorized HA Supervisor API is supported")
    ws=ha_ws_client.WS("supervisor",80,"/core/websocket")
    try:
        require(ws.recv().get("type")=="auth_required","Unexpected HA handshake")
        ws.send({"type":"auth","access_token":token})
        require(ws.recv().get("type")=="auth_ok","HA WebSocket authentication failed")
        return ws
    except BaseException:
        ws.close();raise


def run():
    require(ROOT.is_dir() and not ROOT.is_symlink() and not LOCK.is_symlink(),
            "Invalid private Viomi root or lock")
    with LOCK.open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        before=read_card()
        after=patch.patch(before)
        mode=stat.S_IMODE(CARD.stat().st_mode)
        require(mode in (0o600,0o640,0o644,0o664),"Unexpected card permission")
        with tempfile.TemporaryDirectory(prefix="viomi-live-card-") as tmp:
            candidate=Path(tmp)/"candidate.js"
            candidate.write_bytes(after)
            if shutil.which("node"):
                subprocess.run(["node","--check",str(candidate)],check=True,
                               stdout=subprocess.DEVNULL,timeout=25)
        desired=BASE_URL+"?v=live-track-"+sha(after)[:16]
        ws=socket()
        try:
            prior=resource(ws)
            if prior["url"]==desired and before==after:
                print(json.dumps({"result":"already_installed","version":desired,
                                  "robot_commands":0,"map_files_modified":False}))
                return
            require(known_resource_url(prior["url"]) or
                    (prior["url"]==desired and before==after),
                    "Unexpected existing Viomi resource version: refusing overwrite")

            backup=ROOT/("live-tracking-backup-"+str(time.time_ns())+"-"+secrets.token_hex(3))
            backup.mkdir(mode=0o700)
            atomic(backup/"viomi-room-map.js",before,0o600)
            atomic(backup/"resource.json",
                   json.dumps({"id":prior["id"],"url":prior["url"],
                               "new_url":desired,"old_sha256":sha(before),
                               "new_sha256":sha(after)},sort_keys=True).encode(),0o600)
            require(read_card()==before and resource(ws)["url"]==prior["url"],
                    "Card/resource changed during backup")
            modified=False
            try:
                if after!=before:
                    atomic(CARD,after,mode)
                    modified=True
                require(sha(read_card())==sha(after),
                        "Card write/readback SHA mismatch")
                if prior["url"]!=desired:
                    ws.call("lovelace/resources/update",resource_id=prior["id"],
                            res_type="module",url=desired)
                current=resource(ws)
                require(current["id"]==prior["id"] and current["url"]==desired,
                        "Updated Lovelace module version not confirmed")
                print(json.dumps({"result":"success",
                                  "card_updated":modified,
                                  "resource_updated":prior["url"]!=desired,
                                  "resource_version":desired,
                                  "backup":backup.name,
                                  "read_only_live_tracking":True,
                                  "position_overlay":True,
                                  "history_fallback":True,
                                  "no_ha_restart":True,
                                  "robot_commands":0,
                                  "map_files_modified":False}))
            except BaseException:
                # Restore only our own precise version. Retain the private backup.
                current=resource(ws)
                if current["id"]==prior["id"] and current["url"]==desired:
                    ws.call("lovelace/resources/update",
                            resource_id=prior["id"],res_type="module",url=prior["url"])
                if modified and read_card()==after:
                    atomic(CARD,before,mode)
                raise
        finally:
            ws.close()


if __name__=="__main__":
    try:run()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as err:
        raise SystemExit("ERROR: "+str(err)) from None

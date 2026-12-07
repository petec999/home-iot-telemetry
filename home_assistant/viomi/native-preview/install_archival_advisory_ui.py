#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded V2 -> archive advisory view install. Explicit bridge-v4 approval only.

Only two local changes:
  1. Append reviewed, SHA-checked read-only UI suffix to existing Viomi V2 JS.
  2. Bump exactly ONE existing Lovelace module resource URL.
No HA Core restart, no map writes, no navigation/restore/clean commands.
Both changes are backed up privately, with automatic rollback on failure.
A distinct checked rollback tool is shipped for future explicit restoration.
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
import urllib.request

import patch_archival_advisory_card as patch

BASE=Path("/config/viomi-map-manager")
JS=Path("/config/www/viomi/viomi-room-map.js")
LOCK=BASE/"archival-advisory-install.lock"
URL="/local/viomi/viomi-room-map.js"
OLD_URL=URL+"?v=live-track-v2-"+patch.OLD_SHA[:16]
BACKUP_PREFIX="archive-advisory-backup-"


def require(ok,why):
    if not ok: raise RuntimeError(why)


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def read_card():
    require(JS.is_file() and not JS.is_symlink() and
            JS.stat().st_nlink==1 and 100000<JS.stat().st_size<=260000,
            "Unexpected or unsafe Viomi card")
    return JS.read_bytes()


def atomic(path,payload,mode):
    require(path.parent.is_dir() and not path.parent.is_symlink() and
            not path.is_symlink() and not path.exists() or
            (path.exists() and path.is_file() and not path.is_symlink()
             and path.stat().st_nlink==1 and path.parent.is_dir()
             and not path.parent.is_symlink()),"Unsafe atomic output")
    fd,temp=tempfile.mkstemp(prefix=".viomi-archive-advisory-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),mode)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp,path)
        dirfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(dirfd)
        finally:os.close(dirfd)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def resource(ws):
    values=ws.call("lovelace/resources")
    require(type(values) is list,"Malformed Lovelace resources response")
    matches=[x for x in values if type(x) is dict and
             x.get("url","").split("?",1)[0]==URL]
    require(len(matches)==1 and
            matches[0].get("type",matches[0].get("res_type"))=="module" and
            type(matches[0].get("id")) is str and matches[0]["id"],
            "Unique existing Viomi module is unavailable")
    return matches[0]


def socket():
    # The same client used in existing working live-tracking resource installers.
    import ha_ws_client
    token=os.environ.get("SUPERVISOR_TOKEN")
    require(bool(token),"Missing authorized HA API")
    ws=ha_ws_client.WS("supervisor",80,"/core/websocket")
    try:
        require(ws.recv().get("type")=="auth_required","Unexpected HA WebSocket handshake")
        ws.send({"type":"auth","access_token":token})
        require(ws.recv().get("type")=="auth_ok","HA WebSocket authentication rejected")
        return ws
    except BaseException:
        ws.close()
        raise


def check_sensor():
    token=os.environ.get("SUPERVISOR_TOKEN")
    require(bool(token),"Supervisor token unavailable")
    url="http://supervisor/core/api/states/sensor.viomi_archiwalny_kandydat_mapy"
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as response:
        require(response.status==200,"MQTT advisory sensor not registered")
        raw=response.read(12*1024+1)
    require(0<len(raw)<=12*1024,"Unexpected sensor response")
    state=json.loads(raw)
    require(state.get("entity_id")=="sensor.viomi_archiwalny_kandydat_mapy" and
            state.get("state") in ("unavailable","unknown","obserwacja"),
            "Unexpected diagnostic MQTT entity state")


def run():
    require(BASE.is_dir() and not BASE.is_symlink() and
            JS.parent.is_dir() and not JS.parent.is_symlink() and
            not LOCK.is_symlink(),
            "Invalid private project root or viewer installation lock")
    with LOCK.open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        before=read_card()
        after=patch.patch(before)
        desired=URL+"?v=archive-advisory-"+sha(after)[:16]
        mode=stat.S_IMODE(JS.stat().st_mode)
        require(mode in (0o600,0o640,0o644,0o664),"Unexpected card permission")
        with tempfile.TemporaryDirectory(prefix="viomi-archive-ui-check-") as work:
            candidate=Path(work)/"candidate.js"
            candidate.write_bytes(after)
            if shutil.which("node"):
                subprocess.run(["node","--check",str(candidate)],check=True,
                               stdout=subprocess.DEVNULL,timeout=25)
        # Verify the separate read-only HA sensor BEFORE touching the card.
        check_sensor()
        ws=socket()
        try:
            original=resource(ws)
            if before==after and original["url"]==desired:
                print(json.dumps({"result":"already_installed",
                                  "resource_version":desired,
                                  "robot_commands":0,"robot_map_file_writes":0,
                                  "floor_control_changed":False,"ha_restarted":False}))
                return
            require(sha(before)==patch.OLD_SHA and original["url"]==OLD_URL,
                    "Unexpected JS or cache-bust version: refuse to overwrite")
            name=BACKUP_PREFIX+str(time.time_ns())+"-"+secrets.token_hex(4)
            backup=BASE/name
            backup.mkdir(mode=0o700)
            metadata={
                "format":"viomi-archive-advisory-ui-backup-v1",
                "resource_id":original["id"],"old_url":OLD_URL,"new_url":desired,
                "old_sha256":sha(before),"new_sha256":sha(after),
                "old_mode":mode,
            }
            atomic(backup/"viomi-room-map.js",before,0o600)
            atomic(backup/"resource.json",
                   json.dumps(metadata,sort_keys=True).encode(),0o600)
            require(read_card()==before and resource(ws)["url"]==OLD_URL,
                    "Concurrent modification of card/resource: no write")
            changed=False
            try:
                atomic(JS,after,mode)
                changed=True
                require(sha(read_card())==sha(after),
                        "Card checksum after write mismatch")
                ws.call("lovelace/resources/update",resource_id=original["id"],
                        res_type="module",url=desired)
                current=resource(ws)
                require(current["url"]==desired and current["id"]==original["id"],
                        "Lovelace resource version update not confirmed")
                print(json.dumps({
                    "result":"success","card_updated":True,
                    "resource_updated":True,"resource_version":desired,
                    "backup":name,"archive_status_sensor":"sensor.viomi_archiwalny_kandydat_mapy",
                    "map_observation_only":True,"mqtt_sensor_expiry_seconds":180,
                    "robot_commands":0,"robot_map_file_writes":0,
                    "floor_control_changed":False,"ha_restarted":False,
                },sort_keys=True))
            except BaseException:
                # Restore ONLY if current modified files still match
                # what this exact installer wrote.
                try:
                    current=resource(ws)
                    if current["id"]==original["id"] and current["url"]==desired:
                        ws.call("lovelace/resources/update",
                                resource_id=original["id"],
                                res_type="module",url=OLD_URL)
                finally:
                    if changed and JS.exists() and not JS.is_symlink() and
                            JS.read_bytes()==after:
                        atomic(JS,before,mode)
                raise
        finally:
            ws.close()


if __name__=="__main__":
    try:run()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as error:
        raise SystemExit("ERROR: archival UI install refused ("+
                         type(error).__name__+")") from None

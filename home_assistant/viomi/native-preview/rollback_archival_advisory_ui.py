#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Explicit owner-approved rollback of the exact last Viomi advisory UI install.

Restores ONLY the JS card and Lovelace resource version saved by the installer.
Never modifies maps, Floor Control, MQTT discovery state or vacuum behavior.
Guards current JS SHA and resource ID+URL to avoid overwriting newer changes.
"""
from __future__ import annotations

import fcntl
import json
from pathlib import Path
import re
import stat

import install_archival_advisory_ui as installer

PREFIX=installer.BACKUP_PREFIX
PATTERN=re.compile(r"archive-advisory-backup-[0-9]{10,24}-[0-9a-f]{8}\Z")


def require(ok,why):
    if not ok: raise RuntimeError(why)


def verified_latest_backup():
    root=installer.BASE
    require(root.is_dir() and not root.is_symlink(),
            "Invalid private Viomi root")
    choices=[p for p in root.iterdir()
             if PATTERN.fullmatch(p.name) and p.is_dir() and not p.is_symlink()]
    require(bool(choices),"No exact archival UI backup")
    folder=max(choices,key=lambda p:p.name)
    require(stat.S_IMODE(folder.stat().st_mode)==0o700,
            "Unsafe backup permissions")
    metadata=folder/"resource.json"
    card=folder/"viomi-room-map.js"
    for p,limit in ((metadata,2000),(card,260000)):
        require(p.is_file() and not p.is_symlink() and
                p.stat().st_nlink==1 and 0<p.stat().st_size<=limit,
                "Invalid or altered backup files")
    m=json.loads(metadata.read_bytes())
    original=card.read_bytes()
    require(m.get("format")=="viomi-archive-advisory-ui-backup-v1"
            and m.get("old_sha256")==installer.patch.OLD_SHA
            and installer.sha(original)==m["old_sha256"]
            and m.get("old_url")==installer.OLD_URL
            and type(m.get("resource_id")) is str and bool(m["resource_id"])
            and type(m.get("new_sha256")) is str
            and re.fullmatch(r"[a-f0-9]{64}",m["new_sha256"])
            and m.get("new_url")==installer.URL+
                "?v=archive-advisory-"+m["new_sha256"][:16]
            and m.get("old_mode") in (0o600,0o640,0o644,0o664),
            "Backup metadata is inconsistent")
    return folder,m,original


def run():
    require(not installer.LOCK.is_symlink(),"Unsafe viewer lock")
    with installer.LOCK.open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        folder,m,original=verified_latest_backup()
        current=installer.read_card()
        require(installer.sha(current)==m["new_sha256"],
                "Installed JS changed after archival patch; do not overwrite")
        ws=installer.socket()
        try:
            now=installer.resource(ws)
            require(now["id"]==m["resource_id"] and
                    now["url"]==m["new_url"],
                    "Lovelace resource changed; do not overwrite")
            require(installer.sha(installer.read_card())==m["new_sha256"],
                    "Concurrent modification of installed JS")
            updated=False
            try:
                installer.atomic(installer.JS,original,m["old_mode"])
                updated=True
                require(installer.sha(installer.read_card())==m["old_sha256"],
                        "Restored JS digest mismatch")
                ws.call("lovelace/resources/update",
                        resource_id=m["resource_id"],res_type="module",
                        url=m["old_url"])
                confirm=installer.resource(ws)
                require(confirm["url"]==m["old_url"] and
                        confirm["id"]==m["resource_id"],
                        "Restored Lovelace version not confirmed")
            except BaseException:
                # Restore deployed version only if current bytes are exactly
                # from this rollback; no blind overwrite on a later edit.
                try:
                    status=installer.resource(ws)
                    if status["id"]==m["resource_id"] and status["url"]==m["old_url"]:
                        ws.call("lovelace/resources/update",resource_id=m["resource_id"],
                                res_type="module",url=m["new_url"])
                finally:
                    if updated and installer.JS.read_bytes()==original:
                        installer.atomic(installer.JS,current,m["old_mode"])
                raise
            print(json.dumps({
                "result":"rolled_back","backup":folder.name,
                "card_sha256":m["old_sha256"],
                "resource_version":m["old_url"],
                "robot_commands":0,"robot_map_file_writes":0,
                "floor_control_changed":False,"ha_restarted":False,
            },sort_keys=True))
        finally:
            ws.close()


if __name__=="__main__":
    try: run()
    except (OSError,ValueError,RuntimeError) as error:
        raise SystemExit("ERROR: archival UI rollback refused ("+
                         type(error).__name__+")") from None

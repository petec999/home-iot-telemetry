#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Repair HA Lovelace resource cache-buster for an ALREADY installed saved-map gallery.

One-shot reviewable HA Maintenance Bridge v4 job. Do not touch the robot, map
archives, names, JS code, HA dashboards, or other Lovelace resources.
Only change one exact Viomi frontend module URL after source/hash validation.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import time

CARD = Path("/config/www/viomi/viomi-room-map.js")
MEDIA = Path("/media/viomi-native-preview")
ROOT = Path("/config/viomi-map-manager")
INDEX = MEDIA / "saved-map-gallery-v1.json"
BASE_URL = "/local/viomi/viomi-room-map.js"
INSTALLED_SHA256 = "3b4778c61ee4861e7ceac9561e60003a044aa10f60739951eeea636831a9c307"
PREVIOUS_SHA256 = "d920bc4349aaf28fd4af24fcd69844dadc9bb40dcacf6d440253a9bc3f51848b"
EXPECTED_OLD = BASE_URL + "?v=native-preview-" + PREVIOUS_SHA256[:16]
WANTED = BASE_URL + "?v=saved-gallery-" + INSTALLED_SHA256[:16]
FORMAT = "viomi-saved-map-gallery-v1"
MAX_IMAGE = 8 * 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}\Z")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_plain(path, max_size):
    require(path.is_file() and not path.is_symlink() and
            0 < path.stat().st_size <= max_size and path.stat().st_nlink == 1,
            "Missing or unsafe private Viomi resource")
    return path.read_bytes()


def validate_installed():
    content=read_plain(CARD,250000)
    require(sha(content)==INSTALLED_SHA256 and
            content.count(b"// VIOMI_SAVED_FLOOR_GALLERY_V1")==1 and
            b"VIOMI_NATIVE_PREVIEW_ACTIONS_V2" in content,
            "Installed card does not match approved, guarded saved-gallery release")
    manifest=json.loads(read_plain(INDEX,4096))
    require(type(manifest) is dict and manifest.get("format")==FORMAT and
            manifest.get("snapshot_only") is True and
            manifest.get("navigation_actions_allowed") is False and
            manifest.get("robot_current_floor_verified") is False and
            type(manifest.get("floors")) is dict and set(manifest["floors"])=={"parter","pietro"},
            "Archive viewer index is not in strictly snapshot-only mode")
    for floor in ("parter","pietro"):
        info=manifest["floors"][floor]
        require(type(info) is dict and type(info.get("label_count")) is int and
                1 <= info["label_count"] <= 64 and
                type(info.get("image_sha256")) is str and HEX.fullmatch(info["image_sha256"]),
                "Invalid saved-map gallery image metadata")
        image=read_plain(MEDIA/("saved-"+floor+"-named.png"),MAX_IMAGE)
        require(sha(image)==info["image_sha256"] and
                image.startswith(b"\x89PNG\r\n\x1a\n"),
                "Named private image changed after approval")
    require(sum(manifest["floors"][x]["label_count"] for x in ("parter","pietro"))==11,
            "Unexpected household label count")
    return sha(content),sha(read_plain(INDEX,4096))


def resource(ws):
    matches=[r for r in ws.call("lovelace/resources")
             if r.get("url","").split("?",1)[0]==BASE_URL]
    require(len(matches)==1,"Expected one and only one Viomi Lovelace module")
    item=matches[0]
    require(item.get("type",item.get("res_type"))=="module" and
            isinstance(item.get("id"),str) and item["id"],
            "Unexpected Lovelace Viomi resource")
    return item


def backup(before,card_sha,index_sha):
    require(ROOT.is_dir() and not ROOT.is_symlink(),"Unsafe private backup destination")
    name=ROOT/("saved-gallery-resource-before-"+str(int(time.time()))+"-"+secrets.token_hex(4)+".json")
    record={"format":"viomi-saved-gallery-resource-backup-v1",
            "previous_url":before["url"], "new_url":WANTED,
            "resource_id":before["id"], "card_sha256":card_sha,
            "gallery_index_sha256":index_sha}
    payload=json.dumps(record,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode()
    fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as stream:
        stream.write(payload);stream.flush();os.fsync(stream.fileno())
    return name


def update(ws):
    card_sha,index_sha=validate_installed()
    prior=resource(ws)
    if prior["url"]==WANTED:
        return {"result":"already_current","resource_version":WANTED,
                "card_sha256":card_sha,"map_files_modified":False,"robot_commands":0}
    require(prior["url"]==EXPECTED_OLD,
            "Unexpected resource URL; refuse to change another frontend version")
    where=backup(prior,card_sha,index_sha)
    # Verify the reviewed file and source gallery again immediately before the write.
    require(validate_installed()==(card_sha,index_sha),
            "Private map/card changed since validation")
    require(resource(ws)["url"]==EXPECTED_OLD,
            "Lovelace resource changed concurrently")
    changed=False
    try:
        ws.call("lovelace/resources/update",
                resource_id=prior["id"],res_type="module",url=WANTED)
        changed=True
        actual=resource(ws)
        require(actual["id"]==prior["id"] and actual["url"]==WANTED,
                "Home Assistant did not confirm the revised resource version")
        return {"result":"updated","resource_version":WANTED,
                "backup":where.name,"card_sha256":card_sha,
                "map_files_modified":False,"robot_commands":0}
    except BaseException:
        # Restore ONLY if our precise new version is still installed.
        try:
            now=resource(ws)
            if now["id"]==prior["id"] and now["url"]==WANTED:
                ws.call("lovelace/resources/update",
                        resource_id=prior["id"],res_type="module",url=EXPECTED_OLD)
        except Exception:
            pass
        raise


def connect():
    import ha_ws_client
    token=os.environ.get("SUPERVISOR_TOKEN")
    require(bool(token),"Supervisor API authorization required")
    ws=ha_ws_client.WS("supervisor",80,"/core/websocket")
    try:
        require(ws.recv().get("type")=="auth_required","Unexpected HA WebSocket handshake")
        ws.send({"type":"auth","access_token":token})
        require(ws.recv().get("type")=="auth_ok","HA WebSocket authorization failed")
        return ws
    except BaseException:
        ws.close()
        raise


def main():
    ws=connect()
    try:
        report=update(ws)
        print(json.dumps(report,ensure_ascii=False))
    finally:
        ws.close()


if __name__=="__main__":
    try:main()
    except (OSError,ValueError,RuntimeError) as err:
        raise SystemExit("ERROR: "+str(err)) from None

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-operated, fail-closed Viomi viewer V4 -> V5 update.

No robot commands, no map file access, no HA Core restart.
Default performs dry-run; --apply changes ONE JS asset and ONE Lovelace resource.
--rollback <returned backup name> restores V4 if *both* expected V5
asset and resource remain unchanged. No unattended/remote installation.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time

HERE = Path(__file__).resolve().parent
V4_INSTALLER_SHA = "c71bf4304b677cc4d7139a949fb6670c45c3b2ece818f61b6ef3ad64d89ffdb2"
V5_PATCH_SHA = "4fcb2f424ca405864db701e1a779b316f81fd2333b873896b4c8cd5414ef6f88"
OLD_SHA = "d55bcc0a5544ceed57aac2a3b722a165329aa27eb177fcfb518a3c031b76a198"
RESOURCE = "/local/viomi/viomi-room-map.js"
OLD_URL = RESOURCE + "?v=live-track-v4-" + OLD_SHA[:16]
FORMAT = "viomi-live-v5-owner-backup-v1"
BACKUP_NAME = re.compile(r"live-tracking-v5-backup-[0-9]{10,18}-[a-f0-9]{12}\Z")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked_module(filename, expected_sha, name):
    path = HERE / filename
    require(path.is_file() and not path.is_symlink() and
            path.stat().st_nlink == 1 and path.stat().st_size <= 80000,
            "Missing or unsafe reviewed module: " + filename)
    require(sha(path.read_bytes()) == expected_sha,
            "Unexpected reviewed module SHA: " + filename)
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "Module loader unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def load_reviewed():
    helper = checked_module("install_live_tracking_v4_owner.py",
                            V4_INSTALLER_SHA, "viomi_owner_v4_verified")
    # The V4 loader checks SHA-256 of all five underlying source modules.
    v4_patch, websocket_helper = helper.load_all()
    require(v4_patch.V4_MARKER == "// VIOMI_LIVE_CLEANING_VIEW_V4" and
            v4_patch.INSTALLED_V2_SHA == helper.OLD_SHA,
            "Reviewed V4 dependency mismatch")
    v5_patch = checked_module("patch_live_tracking_v5.py",
                              V5_PATCH_SHA, "viomi_owner_v5_verified")
    require(v5_patch.INSTALLED_V4_SHA == OLD_SHA and
            v5_patch.OLD_MARKER == v4_patch.V4_MARKER and
            v5_patch.MARKER == "// VIOMI_LIVE_CLEANING_VIEW_V5",
            "Reviewed V5 patch contract mismatch")
    return helper, v5_patch, websocket_helper


def plan(helper, patch, ws):
    original = helper.read_js()
    item = helper.resource(ws)
    # No auto-repair, unknown code, old URL or mixed versions.
    require(sha(original) == OLD_SHA,
            "Installed V4 SHA mismatch: refusing V5 update")
    require(item["url"] == OLD_URL,
            "Lovelace resource is not the expected V4 revision")
    desired = patch.patch(original)
    require(desired != original and desired.startswith(original[:128]) and
            patch.MARKER.encode() in desired and
            patch.OLD_MARKER.encode() not in desired,
            "Unexpected V5 patch output")
    helper.verify_js(desired)
    version = RESOURCE + "?v=live-track-v5-" + sha(desired)[:16]
    report = {"result": "dry_run", "from_sha256": OLD_SHA,
              "to_sha256": sha(desired),
              "expected_resource": OLD_URL, "target_resource": version,
              "robot_commands": 0, "floor_control_modified": False,
              "map_files_modified": False, "ha_core_restart": False}
    return report, (original, desired, item, version)


def backup(helper, original, desired, item, version):
    root = helper.ROOT
    require(root.is_dir() and not root.is_symlink(), "Unsafe private backup root")
    folder = root / ("live-tracking-v5-backup-" + str(int(time.time())) +
                     "-" + secrets.token_hex(6))
    require(not folder.exists() and not folder.is_symlink(), "Backup collision")
    folder.mkdir(mode=0o700)
    require(stat.S_IMODE(folder.stat().st_mode) == 0o700,
            "Backup permissions cannot be guaranteed")
    info = {"format": FORMAT, "old_sha256": OLD_SHA, "new_sha256": sha(desired),
            "old_url": item["url"], "new_url": version,
            "resource_id": item["id"], "old_mode": helper.mode()}
    helper.atomic_write(folder / "viomi-room-map.js", original, 0o600)
    helper.atomic_write(folder / "metadata.json",
                        json.dumps(info, sort_keys=True).encode("utf-8"), 0o600)
    return folder.name


def apply(helper, patch, ws, yes=False):
    report, files = plan(helper, patch, ws)
    if not yes:
        return report
    original, desired, item, version = files
    require(helper.read_js() == original and helper.resource(ws) == item,
            "File or resource changed since preflight")
    permissions = helper.mode()
    backup_name = backup(helper, original, desired, item, version)
    written = False
    try:
        helper.atomic_write(helper.JS, desired, permissions)
        written = True
        require(helper.read_js() == desired, "V5 asset write could not be verified")
        helper.update_resource(ws, item, version)
        new_item = helper.resource(ws)
        require(new_item["id"] == item["id"] and
                new_item["url"] == version, "V5 Lovelace resource not verified")
    except BaseException:
        # Never overwrite concurrent edits. Attempt restoring only our own values.
        try:
            current_item = helper.resource(ws)
            if current_item["id"] == item["id"] and current_item["url"] == version:
                helper.update_resource(ws, current_item, item["url"])
        finally:
            if written and helper.JS.is_file() and not helper.JS.is_symlink() and \
                    helper.read_js() == desired:
                helper.atomic_write(helper.JS, original, permissions)
        raise
    return {**report, "result": "installed", "backup_name": backup_name,
            "asset_verified": True, "resource_verified": True}


def rollback(helper, ws, name):
    require(type(name) is str and BACKUP_NAME.fullmatch(name) is not None,
            "Unexpected V5 backup name")
    root = helper.ROOT
    folder = root / name
    require(root.is_dir() and not root.is_symlink() and
            folder.is_dir() and not folder.is_symlink() and
            stat.S_IMODE(folder.stat().st_mode) == 0o700,
            "Missing or unsafe V5 backup folder")
    meta_path, saved_path = folder / "metadata.json", folder / "viomi-room-map.js"
    for path in (meta_path, saved_path):
        require(path.is_file() and not path.is_symlink() and
                path.stat().st_nlink == 1 and path.stat().st_size <= helper.MAX_BACKUP and
                stat.S_IMODE(path.stat().st_mode) == 0o600,
                "Invalid V5 backup file")
    require(meta_path.stat().st_size < 8000, "Oversized backup metadata")
    meta = json.loads(meta_path.read_bytes())
    original = saved_path.read_bytes()
    require(type(meta) is dict and meta.get("format") == FORMAT and
            meta.get("old_sha256") == sha(original) == OLD_SHA and
            meta.get("old_url") == OLD_URL and
            type(meta.get("new_sha256")) is str and
            re.fullmatch(r"[a-f0-9]{64}", meta["new_sha256"]) is not None and
            meta.get("new_url") == RESOURCE + "?v=live-track-v5-" + meta["new_sha256"][:16] and
            type(meta.get("resource_id")) is str and
            meta.get("old_mode") in (0o600, 0o640, 0o644, 0o664),
            "Backup identity mismatch")
    current = helper.read_js()
    item = helper.resource(ws)
    require(sha(current) == meta["new_sha256"] and
            item["url"] == meta["new_url"] and
            item["id"] == meta["resource_id"],
            "V5 changed since backup; refusing rollback")
    permissions = meta["old_mode"]
    helper.atomic_write(helper.JS, original, permissions)
    try:
        helper.update_resource(ws, item, OLD_URL)
        require(helper.read_js() == original and
                helper.resource(ws)["url"] == OLD_URL,
                "V4 restore verification failed")
    except BaseException:
        try:
            if helper.read_js() == original:
                helper.atomic_write(helper.JS, current, permissions)
            if helper.resource(ws)["url"] == OLD_URL:
                helper.update_resource(ws, item, meta["new_url"])
        except BaseException:
            pass
        raise
    return {"result": "rolled_back", "backup_name": name,
            "robot_commands": 0, "map_files_modified": False}


def run():
    cli = argparse.ArgumentParser(description=__doc__)
    m = cli.add_mutually_exclusive_group()
    m.add_argument("--apply", action="store_true")
    m.add_argument("--rollback", metavar="V5_BACKUP_NAME")
    m.add_argument("--self-test", action="store_true")
    args = cli.parse_args()
    helper, patch, websocket = load_reviewed()
    if args.self_test:
        suffix = patch.upgraded_suffix()
        require(patch.MARKER in suffix and
                "function cancelHistory(ui)" in suffix and
                suffix.count("cancelHistory(ui);") == 3 and
                ("vacuum" + ".start") not in suffix and
                "callService(" not in suffix,
                "Unexpected generated V5 viewer")
        print("PASS: pinned V4 dependencies, V5 patch and safety guards")
        return
    token = os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    require(bool(token), "Run from an authorized owner's HA Terminal")
    host, port, ws_path = (("supervisor", 80, "/core/websocket")
                          if os.environ.get("SUPERVISOR_TOKEN") else
                          ("homeassistant", 8123, "/api/websocket"))
    # Reuse the V4 installer's known serialization locks and authorized WS client.
    with helper.locked():
        with websocket.HASocket(host, port, token, ws_path) as ws:
            outcome = rollback(helper, ws, args.rollback) if args.rollback else \
                      apply(helper, patch, ws, args.apply)
    print(json.dumps(outcome, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    try:
        run()
    except Exception as error:
        # No auth material, private coordinates or map contents in output.
        print(json.dumps({"result": "refused", "error_type": type(error).__name__,
                          "reason": str(error)[:160] if isinstance(error, ValueError)
                          else "Review private installer diagnostics",
                          "robot_commands": 0}, ensure_ascii=False))
        sys.exit(2)

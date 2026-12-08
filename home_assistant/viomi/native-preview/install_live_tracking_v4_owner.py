#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-run V2 -> V4 Viomi live viewer; explicit source pin and exact rollback.

This script is for the owner's own Advanced SSH & Web Terminal. It is not a
general remote-code execution capability. It changes exactly one known
Home Assistant frontend JS asset and one Lovelace resource URL, nothing else.

Default: read-only preflight. --apply: guarded install with private backup.
--rollback <BACKUP_NAME>: revert only if JS and resource still match V4.
--self-test: check all local, pinned Python sources without accessing HA.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time

# Exact reviewed companion file byte SHA-256 values.
PINS={
    "patch_live_tracking_card.py":"32fc9f75fe16f07b84a769b0420b814ffc4210933afcbae2b642b95f49fde095",
    "patch_live_tracking_v2.py":"b19e72df7ca2bf173a168b3be02964715a4b4dfe5cd4b538a0bb7b9f3d525282",
    "patch_live_tracking_v3.py":"e870a3657b151bb848529365e05e5df299d1504077432dd9b97c4b6b201e39a1",
    "patch_live_tracking_v4.py":"9c6728fe57df597ca82d91606e7c9cfd4dc5360c3a64b2cb85a51247ac90f888",
    "install_standard_markdown_dashboard.py":"e2db140ccf9456fd4a8de62eef700b4f98482c2356d8b8c78cc1eaaca0c1437b",
}
ROOT=Path("/config/viomi-map-manager")
JS=Path("/config/www/viomi/viomi-room-map.js")
OLD_SHA="065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08"
RESOURCE="/local/viomi/viomi-room-map.js"
OLD_URL=RESOURCE+"?v=live-track-v2-"+OLD_SHA[:16]
FORMAT="viomi-live-v4-owner-backup-v1"
BACKUP_NAME=re.compile(r"live-tracking-v4-backup-[0-9]{10,18}-[a-f0-9]{12}\Z")
MAX_JS=260000
MAX_BACKUP=500000

def require(test,reason):
    if not test:raise ValueError(reason)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def verified_module(name,helper):
    path=Path(__file__).resolve().with_name(name+".py")
    require(path.is_file() and not path.is_symlink() and
            path.stat().st_nlink==1 and 1000<=path.stat().st_size<=100000,
            "Missing unsafe staged module "+name)
    require(sha(path.read_bytes())==PINS[path.name],
            "Unreviewed staged source checksum "+name)
    spec=importlib.util.spec_from_file_location(name,path)
    require(spec is not None and spec.loader is not None,
            "Unable to load reviewed staged module")
    result=importlib.util.module_from_spec(spec)
    # Pinned modules import each other by name. Python -I excludes DIR from
    # sys.path; satisfy those imports only with our *already verified* copies.
    sys.modules[name]=result
    try:spec.loader.exec_module(result)
    except BaseException:
        sys.modules.pop(name,None)
        raise
    return result

def load_all():
    v1=verified_module("patch_live_tracking_card",None)
    v2=verified_module("patch_live_tracking_v2",v1)
    v3=verified_module("patch_live_tracking_v3",v2)
    v4=verified_module("patch_live_tracking_v4",v3)
    ws=verified_module("install_standard_markdown_dashboard",None)
    require(v4.INSTALLED_V2_SHA=="065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08" and
            v4.V4_MARKER=="// VIOMI_LIVE_CLEANING_VIEW_V4" and
            v2.V2_MARKER=="// VIOMI_LIVE_CLEANING_VIEW_V2" and
            ws.HASocket is not None,
            "Pinned V4 contracts differ from verified source")
    return v4,ws

@contextlib.contextmanager
def locked():
    require(ROOT.is_dir() and not ROOT.is_symlink(),
            "Invalid private project directory")
    # Serialize with the existing V2/V3 installer locks, never bypass them.
    paths=(ROOT/"live-tracking-v2-install.lock",
           ROOT/"live-tracking-v3-install.lock",
           ROOT/"live-tracking-v4-install.lock")
    with contextlib.ExitStack() as stack:
        for path in paths:
            require(not path.is_symlink(),"Unsafe installer lock")
            fd=os.open(path,os.O_CREAT|os.O_RDWR|getattr(os,"O_NOFOLLOW",0),0o600)
            f=stack.enter_context(os.fdopen(fd,"a"))
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def read_js():
    require(JS.is_file() and not JS.is_symlink() and
            JS.stat().st_nlink==1 and 10000<=JS.stat().st_size<=MAX_JS and
            JS.parent.is_dir() and not JS.parent.is_symlink(),
            "Unexpected JS asset path or size")
    return JS.read_bytes()

def mode():
    permissions=stat.S_IMODE(JS.stat().st_mode)
    require(permissions in (0o600,0o640,0o644,0o664),
            "Unexpected JS asset permissions")
    return permissions

def atomic_write(path,payload,permissions):
    require(path.parent.is_dir() and not path.parent.is_symlink() and
            not path.is_symlink(),
            "Unsafe output file target")
    require(len(payload)<=MAX_BACKUP,"Unsafe oversized output file")
    fd,temp=tempfile.mkstemp(prefix=".viomi-owner-v4-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),permissions)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp,path)
        handle=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(handle)
        finally:os.close(handle)
    finally:
        if os.path.exists(temp):os.unlink(temp)

def resource(ws):
    items=ws.call("lovelace/resources")
    require(type(items) is list and len(items)<=1000,
            "Unexpected resource list")
    matches=[x for x in items if type(x) is dict and
             type(x.get("url")) is str and
             x["url"].split("?",1)[0]==RESOURCE]
    require(len(matches)==1,"Expected exactly one installed Viomi resource")
    item=matches[0]
    require(item.get("type",item.get("res_type"))=="module" and
            type(item.get("id")) is str and item["id"],
            "Viomi Lovelace resource is not a recognized module")
    return item

def update_resource(ws,item,url):
    return ws.call("lovelace/resources/update",
                   resource_id=item["id"],res_type="module",url=url)

def verify_js(candidate):
    node=shutil.which("node")
    # The generated V4 JS is tested with Node 24 in GitHub CI.
    if node is None:return
    with tempfile.TemporaryDirectory(prefix="viomi-reviewed-v4-") as d:
        path=Path(d)/"candidate.js"
        path.write_bytes(candidate)
        result=subprocess.run([node,"--check",str(path)],
                              stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE,
                              timeout=25,check=False)
        require(result.returncode==0,
                "Generated V4 JavaScript syntax verification failed")

def plan(patch,ws):
    source=read_js()
    existing=resource(ws)
    if sha(source)==OLD_SHA:
        require(existing["url"]==OLD_URL,
                "Installed JS resource URL is not the expected V2 URL")
    else:
        # Idempotence is accepted only with the exact current V4 suffix and
        # exact resource URL; do not overwrite unknown custom variants.
        require(patch.V4_MARKER.encode() in source,
                "Unknown deployed JS checksum; refusing to overwrite")
    desired=patch.patch(source)
    version=RESOURCE+"?v=live-track-v4-"+sha(desired)[:16]
    if source==desired:
        require(existing["url"]==version,
                "Partially installed V4 asset/resource; refusing repair")
        return {"result":"already_installed","version":version},None
    require(sha(source)==OLD_SHA and existing["url"]==OLD_URL,
            "V2 asset/resource changed; refusing")
    require(sha(desired)!=sha(source) and
            patch.V4_MARKER.encode() in desired and
            patch.INSTALLED_V2_MARKER.encode() not in desired,
            "V4 generated JS did not qualify")
    verify_js(desired)
    return {
        "result":"dry_run","from_sha256":sha(source),
        "to_sha256":sha(desired),"target_resource_version":version,
        "robot_commands":0,"floor_control_modified":False,
        "map_files_modified":False,
    },(source,desired,existing,version)

def backup(source,desired,item,version):
    directory=ROOT/("live-tracking-v4-backup-"+str(int(time.time()))+"-"+
                    secrets.token_hex(6))
    require(not directory.exists() and not directory.is_symlink(),
            "Unexpected backup directory collision")
    directory.mkdir(mode=0o700)
    require(stat.S_IMODE(directory.stat().st_mode)==0o700,
            "Unable to protect backup directory")
    payload={
        "format":FORMAT,"old_sha256":sha(source),"new_sha256":sha(desired),
        "resource_id":item["id"],"old_url":item["url"],"new_url":version,
        "old_mode":mode(),
    }
    # Never include HA token, map geometry or JS in the metadata.
    atomic_write(directory/"viomi-room-map.js",source,0o600)
    atomic_write(directory/"metadata.json",
                 json.dumps(payload,sort_keys=True).encode("utf-8"),0o600)
    return directory.name

def apply(patch,ws,yes=False):
    report,files=plan(patch,ws)
    if report["result"]=="already_installed":return report
    if not yes:return report
    source,desired,item,version=files
    require(read_js()==source and resource(ws)==item,
            "Concurrent modification before deployment")
    filename=backup(source,desired,item,version)
    permissions=mode()
    changed=False
    try:
        atomic_write(JS,desired,permissions)
        changed=True
        require(sha(read_js())==sha(desired),
                "V4 JS asset did not verify")
        update_resource(ws,item,version)
        current=resource(ws)
        require(current["id"]==item["id"] and current["url"]==version,
                "Lovelace did not confirm the V4 resource")
    except BaseException:
        # Do not overwrite any unrelated changes made by another editor.
        try:
            current=resource(ws)
            if current["id"]==item["id"] and current["url"]==version:
                update_resource(ws,item,item["url"])
        finally:
            if (changed and JS.exists() and not JS.is_symlink() and
                    read_js()==desired):
                atomic_write(JS,source,permissions)
        raise
    return {**report,"result":"installed","backup_name":filename,
            "asset_verified":True,"resource_verified":True}

def rollback(ws,name):
    require(type(name) is str and BACKUP_NAME.fullmatch(name) is not None,
            "Unrecognized backup name")
    directory=ROOT/name
    require(directory.is_dir() and not directory.is_symlink() and
            stat.S_IMODE(directory.stat().st_mode)==0o700,
            "Missing or unsafe V4 backup")
    p=directory/"metadata.json"
    old=directory/"viomi-room-map.js"
    require(p.is_file() and not p.is_symlink() and
            old.is_file() and not old.is_symlink() and
            p.stat().st_nlink==1 and old.stat().st_nlink==1 and
            p.stat().st_size<=8000 and old.stat().st_size<=MAX_JS,
            "Unsafe backup contents")
    data=json.loads(p.read_bytes())
    payload=old.read_bytes()
    require(type(data) is dict and data.get("format")==FORMAT and
            data.get("old_sha256")==sha(payload)==OLD_SHA and
            data.get("old_url")==OLD_URL and
            data.get("new_url","").startswith(RESOURCE+"?v=live-track-v4-") and
            type(data.get("resource_id")) is str,
            "Backup format/version/asset mismatch")
    current=read_js()
    resource_before=resource(ws)
    require(sha(current)==data.get("new_sha256") and
            resource_before["url"]==data["new_url"] and
            resource_before["id"]==data["resource_id"],
            "Frontend changed after V4; rollback would overwrite changes")
    original_mode=data.get("old_mode")
    require(original_mode in (0o600,0o640,0o644,0o664),
            "Unsafe backup permission")
    atomic_write(JS,payload,original_mode)
    try:
        update_resource(ws,resource_before,data["old_url"])
        require(sha(read_js())==OLD_SHA and
                resource(ws)["url"]==OLD_URL,
                "V4 rollback verification failed")
    except BaseException:
        try:
            if read_js()==payload:
                atomic_write(JS,current,original_mode)
            if resource(ws)["url"]==OLD_URL:
                update_resource(ws,resource_before,data["new_url"])
        except BaseException:
            pass
        raise
    return {"result":"rolled_back","backup_name":name,
            "robot_commands":0,"map_files_modified":False}

def run():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--rollback",metavar="BACKUP_NAME")
    mode.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    patch,helper=load_all()
    if args.self_test:
        suffix=patch.upgraded_suffix()
        require(patch.V4_MARKER in suffix and
                "rasterFresh(map)" in suffix and
                "dockedPose(card)" in suffix and
                "vacuum.start" not in suffix and
                "callService(" not in suffix,
                "Reviewed V4 code contract differs")
        print("PASS: verified all five source SHAs under python -I")
        return
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    require(type(token) is str and bool(token),
            "No HA API access token in local shell environment")
    host,port,path=("supervisor",80,"/core/websocket") if os.environ.get(
        "SUPERVISOR_TOKEN") else ("homeassistant",8123,"/api/websocket")
    with locked():
        with helper.HASocket(host,port,token,path) as ws:
            result=(rollback(ws,args.rollback) if args.rollback else
                    apply(patch,ws,args.apply))
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))

if __name__=="__main__":
    try:run()
    except Exception as error:
        # Do not echo token, HA URL, custom geometry or raw secrets.
        print(json.dumps({"result":"refused",
                          "error_type":type(error).__name__,
                          "message":str(error)[:160]
                          if isinstance(error,ValueError) else
                          "Deployment error; review local logs or backup",
                          "robot_commands":0},ensure_ascii=False))
        sys.exit(2)

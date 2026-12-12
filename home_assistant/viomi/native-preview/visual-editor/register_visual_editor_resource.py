#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Register the standalone, SHA-pinned Viomi visual-only card in Lovelace.

Default is read-only preflight. --apply creates one NEW resource; no dashboard
or robot actions. --rollback removes only the registered resource if unchanged.
The JS file is deployed separately through a reviewed managed-file plan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile


FILE=Path("/config/www/viomi/viomi-visual-editor.js")
SHA="259691bfd26907eb260f7bd901b4ed7ec6231a25ea38c248c303604518df59df"
URL="/local/viomi/viomi-visual-editor.js?v=visual-editor-"+SHA[:16]
RESOURCE="/local/viomi/viomi-visual-editor.js"
ROOT=Path("/config/viomi-map-manager")
RECEIPT=ROOT/"visual-editor-resource-v1.json"
GALLERY=Path("/media/viomi-native-preview/saved-map-gallery-v1.json")
IMAGES=(Path("/media/viomi-native-preview/saved-parter-named.png"),
        Path("/media/viomi-native-preview/saved-pietro-named.png"))
FORMAT="viomi-visual-editor-resource-receipt-v1"


def check(ok,why):
    if not ok: raise ValueError(why)


def read_small(path,limit):
    check(not path.is_symlink() and path.is_file() and
          path.stat().st_nlink==1 and 0<path.stat().st_size<=limit,
          "Unrecognized or missing reference file")
    return path.read_bytes()


def preflight():
    check(FILE.parent.is_dir() and not FILE.parent.is_symlink(),
          "Missing expected HA JavaScript directory")
    js=read_small(FILE,50000)
    check(hashlib.sha256(js).hexdigest()==SHA,
          "Installed editor JS differs from reviewed source")
    check(ROOT.is_dir() and not ROOT.is_symlink(),
          "Unexpected private Viomi metadata directory")
    index=json.loads(read_small(GALLERY,100000))
    check(type(index) is dict and index.get("format")=="viomi-saved-map-gallery-v1"
          and index.get("snapshot_only") is True
          and index.get("navigation_actions_allowed") is False
          and index.get("robot_current_floor_verified") is False
          and type(index.get("floors")) is dict
          and set(index["floors"])=={"parter","pietro"},
          "Saved archive gallery has not been verified")
    for path in IMAGES:
        read_small(path,8*1024*1024)
    return True


def resources(ws):
    all_items=ws.call("lovelace/resources")
    check(type(all_items) is list and len(all_items)<=1000,
          "Unexpected Lovelace resources response")
    matches=[x for x in all_items if
             type(x) is dict and type(x.get("url")) is str and
             x["url"].split("?",1)[0]==RESOURCE]
    check(len(matches)<=1,"Duplicate editor resource: refusing update")
    return matches


def one(item):
    check(type(item) is dict and item.get("url")==URL and
          item.get("type",item.get("res_type"))=="module" and
          type(item.get("id")) is str and bool(item["id"]),
          "Existing editor resource differs: refusing mutation")
    return item


def write_receipt(item):
    check(not RECEIPT.is_symlink() and not RECEIPT.exists(),
          "A receipt already exists; refusing overwrite")
    data={"format":FORMAT,"resource_id":item["id"],"url":URL,"js_sha256":SHA}
    raw=json.dumps(data,sort_keys=True,separators=(",",":")).encode()
    fd,temp=tempfile.mkstemp(prefix=".viomi-editor-resource-",dir=ROOT)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),0o600)
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        check(not RECEIPT.exists(),"Concurrent receipt creation")
        os.link(temp,RECEIPT,follow_symlinks=False)
        directory=os.open(ROOT,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def run(ws,apply=False):
    preflight()
    entries=resources(ws)
    if entries:
        item=one(entries[0])
        return {"result":"already_registered","resource_id_present":bool(item["id"]),
                "resource_url":URL,"robot_commands":0,"dashboard_modified":False}
    if not apply:
        return {"result":"dry_run","resource_url":URL,
                "js_sha256":SHA,"gallery_floors":2,"robot_commands":0}
    check(not RECEIPT.exists() and not RECEIPT.is_symlink(),
          "Unexpected existing installer receipt")
    ws.call("lovelace/resources/create",res_type="module",url=URL)
    current=resources(ws)
    check(len(current)==1,"Lovelace resource creation did not verify")
    item=one(current[0])
    try:
        write_receipt(item)
    except BaseException:
        # Never change an unknown resource. This ID+URL came from our create/readback.
        if len(resources(ws))==1 and resources(ws)[0].get("id")==item["id"]:
            ws.call("lovelace/resources/delete",resource_id=item["id"])
        raise
    return {"result":"registered","resource_url":URL,"js_sha256":SHA,
            "receipt_saved":True,"robot_commands":0,"dashboard_modified":False}


def rollback(ws):
    raw=read_small(RECEIPT,2000)
    check(stat.S_IMODE(RECEIPT.stat().st_mode)==0o600,
          "Unexpected private receipt permissions")
    data=json.loads(raw)
    check(type(data) is dict and set(data)==
          {"format","resource_id","url","js_sha256"}
          and data["format"]==FORMAT and data["url"]==URL
          and data["js_sha256"]==SHA and type(data["resource_id"]) is str,
          "Receipt does not match the reviewed editor resource")
    entries=resources(ws)
    check(len(entries)==1 and one(entries[0])["id"]==data["resource_id"],
          "Editor resource changed since installation")
    ws.call("lovelace/resources/delete",resource_id=data["resource_id"])
    check(not resources(ws),"Resource deletion not confirmed")
    RECEIPT.unlink()
    return {"result":"resource_rolled_back","js_file_unchanged":True,
            "robot_commands":0,"dashboard_modified":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--rollback",action="store_true")
    args=parser.parse_args()
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    check(bool(token),"Run only in authorized Home Assistant terminal")
    host,port,path=(("supervisor",80,"/core/websocket")
                    if os.environ.get("SUPERVISOR_TOKEN") else
                    ("homeassistant",8123,"/api/websocket"))
    from install_standard_markdown_dashboard import HASocket
    with HASocket(host,port,token,path) as ws:
        output=rollback(ws) if args.rollback else run(ws,args.apply)
    print(json.dumps(output,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    try:main()
    except Exception as error:
        print(json.dumps({"result":"refused","error_type":type(error).__name__,
                          "robot_commands":0}),flush=True)
        raise SystemExit(2)

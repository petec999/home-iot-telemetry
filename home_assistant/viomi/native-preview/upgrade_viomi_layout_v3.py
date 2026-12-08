#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Viomi layout V3: large named floor maps, compact status, no masonry.

Exactly replace the installed V2 overview and add one separate source-image
subview. Keep two previously installed archival floor subviews unchanged.
No robot commands, no saved-map writes, no custom JS, no MQTT publishes.
Default: read-only dry-run. --apply: guarded HA Lovelace WebSocket update,
0600 full-dashboard backup and verification. --rollback: strict exact restore.
"""
from __future__ import annotations

import argparse
import copy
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

V2_SHA="2aa2027c8c1b09e4141cafc77acaa2b014033163c98a89c4efd55aa75c051601"
V2_FILENAME="upgrade_viomi_maps_dashboard.py"
LIVE_PATH="viomi-mapa-biezaca"
FORMAT="viomi-native-layout-v3-backup-v1"
BACKUP_NAME=re.compile(r"viomi-layout-v3-[0-9]{10,18}-[a-f0-9]{12}\.json\Z")

def require(ok,msg):
    if not ok: raise ValueError(msg)

def load_v2():
    path=Path(__file__).resolve().with_name(V2_FILENAME)
    require(path.is_file() and not path.is_symlink() and
            path.stat().st_nlink==1 and 10000<=path.stat().st_size<=100000,
            "Missing unsafe or modified V2 companion")
    require(hashlib.sha256(path.read_bytes()).hexdigest()==V2_SHA,
            "Pinned V2 companion SHA-256 mismatch")
    spec=importlib.util.spec_from_file_location("_viomi_verified_v2",path)
    require(spec is not None and spec.loader is not None,
            "Unable to load reviewed V2 module")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

v2=load_v2()

def overview(board,source_link=None):
    """Native panel view: exactly one vertical stack, predictable full width."""
    link="[**Oryginalny panel Odkurzacz**]("+source_link+")" if source_link else ""
    footer=("### Więcej\n"
            "[**Zobacz podgląd źródłowy**](/"+board+"/"+LIVE_PATH+")"
            "  ·  "+link if link else
            "### Więcej\n[**Zobacz podgląd źródłowy**](/"+board+"/"+LIVE_PATH+")")
    body=[
        {"type":"markdown","content":
         "## Viomi V8 — mapy kondygnacji\n"
         "Wybierz mapę, aby otworzyć duży widok. "
         "Kopie zawierają nazwy pomieszczeń, ale nie są mapami sterowania."},
        {"type":"grid","columns":2,"square":False,
         "cards":[v2.picture("parter",board),v2.picture("pietro",board)]},
        {"type":"grid","columns":2,"square":False,"cards":[
            {"type":"vertical-stack","cards":[
                {"type":"entities","title":"Robot — stan",
                 "show_header_toggle":False,
                 "entities":[
                     {"type":"simple-entity","entity":"vacuum.viomi_v8_local",
                      "name":"Odkurzacz"},
                     {"entity":"sensor.viomi_v8_local_battery",
                      "name":"Bateria"},
                     {"entity":"sensor.viomi_v8_local_charging",
                      "name":"Ładowanie"},
                     {"entity":"sensor.viomi_v8_local_has_map",
                      "name":"Mapa w pamięci"}]},
                {"type":"markdown","content":footer+
                 "\n\nObraz źródłowy może być opóźniony."},
            ]},
            {"type":"vertical-stack","cards":[copy.deepcopy(v2.original.CARD)]},
        ]},
    ]
    return {"title":v2.TITLE,"path":v2.VPATH,"icon":v2.ICON,
            "type":"panel","cards":[{"type":"vertical-stack","cards":body}]}

def source_view(board):
    """Keep the big stale source picture off the main floor-map gallery."""
    return {"title":"Viomi — obraz źródłowy",
            "path":LIVE_PATH,"subview":True,
            "back_path":"/"+board+"/"+v2.VPATH,
            "type":"panel","cards":[{"type":"vertical-stack","cards":[
                {"type":"markdown",
                 "entity_id":[v2.LIVE],
                 "content":"## Obraz źródłowy Viomi\n"
                           "Ten obraz **może być opóźniony**. "
                           "Pozycja robota na obrazie nie dowodzi jego "
                           "aktualnej lokalizacji ani kondygnacji.\n\n"
                           "Znacznik obrazu: "
                           "{{ states('image.salon_mi_robot_vacuum_mop_p_live_map') }}"},
                {"type":"picture","image_entity":v2.LIVE,
                 "alt_text":"Mapa źródłowa może być nieaktualna",
                 "tap_action":{"action":"none"},
                 "hold_action":{"action":"none"}},
                {"type":"markdown","content":
                 "[**Powrót do map kondygnacji**](/"+board+"/"+v2.VPATH+")"},
            ]}]}

def proposed(before,index,path):
    require(type(before) is dict and type(before.get("views")) is list
            and "strategy" not in before,"Not an editable storage dashboard")
    board=v2.board_name(path)
    old=v2.gallery_view(v2.navigation(before,index,path),board)
    new=overview(board,v2.navigation(before,index,path))
    main=[(i,x) for i,x in enumerate(before["views"])
          if type(x) is dict and x.get("path")==v2.VPATH]
    source=[(i,x) for i,x in enumerate(before["views"])
            if type(x) is dict and x.get("path")==LIVE_PATH]
    require(len(main)==1 and len(source)<=1,
            "Ambiguous gallery or source-image view")
    i,current=main[0]
    # Require the saved-floor subviews to be pristine; never rewrite them.
    for floor in ("parter","pietro"):
        expected=v2.full_map_subview(floor,board)
        matches=[x for x in before["views"] if type(x) is dict and
                 x.get("path")==v2.SUBVIEWS[floor]]
        require(len(matches)==1 and matches[0]==expected,
                "Saved floor subview changed or missing; refusing")
    if current==new:
        require(len(source)==1 and source[0][1]==source_view(board),
                "Partially modified layout V3")
        return copy.deepcopy(before),False
    require(current==old,
            "Existing V2 overview was modified; refusing to overwrite")
    require(not source and len(before["views"])<80,
            "Live source view path occupied or limit exceeded")
    after=copy.deepcopy(before)
    after["views"][i]=new
    after["views"].append(source_view(board))
    return after,True

def write_backup(data):
    directory=v2.BACKUPS
    require(directory.is_dir() and not directory.is_symlink() and
            stat.S_IMODE(directory.stat().st_mode)==0o700,
            "Expected private V2 backup folder missing")
    filename="viomi-layout-v3-"+str(int(time.time()))+"-"+secrets.token_hex(6)+".json"
    record=v2.original.canonical(data)
    require(len(record)<=v2.original.MAX_MESSAGE,
            "Oversize dashboard backup")
    path=directory/filename
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|
               getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"wb") as stream:
        stream.write(record);stream.flush();os.fsync(stream.fileno())
    handle=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(handle)
    finally:os.close(handle)
    return filename

def apply(ws,approved=False):
    path,index,before=v2.target_robot(ws)
    after,change=proposed(before,index,path)
    meta={"dashboard":path if path is not None else "default",
          "view_path":v2.VPATH,"new_subview":LIVE_PATH,
          "robot_commands":0,"floor_control_changed":False,
          "map_files_modified":False,"custom_js_modified":False}
    if not change:
        return {**meta,"result":"already_installed"}
    if not approved:
        return {**meta,"result":"dry_run"}
    v2.validate_media()
    require(ws.call("lovelace/config",url_path=path)==before,
            "Dashboard changed concurrently")
    name=write_backup({
        "format":FORMAT,"dashboard":path,"before":before,
        "before_sha256":v2.original.digest(before),
        "after_sha256":v2.original.digest(after),
        "original_view_path":before["views"][index].get("path"),
    })
    try:
        v2.original.save(ws,path,after)
        require(ws.call("lovelace/config",url_path=path)==after,
                "HA did not confirm updated dashboard")
    except BaseException:
        try:
            if ws.call("lovelace/config",url_path=path)==after:
                v2.original.save(ws,path,before)
        except BaseException: pass
        raise
    return {**meta,"result":"installed","backup_filename":name}

def rollback(ws,name):
    require(type(name) is str and BACKUP_NAME.fullmatch(name) is not None,
            "Invalid V3 backup filename")
    file=v2.BACKUPS/name
    require(file.is_file() and not file.is_symlink() and
            file.stat().st_nlink==1 and
            0<file.stat().st_size<=v2.original.MAX_MESSAGE,
            "Missing or unsafe V3 backup")
    record=json.loads(file.read_bytes())
    require(type(record) is dict and record.get("format")==FORMAT and
            type(record.get("before")) is dict and
            record.get("before_sha256")==v2.original.digest(record["before"]),
            "Unexpected V3 backup content")
    path=record.get("dashboard")
    require(path is None or type(path) is str and len(path)<=90,
            "Unexpected dashboard in backup")
    before=record["before"]
    indexes=[i for i,v in enumerate(before["views"])
             if type(v) is dict and
             v.get("path")==record.get("original_view_path") and
             v.get("path")!=v2.VPATH and
             v2.original.references_vacuum(v)]
    require(len(indexes)==1,
            "No unique original Odkurzacz view in backup")
    expected,change=proposed(before,indexes[0],path)
    require(change and
            v2.original.digest(expected)==record.get("after_sha256"),
            "Backup is not an exact V2 to V3 transition")
    require(ws.call("lovelace/config",url_path=path)==expected,
            "Dashboard modified after V3 install; refusing to overwrite")
    v2.original.save(ws,path,before)
    require(ws.call("lovelace/config",url_path=path)==before,
            "Rollback not verified")
    return {"result":"rolled_back","backup_filename":name,
            "robot_commands":0,"map_files_modified":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--apply",action="store_true")
    modes.add_argument("--rollback",metavar="BACKUP_FILENAME")
    modes.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:
        require(v2.original.CARD["type"]=="markdown",
                "Original reviewed advisory missing")
        print("PASS: verified, pinned V2 and V1 modules loaded with python -I")
        return 0
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    require(type(token) is str and bool(token),
            "No HA API token available")
    host,port,path=("supervisor",80,"/core/websocket") if os.environ.get(
        "SUPERVISOR_TOKEN") else ("homeassistant",8123,"/api/websocket")
    with v2.lock():
        with v2.original.HASocket(host,port,token,path) as ws:
            result=(rollback(ws,args.rollback) if args.rollback else
                    apply(ws,args.apply))
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))
    return 0

if __name__=="__main__":
    try:sys.exit(main())
    except (OSError,ValueError,RuntimeError,TimeoutError,
            BlockingIOError,v2.original.RemoteError) as err:
        reason=str(err) if isinstance(err,ValueError) else type(err).__name__
        sys.stderr.write("ERROR: "+reason[:160]+"\n")
        sys.exit(2)

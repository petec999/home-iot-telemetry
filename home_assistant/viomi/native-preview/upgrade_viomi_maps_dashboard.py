#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Upgrade ONLY the owner-created native Viomi archive dashboard view to maps.

One-shot user-operated official HA WebSocket Lovelace config/save update.
Adds a two-floor native Picture gallery, a separate (potentially stale) source
image, read-only robot status and the PREVIOUS, fully guarded Markdown proof.
Leaves the actual vacuum card, Floor Control and map files untouched.

- No SSH to Viomi, shell commands, custom JS, robot controls or MQTT writes.
- --dry-run is default. --apply requires the exact original markdown view.
- One local full-dashboard 0600 backup, readback verification, safe rollback.
- Any unknown view contents / multiple dashboard candidates => refuse.
"""
from __future__ import annotations

import argparse
import copy
import fcntl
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

# Python -I deliberately removes the script directory from sys.path.
# Load ONLY the reviewed companion from the same directory after verifying
# its exact SHA-256; do not disable isolated mode or accept arbitrary paths.
COMPANION_SHA256="e2db140ccf9456fd4a8de62eef700b4f98482c2356d8b8c78cc1eaaca0c1437b"

def load_verified_companion():
    helper=Path(__file__).resolve().with_name(
        "install_standard_markdown_dashboard.py")
    if (not helper.is_file() or helper.is_symlink() or
            helper.stat().st_nlink!=1 or
            not 10000<=helper.stat().st_size<=100000):
        raise ValueError("Verified companion module missing or unsafe")
    if hashlib.sha256(helper.read_bytes()).hexdigest()!=COMPANION_SHA256:
        raise ValueError("Verified companion SHA-256 mismatch; abort")
    spec=importlib.util.spec_from_file_location(
        "_viomi_verified_markdown_dashboard", helper)
    if spec is None or spec.loader is None:
        raise ValueError("Companion import loader unavailable")
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

original=load_verified_companion()

ROOT=Path("/config/viomi-map-manager")
LOCK=ROOT/"viomi-maps-dashboard-upgrade.lock"
BACKUPS=ROOT/"markdown-dashboard-backups"
BACKUP_NAME=re.compile(r"viomi-maps-layout-[0-9]{10,18}-[a-f0-9]{12}\.json\Z")
FORMAT="viomi-native-map-gallery-dashboard-v2-backup-v1"
TITLE="Viomi — mapy"
ICON="mdi:floor-plan"
VPATH=original.CARD_ID  # retain current /lovelace/viomi-archiwum URL
MAP_BASE="media-source://media_source/local/viomi-native-preview/"
MAP_DIR=Path("/media/viomi-native-preview")
SAVED={
    "parter":"saved-parter-named.png",
    "pietro":"saved-pietro-named.png",
}
SUBVIEWS={"parter":"viomi-mapa-parter","pietro":"viomi-mapa-pietro"}
LIVE="image.salon_mi_robot_vacuum_mop_p_live_map"

def require(ok, message):
    if not ok: raise ValueError(message)

def validate_media():
    """Only stat/read a PNG signature: never alter archive/source map bytes."""
    for floor,filename in SAVED.items():
        path=MAP_DIR/filename
        require(path.is_file() and not path.is_symlink() and
                path.stat().st_nlink==1 and
                1000<=path.stat().st_size<=2*1024*1024,
                "Known saved "+floor+" map PNG missing or unsafe")
        with path.open("rb") as stream:
            require(stream.read(8)==b"\x89PNG\r\n\x1a\n",
                    "Known saved "+floor+" image has invalid signature")

def navigation(config, index, dashboard):
    """Navigate ONLY to the verified pre-existing robot view, never vacuum API."""
    source=config["views"][index]
    slug=source.get("path")
    if type(slug) is not str or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,80}",slug):
        return None
    board=dashboard if dashboard is not None else "lovelace"
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,80}",board):
        return None
    return "/"+board+"/"+slug

def board_name(dashboard):
    board=dashboard if dashboard is not None else "lovelace"
    require(type(board) is str and
            re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,80}",board) is not None,
            "Unsupported dashboard URL path")
    return board

def picture_card(floor,board,clickable=False):
    name="Parter" if floor=="parter" else "Piętro"
    card={
        "type":"picture",
        "image":MAP_BASE+SAVED[floor],
        "alt_text":name+" — zapisana, opisana mapa Viomi; bez sterowania",
        "tap_action":{"action":"navigate",
                      "navigation_path":"/"+board+"/"+SUBVIEWS[floor]}
                     if clickable else {"action":"none"},
        "hold_action":{"action":"none"},
    }
    return card

def picture(floor,board):
    name="Parter" if floor=="parter" else "Piętro"
    return {
        "type":"vertical-stack","cards":[
            {"type":"markdown",
             "content":"### "+name+
                       "\nDotknij mapy, aby powiększyć. Kopia, bez sterowania."},
            picture_card(floor,board,True),
        ],
    }

def full_map_subview(floor,board):
    name="Parter" if floor=="parter" else "Piętro"
    other="pietro" if floor=="parter" else "parter"
    return {
        "title":"Viomi — "+name,
        "path":SUBVIEWS[floor],
        "subview":True,
        "back_path":"/"+board+"/"+VPATH,
        "type":"panel",
        "cards":[{"type":"vertical-stack","cards":[
            {"type":"markdown","content":"## "+name+
             "\nArchiwalna mapa z podpisami pokojów. "
             "**Nie potwierdza aktywnego piętra ani nie steruje robotem.**"},
            picture_card(floor,board,False),
            {"type":"grid","columns":2,"square":False,"cards":[
                {"type":"button","name":"Wróć do map Viomi","icon":"mdi:arrow-left",
                 "tap_action":{"action":"navigate",
                               "navigation_path":"/"+board+"/"+VPATH}},
                {"type":"button","name":"Zobacz "+("piętro" if other=="pietro" else "parter"),
                 "icon":"mdi:floor-plan",
                 "tap_action":{"action":"navigate",
                               "navigation_path":"/"+board+"/"+SUBVIEWS[other]}},
            ]},
        ]}],
    }

def gallery_view(navigate=None,dashboard="lovelace"):
    """Deliberately ordinary HA cards; no custom frontend code or map commands."""
    cards=[
        {"type":"markdown","content":
         "## Mapy Viomi V8\nParter i piętro z prywatnych, zapisanych kopii. "
         "Nazwy pokojów są naniesione na obrazach. **Nie są to mapy sterowania.**"},
        {"type":"grid","columns":2,"square":False,
         "cards":[picture("parter",board_name(dashboard)),
                  picture("pietro",board_name(dashboard))]},
        {"type":"entities","title":"Robot — stan","show_header_toggle":False,
         "entities":[
             {"type":"simple-entity","entity":"vacuum.viomi_v8_local",
              "name":"Odkurzacz"},
             {"entity":"sensor.viomi_v8_local_battery","name":"Bateria"},
             {"entity":"sensor.viomi_v8_local_charging","name":"Ładowanie"},
             {"entity":"sensor.viomi_v8_local_has_map","name":"Mapa w pamięci"},
         ]},
        {"type":"markdown","content":
         "### Bieżący obraz z integracji\n"
         "Obraz może być opóźniony. Ikona robota na nim **nie dowodzi "
         "aktualnej pozycji** — szczególnie po powrocie do ładowarki."},
        {"type":"picture",
         "image_entity":LIVE,
         "alt_text":"Obraz mapy z integracji Viomi, potencjalnie opóźniony",
         "tap_action":{"action":"none"},
         "hold_action":{"action":"none"}},
        # Keep the original, exactly reviewed non-actionable status proof.
        copy.deepcopy(original.CARD),
    ]
    if navigate is not None:
        cards.append({
            "type":"button","name":"Przejdź do oryginalnego panelu Odkurzacz",
            "icon":"mdi:robot-vacuum",
            "tap_action":{"action":"navigate","navigation_path":navigate},
            "hold_action":{"action":"none"},
        })
    return {"title":TITLE,"path":VPATH,"icon":ICON,"cards":cards}

def locate(config):
    require(type(config) is dict and type(config.get("views")) is list,
            "Unsupported dashboard format")
    hits=[(i,x) for i,x in enumerate(config["views"]) if type(x) is dict and
          (x.get("path")==VPATH or x.get("title")==original.TITLE or
           x.get("title")==TITLE)]
    require(len(hits)==1,"Expected exactly one existing Viomi archive view")
    i,v=hits[0]
    require(v.get("path")==VPATH,"Viomi archive path unexpectedly changed")
    return i,v

def prepared(config,source_index,dashboard):
    """Replace only the original archive tab and append two full-page subviews."""
    where,current=locate(config)
    board=board_name(dashboard)
    desired=gallery_view(navigation(config,source_index,dashboard),board)
    detail=[full_map_subview(floor,board) for floor in ("parter","pietro")]
    found=[(i,x) for i,x in enumerate(config["views"]) if type(x) is dict and
           (x.get("path") in SUBVIEWS.values() or
            x.get("title") in ("Viomi — Parter","Viomi — Piętro"))]
    if current==desired:
        require(len(found)==2 and [x for i,x in found]==detail,
                "Archive gallery subviews missing or changed; no overwrite")
        return copy.deepcopy(config),False
    require(current==original.new_view(),
            "Archive view was manually altered; refuse to overwrite")
    require(not found and len(config["views"])<=78,
            "Subview path/title occupied or dashboard too large")
    after=copy.deepcopy(config)
    after["views"][where]=desired
    after["views"].extend(detail)
    return after,True

def lock():
    require(ROOT.is_dir() and not ROOT.is_symlink() and not LOCK.is_symlink(),
            "Invalid private project root/lock")
    handle=LOCK.open("a")
    fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    return handle

def backup(data):
    require(BACKUPS.is_dir() or not BACKUPS.exists(),
            "Unknown backup destination")
    if not BACKUPS.exists():
        BACKUPS.mkdir(mode=0o700)
    require(BACKUPS.is_dir() and not BACKUPS.is_symlink() and
            stat.S_IMODE(BACKUPS.stat().st_mode)==0o700,
            "Unsafe backup directory or permissions")
    name="viomi-maps-layout-"+str(int(time.time()))+"-"+secrets.token_hex(6)+".json"
    path=BACKUPS/name
    payload=original.canonical(data)
    require(len(payload)<=original.MAX_MESSAGE,"Dashboard backup too large")
    flags=os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,"O_NOFOLLOW",0)
    fd=os.open(path,flags,0o600)
    with os.fdopen(fd,"wb") as stream:
        stream.write(payload);stream.flush();os.fsync(stream.fileno())
    handle=os.open(BACKUPS,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(handle)
    finally:os.close(handle)
    return path

def target_robot(ws, path=None, view=None):
    """Select uniquely the ORIGINAL vacuum view, not the new read-only gallery.

    The gallery deliberately also displays the vacuum entity as status. It
    must never be treated as an additional source robot panel on re-runs.
    """
    explicit=path is not None
    if path=="default":
        path=None
    paths=[path] if explicit else original.dashboard_paths(ws)
    matches=[]
    for p in paths[:48]:
        try:
            config=ws.call("lovelace/config",url_path=p)
        except original.RemoteError:
            continue
        if type(config) is not dict or type(config.get("views")) is not list:
            continue
        if "strategy" in config:
            continue
        for index,candidate in enumerate(config["views"]):
            if type(candidate) is not dict or candidate.get("path")==VPATH:
                continue
            if view is not None and candidate.get("path")!=view and candidate.get("title")!=view:
                continue
            if original.references_vacuum(candidate):
                matches.append((p,index,config))
    if not explicit:
        matches=[item for item in matches
                 if not (item[0] is None and
                         any(other[0]=="lovelace" and other[1]==item[1]
                             and other[2]==item[2] for other in matches))]
    require(len(matches)==1,
            "Expected one original Viomi view; use --dashboard/--view to select")
    return matches[0]

def upgrade(ws,dashboard=None,view=None,apply=False):
    p,source_index,before=target_robot(ws,dashboard,view)
    after,changed=prepared(before,source_index,p)
    report={
        "result":"dry_run","dashboard":p if p is not None else "default",
        "source_view":str(before["views"][source_index].get("title",""))[:80],
        "updated_view_path":VPATH,
        "named_maps":list(SAVED),
        "card_count":len(gallery_view(navigation(before,source_index,p),board_name(p))["cards"]),
        "full_map_subviews":list(SUBVIEWS.values()),
        "changes_to_robot":False,"changes_to_floor_control":False,
        "changes_to_js_card":False,
    }
    if not changed:
        report["result"]="already_installed"
        return report
    if not apply:
        return report
    validate_media()
    require(ws.call("lovelace/config",url_path=p)==before,
            "Dashboard changed while preparing upgrade")
    path=backup({
        "format":FORMAT,"dashboard":p,
        "source_view_title":before["views"][source_index].get("title"),
        "source_view_path":before["views"][source_index].get("path"),
        "before":before,"before_sha256":original.digest(before),
        "after_sha256":original.digest(after),
        "updated_view_path":VPATH,
    })
    try:
        original.save(ws,p,after)
        require(ws.call("lovelace/config",url_path=p)==after,
                "Dashboard update not confirmed")
    except BaseException:
        try:
            live=ws.call("lovelace/config",url_path=p)
            if live==after:
                original.save(ws,p,before)
        except BaseException:
            pass
        raise
    return {**report,"result":"installed","backup_filename":path.name,
            "original_views_preserved":True,"subviews_added":2}

def rollback(ws,name):
    require(type(name) is str and BACKUP_NAME.fullmatch(name) is not None,
            "Invalid backup name")
    path=BACKUPS/name
    require(path.is_file() and not path.is_symlink() and
            path.stat().st_nlink==1 and 0<path.stat().st_size<=original.MAX_MESSAGE,
            "Missing or unsafe backup")
    data=json.loads(path.read_bytes())
    require(type(data) is dict and data.get("format")==FORMAT and
            data.get("updated_view_path")==VPATH and
            type(data.get("before")) is dict and
            data.get("before_sha256")==original.digest(data["before"]),
            "Unexpected backup contents")
    p=data.get("dashboard")
    require(p is None or type(p) is str and len(p)<=90,
            "Unexpected dashboard identifier")
    before=data["before"]
    require(locate(before)[1]==original.new_view(),
            "Backup is not the expected old archive view")
    source_index=None
    for i,v in enumerate(before["views"]):
        if type(v) is dict and (v.get("title"),v.get("path"))==(
            data.get("source_view_title"),data.get("source_view_path")):
            require(source_index is None,"Ambiguous source view in backup")
            source_index=i
    require(source_index is not None and
            original.references_vacuum(before["views"][source_index]),
            "Backup does not contain original Viomi view")
    expected,changed=prepared(before,source_index,p)
    require(changed and original.digest(expected)==data.get("after_sha256"),
            "Backup does not describe this exact layout upgrade")
    live=ws.call("lovelace/config",url_path=p)
    require(live==expected,
            "Dashboard changed after install; rollback would overwrite changes")
    original.save(ws,p,before)
    require(ws.call("lovelace/config",url_path=p)==before,
            "Dashboard rollback not verified")
    return {"result":"rolled_back","dashboard":p if p is not None else "default",
            "backup_filename":name,"robot_commands":0,"floor_control_unchanged":True}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--apply",action="store_true",
                       help="Replace the exact old Markdown view with the new map gallery")
    modes.add_argument("--rollback",metavar="BACKUP_FILENAME",
                       help="Restore only if the dashboard is unchanged since upgrade")
    parser.add_argument("--dashboard",metavar="URL_PATH",
                        help="Dashboard with Viomi; default: auto-detect")
    parser.add_argument("--view",metavar="VIEW_PATH_OR_TITLE",
                        help="Disambiguate the original robot view")
    args=parser.parse_args()
    require(not (args.rollback and (args.dashboard or args.view)),
            "Rollback target comes only from the verified backup")
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    require(bool(token),"Missing HA token in shell environment")
    host,port,path=("supervisor",80,"/core/websocket") if os.environ.get(
        "SUPERVISOR_TOKEN") else ("homeassistant",8123,"/api/websocket")
    with lock():
        with original.HASocket(host,port,token,path) as ws:
            result=(rollback(ws,args.rollback) if args.rollback else
                    upgrade(ws,args.dashboard,args.view,args.apply))
    print(json.dumps(result,sort_keys=True,ensure_ascii=False))
    return 0

if __name__=="__main__":
    try:sys.exit(main())
    except (ValueError,OSError,RuntimeError,BlockingIOError,original.RemoteError) as err:
        reason=(str(err) if isinstance(err,ValueError) else
                "Exception "+type(err).__name__)
        sys.stderr.write("ERROR: "+reason[:180]+"\n")
        sys.exit(2)

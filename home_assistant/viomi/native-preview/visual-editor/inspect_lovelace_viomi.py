#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only inventory of Viomi Lovelace resource and dashboard locations.

Never prints dashboard contents, private room names, token, or any map data.
Does not write, restart Home Assistant, or communicate with the vacuum.
"""
from __future__ import annotations

import json
import os
import re

from install_standard_markdown_dashboard import HASocket, RemoteError

EDITOR_RESOURCE="/local/viomi/viomi-visual-editor.js"
LEGACY_RESOURCE="/local/viomi/viomi-room-map.js"
VIEWS_LIMIT=60
PATH_LIMIT=50


def safe_path(x):
    return isinstance(x,str) and 1<=len(x)<=90 and re.fullmatch(r"[a-z0-9_-]+",x) is not None


def inspect(ws):
    """Return bounded, non-sensitive metadata. All requests are read-only."""
    try:
        dashboards=ws.call("lovelace/dashboards/list")
    except RemoteError:
        dashboards=[]
    if not isinstance(dashboards,list):
        dashboards=[]
    info={}
    for item in dashboards[:PATH_LIMIT]:
        if not isinstance(item,dict) or not safe_path(item.get("url_path")):
            continue
        path=item["url_path"]
        info[path]={
            "sidebar":item.get("show_in_sidebar") is True,
            "mode":item.get("mode","unknown"),
        }

    try:
        panels=ws.call("get_panels")
    except RemoteError:
        panels={}
    if isinstance(panels,dict):
        for path,item in list(panels.items())[:PATH_LIMIT]:
            if safe_path(path) and isinstance(item,dict) and item.get("component_name")=="lovelace":
                old=info.setdefault(path,{"sidebar":False,"mode":"unknown"})
                old["sidebar"]=item.get("show_in_sidebar") is True

    resources=ws.call("lovelace/resources")
    if not isinstance(resources,list):
        raise ValueError("Unexpected Lovelace resource data")
    resource_info={}
    for prefix,name in ((EDITOR_RESOURCE,"editor"),(LEGACY_RESOURCE,"room_map")):
        matches=[r for r in resources if isinstance(r,dict) and
                 isinstance(r.get("url"),str) and
                 r["url"].split("?",1)[0]==prefix]
        resource_info[name]={
            "count":len(matches),
            "version":matches[0]["url"].split("?",1)[1][:110] if len(matches)==1 and
                      "?" in matches[0]["url"] else None,
            "module":len(matches)==1 and
                     matches[0].get("type",matches[0].get("res_type"))=="module"
        }

    # Try default and named dashboards, never leak unrelated view configs.
    paths=[None]
    for path in ["lovelace",*sorted(info)]:
        if path not in paths:
            paths.append(path)
    matches=[]
    for path in paths[:PATH_LIMIT]:
        try:
            config=ws.call("lovelace/config",url_path=path)
        except RemoteError:
            continue
        if not isinstance(config,dict) or not isinstance(config.get("views"),list):
            continue
        hits=[]
        for index,view in enumerate(config["views"][:VIEWS_LIMIT]):
            if not isinstance(view,dict):
                continue
            # Content is only scanned in memory, never printed in the report.
            content=json.dumps(view,ensure_ascii=True,sort_keys=True)
            if "viomi" not in content.lower():
                continue
            path_value=view.get("path")
            hits.append({
                "view_index":index,
                "view_path":path_value if safe_path(path_value) else None,
                "contains_editor_card":"custom:viomi-visual-editor" in content,
                "contains_old_card":"custom:viomi-room-map" in content,
                "references_archive": "viomi-archiwum" in content or "saved-parter-named" in content,
            })
        if hits:
            item=info.get(path) if path is not None else None
            matches.append({
                "dashboard":path or "default",
                "sidebar":item["sidebar"] if item else None,
                "mode":item["mode"] if item else "unknown",
                "view_count":len(config["views"]),
                "viomi_views":hits,
            })
    # Collapse the alias of default Lovelace when both point to the same views.
    if any(v["dashboard"]=="lovelace" for v in matches):
        named=next(v for v in matches if v["dashboard"]=="lovelace")
        matches=[v for v in matches if v["dashboard"]!="default" or
                 v["viomi_views"]!=named["viomi_views"]]
    return {"read_only":True,"robot_commands":0,"dashboard_writes":0,
            "resource_writes":0,"resources":resource_info,
            "dashboards":matches[:16],
            "dashboard_count_metadata":len(info),
            "viomi_dashboard_count":len(matches)}


def main():
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    if not token:
        raise ValueError("HA token not available in authorized terminal")
    host,port,path=(("supervisor",80,"/core/websocket")
                    if os.environ.get("SUPERVISOR_TOKEN")
                    else ("homeassistant",8123,"/api/websocket"))
    with HASocket(host,port,token,path) as ws:
        output=inspect(ws)
    print(json.dumps(output,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        # Keep errors type-only; never echo private dashboards or auth.
        print(json.dumps({"state":"refused","error_type":type(exc).__name__}))
        raise SystemExit(2)

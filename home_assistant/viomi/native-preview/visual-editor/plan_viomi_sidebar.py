#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pure OFFLINE proposal for a Viomi menu in HA 2026 Lovelace.

No HA credentials, socket, network, filesystem writes, robot/map operations or
automatic installation. Requires a sanitized/approved *current* HA inventory
before its proposal can be used. Existing views and their cards are immutable.
"""
from __future__ import annotations

import copy
import re

RESOURCE_BASE="/local/viomi/viomi-visual-editor.js"
EDITOR_RESOURCE=RESOURCE_BASE+"?v=visual-editor-748ad81ef20c3b7"
EDITOR_CARD="custom:viomi-visual-editor"
NEW_DASHBOARD="viomi-v8"
NAME="Viomi"
ICON="mdi:robot-vacuum"
FLOORS={
    "parter":"saved-parter-named.png",
    "pietro":"saved-pietro-named.png",
}
MEDIA="media-source://media_source/local/viomi-native-preview/"
VIEW_NAMES=("Mapy","Edytor pomieszczeń","Sprzątanie")
SLUG=re.compile(r"[a-z0-9][a-z0-9_-]{0,80}\Z")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def slug(value):
    require(type(value) is str and SLUG.fullmatch(value) is not None,
            "Unverified dashboard/view path")
    return value


def extract_cards(view):
    """Only for offline validation, never return private card contents."""
    require(type(view) is dict and type(view.get("cards",[])) is list,
            "Malformed source view")
    require(len(view["cards"])<=100,"Unsafe view size")
    return view["cards"]


def source_link(dashboard, view):
    """Explicit, verified existing origin; no guess based on a title."""
    if dashboard is None or view is None:
        return None
    return "/"+slug(dashboard)+"/"+slug(view)


def view_summary(views):
    return [{"path":v["path"],"title":v["title"]}
            for v in views]


def map_view(existing_archive_link=None):
    text=("## Viomi — archiwalne mapy\n"
          "To kopie parteru i piętra, nie aktualna mapa nawigacyjna robota. "
          "Edycja nie daje uprawnień do sprzątania pokoi.")
    cards=[
        {"type":"markdown","content":text},
        {"type":"grid","columns":2,"square":False,"cards":[
            {"type":"picture","image":MEDIA+FLOORS[floor],
             "alt_text":f"Zapisana mapa: {floor}. Wyłącznie podgląd.",
             "tap_action":{"action":"none"},
             "hold_action":{"action":"none"}}
            for floor in ("parter","pietro")
        ]}
    ]
    if existing_archive_link:
        cards.append({"type":"button","name":"Otwórz istniejące archiwum",
                      "icon":"mdi:map","tap_action":{
                          "action":"navigate","navigation_path":existing_archive_link}})
    return {"title":"Mapy","path":"mapy","type":"panel","cards":[
        {"type":"vertical-stack","cards":cards}
    ]}


def editor_view():
    return {"title":"Edytor pomieszczeń","path":"edytor","type":"panel",
            "cards":[{"type":EDITOR_CARD}]}


def cleaning_view(existing_cleaning_link=None):
    cards=[
        {"type":"markdown","content":
            "## Sprzątanie Viomi\nBieżący raster może być nieaktualny. "
            "Ta zakładka nie wysyła poleceń sprzątania ani nie potwierdza piętra."},
        {"type":"picture","image_entity":"image.salon_mi_robot_vacuum_mop_p_live_map",
         "alt_text":"Potencjalnie nieaktualna bieżąca mapa",
         "tap_action":{"action":"none"},"hold_action":{"action":"none"}},
    ]
    if existing_cleaning_link:
        cards.append({"type":"button","name":"Otwórz istniejący panel Odkurzacz",
                      "icon":"mdi:robot-vacuum","tap_action":{
                          "action":"navigate","navigation_path":existing_cleaning_link}})
    return {"title":"Sprzątanie","path":"sprzatanie","type":"panel","cards":[
        {"type":"vertical-stack","cards":cards}
    ]}


def candidate(existing_archive_link=None, existing_cleaning_link=None):
    """Build NEW sidebar dashboard only, not a patch of existing dashboards."""
    return {"title":NAME,
            "url_path":NEW_DASHBOARD,
            "icon":ICON,
            "show_in_sidebar":True,
            "mode":"storage",
            "config":{"views":[map_view(existing_archive_link),editor_view(),
                               cleaning_view(existing_cleaning_link)]}}


def plan(inventory):
    """Fail closed on stale/missing resource or ambiguous existing Viomi items.

    inventory schema contains ONLY current sidebar metadata and paths,
    not secrets, labels, coordinates, room geometry or entire HA dashboards.
    """
    require(type(inventory) is dict and set(inventory)==
            {"resource_urls","dashboards","source_views","dashboard_views","robot_floor_unverified"},
            "Missing sanitized Lovelace inventory")
    require(inventory["robot_floor_unverified"] is True,
            "Navigation proof changed; manual review required")
    resources=inventory["resource_urls"]
    dashboards=inventory["dashboards"]
    sources=inventory["source_views"]
    require(type(resources) is list and len(resources)<=1000 and
            all(type(x) is str and len(x)<=256 for x in resources),
            "Invalid resource list")
    editor=[u for u in resources if u.split("?",1)[0]==RESOURCE_BASE]
    require(editor==[EDITOR_RESOURCE],
            "Corrected editor module resource version not registered (or duplicated)")
    require(type(dashboards) is list and len(dashboards)<=100 and
            all(type(x) is dict and set(x)=={"path","title","sidebar"}
                and type(x["title"]) is str and len(x["title"])<=100
                and type(x["sidebar"]) is bool and
                type(x["path"]) is str and SLUG.fullmatch(x["path"])
                for x in dashboards),
            "Invalid existing dashboards")
    require(len({x["path"] for x in dashboards})==len(dashboards),
            "Duplicate dashboard paths")
    require(type(sources) is dict and set(sources)==
            {"archive","cleaning"},"Unverified source views")
    known={x["path"] for x in dashboards}
    observed=inventory["dashboard_views"]
    require(type(observed) is dict and set(observed).issubset(known)
            and all(type(values) is list and len(values)<=100 and
                    all(type(v) is str and SLUG.fullmatch(v) for v in values)
                    and len(values)==len(set(values))
                    for values in observed.values()),
            "Invalid observed dashboard view paths")
    paths=[]
    for key in ("archive","cleaning"):
        entry=sources[key]
        require(entry is None or type(entry) is dict and
                set(entry)=={"dashboard","view"} and
                entry["dashboard"] in known and
                type(entry["view"]) is str and SLUG.fullmatch(entry["view"]) and
                entry["view"] in observed.get(entry["dashboard"],[]),
                "Invalid source view reference")
        if entry:
            paths.append(source_link(entry["dashboard"],entry["view"]))
        else:
            paths.append(None)
    require(NEW_DASHBOARD not in known,
            "viomi-v8 already exists: inspect it instead of overwriting")
    # If there is already any clearly Viomi-specific sidebar menu, reuse it
    # after checking actual structure rather than creating duplicate entries.
    require(not any(x["sidebar"] and (
           x["title"].lower().strip().startswith("viomi")
           or x["path"].startswith("viomi-")) for x in dashboards),
           "Viomi sidebar entry may exist; review it instead of duplicating")
    obj=candidate(paths[0],paths[1])
    require(len(obj["config"]["views"])==3 and
            [x["title"] for x in obj["config"]["views"]]==list(VIEW_NAMES),
            "Unexpected proposed dashboard")
    return {"status":"proposal_only","would_create":NEW_DASHBOARD,
            "show_in_sidebar":True,"would_modify_existing_dashboards":False,
            "would_modify_existing_cards":False,"robot_commands":0,
            "map_files_modified":False,"requires_fresh_live_verification":True,
            "resource_url":EDITOR_RESOURCE,
            "source_navigation_available":list(map(bool,paths)),
            "dashboard":obj}


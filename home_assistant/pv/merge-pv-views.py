#!/usr/bin/env python3
"""Merge the managed Grott PV view into the original PV view via Lovelace API."""
import argparse
import base64
import hashlib
import json
import os
import pathlib
import socket
import struct
import sys
import time
import urllib.error
import urllib.request

HOST = "supervisor"
BASE = "http://supervisor/core/api"

def token():
    value = os.environ.get("SUPERVISOR_TOKEN")
    if not value:
        raise RuntimeError("Run in HA Terminal & SSH (SUPERVISOR_TOKEN required)")
    return value

def api(path, body=None, method=None, missing_ok=False):
    req = urllib.request.Request(
        BASE + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"},
        method=method or ("GET" if body is None else "POST"),
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            raw = response.read().decode()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        if missing_ok and exc.code == 404:
            return None
        raise RuntimeError("HA REST " + path + ": HTTP " + str(exc.code)) from None

class WS:
    """Small standard-library RFC6455 client for the local Supervisor proxy."""
    def __init__(self):
        self.sock = socket.create_connection((HOST, 80), timeout=90)
        self.stream = self.sock.makefile("rb")
        key = base64.b64encode(os.urandom(16)).decode()
        headers = (
            "GET /core/websocket HTTP/1.1\r\nHost: supervisor\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + key + "\r\n\r\n"
        )
        self.sock.sendall(headers.encode())
        status = self.stream.readline().decode().strip()
        if not status.startswith("HTTP/1.1 101 "):
            self.close()
            raise RuntimeError("WebSocket handshake failed: " + status)
        response_headers = {}
        while True:
            line = self.stream.readline()
            if line == b"\r\n":
                break
            if not line:
                raise RuntimeError("Incomplete WebSocket handshake")
            k, _, v = line.decode().partition(":")
            response_headers[k.lower()] = v.strip()
        expected = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
        ).digest()).decode()
        if response_headers.get("sec-websocket-accept") != expected:
            raise RuntimeError("WebSocket handshake validation failed")
        first = self.recv_json()
        if first.get("type") == "auth_required":
            self.send_json({"type": "auth", "access_token": token()})
            first = self.recv_json()
        if first.get("type") != "auth_ok":
            raise RuntimeError("WebSocket authentication failed")
        self.request_id = 0

    def close(self):
        self.stream.close()
        self.sock.close()

    def exact(self, count):
        data = self.stream.read(count)
        if len(data) != count:
            raise RuntimeError("WebSocket connection closed")
        return data

    def send_frame(self, opcode, data):
        size = len(data)
        head = bytes([0x80 | opcode])
        if size < 126:
            head += bytes([0x80 | size])
        elif size <= 65535:
            head += bytes([0x80 | 126]) + struct.pack("!H", size)
        else:
            head += bytes([0x80 | 127]) + struct.pack("!Q", size)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def send_json(self, msg):
        self.send_frame(1, json.dumps(msg).encode())

    def recv_json(self):
        parts = bytearray()
        while True:
            first, second = self.exact(2)
            opcode = first & 0x0F
            size = second & 0x7F
            if size == 126:
                size = struct.unpack("!H", self.exact(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self.exact(8))[0]
            if size > 16 * 1024 * 1024:
                raise RuntimeError("WebSocket response too large")
            mask = self.exact(4) if second & 0x80 else None
            data = self.exact(size)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 9:
                self.send_frame(10, data)
                continue
            if opcode == 10:
                continue
            if opcode == 8:
                raise RuntimeError("WebSocket closed by HA")
            if opcode not in (0, 1):
                raise RuntimeError("Unexpected WebSocket frame")
            parts.extend(data)
            if first & 0x80:
                return json.loads(parts)

    def call(self, kind, **kwargs):
        self.request_id += 1
        rid = self.request_id
        self.send_json({"id": rid, "type": kind, **kwargs})
        while True:
            msg = self.recv_json()
            if msg.get("id") != rid:
                continue
            if msg.get("success") is not True:
                raise RuntimeError("WebSocket " + kind + " failed: " +
                                   str(msg.get("error", {}).get("code", "unknown")))
            return msg.get("result")


def read_dashboards(ws,root):
    raw=ws.call("lovelace/dashboards/list")
    if not isinstance(raw,list):
        raise RuntimeError("Unexpected dashboard list")
    result={}
    for d in raw:
        path=d.get("url_path")
        if not isinstance(path,str) or d.get("mode")!="storage" or path=="energy":
            continue
        try:
            cfg=ws.call("lovelace/config",url_path=path)
        except RuntimeError as exc:
            print("SKIP dashboard:",path,str(exc))
            continue
        if isinstance(cfg,dict) and isinstance(cfg.get("views"),list):
            result[path]=cfg
    # Older default dashboard can be absent from list. Confirm stored config exists.
    if "lovelace" not in result and (root/".storage/lovelace").is_file():
        try:
            cfg=ws.call("lovelace/config")
            if isinstance(cfg,dict) and isinstance(cfg.get("views"),list):
                result[None]=cfg
        except RuntimeError as exc:
            print("SKIP default dashboard:",str(exc))
    return result



import copy
import re
import unicodedata

MARKER = "PV telemetry / Grott"
MANAGED_PATH = "pv-telemetria"
PV_NAME = re.compile(r"(?:\bfotowoltaik\w*|\bsolar\w*|\bsolis\b|\bgrowatt\b|\bpv\b|\bprodukcja\s+energii\b)")
PV_ENTITY = re.compile(r"\bsensor\.(?:pv_audit_|pv_health_|solis_inverter_|vwhhd9u00p_|garaz_total_|produkcja_pv_|pv_produkcja_|sum_produkcja_chwilowa)[a-z0-9_]*\b")
ACTION_KEYS = {"tap_action", "hold_action", "double_tap_action", "features"}
WRAPPERS = {"vertical-stack", "horizontal-stack", "grid"}

def root_dir():
    for d in (pathlib.Path("/config"), pathlib.Path("/homeassistant")):
        if (d/".storage").is_dir():
            return d
    raise RuntimeError("HA configuration directory not accessible")

def normalize(value):
    text = unicodedata.normalize("NFKD", str(value).lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch)).replace("_"," ").replace("-"," ")

def all_cards(view):
    for c in view.get("cards", []):
        if isinstance(c,dict):
            yield c
    for section in view.get("sections",[]):
        if isinstance(section,dict):
            for c in section.get("cards",[]):
                if isinstance(c,dict):
                    yield c

def marker_in(view):
    return any(c.get("title")==MARKER for c in all_cards(view))

def refs(view):
    return set(PV_ENTITY.findall(json.dumps(view,ensure_ascii=False)))

def matches_title(view):
    return bool(PV_NAME.search(normalize(view.get("title","")+" "+str(view.get("path","")))))

def suitable(view):
    return (isinstance(view,dict) and not view.get("strategy")
        and not view.get("subview") and view.get("path")!="energy"
        and view.get("type") not in ("panel","sidebar") and not view.get("panel")
        and view.get("type","masonry") in ("masonry","sections"))

def choose(dashboards):
    locations=[(p,i,v) for p,cfg in dashboards.items()
               for i,v in enumerate(cfg.get("views",[])) if isinstance(v,dict)]
    managed=[(p,i,v) for p,i,v in locations if v.get("path")==MANAGED_PATH and marker_in(v)]
    if not managed:
        merged=[(p,i,v) for p,i,v in locations if marker_in(v)]
        if len(merged)==1:
            print("Already merged:",merged[0][0] or "lovelace",merged[0][2].get("title"))
            return None
        raise RuntimeError("No unique managed telemetry view found. No changes.")
    if len(managed)!=1:
        raise RuntimeError("Multiple managed PV views found. No changes.")
    sp,si,source=managed[0]
    if not suitable(source) or source.get("sections") or not source.get("cards"):
        raise RuntimeError("Managed view has unexpected layout. No changes.")
    # The previous installer created this view INSIDE the existing dashboard.
    # Do not silently relocate data to a different dashboard with different access rules.
    options=[]
    for p,i,v in locations:
        if p!=sp or i==si or not suitable(v):
            continue
        n=len(refs(v))
        if n>=2 and matches_title(v):
            options.append((p,i,v))
    if len(options)!=1:
        # A dashboard with only one other solar view may have a generic title.
        if not options:
            options=[(p,i,v) for p,i,v in locations if p==sp and i!=si and suitable(v)
                     and len(refs(v))>=3 and
                     any("solis" in e for e in refs(v)) and
                     any("growatt" in e or "garaz_total" in e or "vwhhd9u00p" in e for e in refs(v))]
        if len(options)!=1:
            for p,i,v in locations:
                if i==si and p==sp:
                    continue
                if refs(v) or matches_title(v):
                    print("CANDIDATE:",p or "lovelace",v.get("title"),"path=",v.get("path"),"PV refs=",len(refs(v)))
            raise RuntimeError("Cannot identify one existing PV view in the same dashboard; no changes.")
    tp,ti,target=options[0]
    # Restrictive per-view visibility must not be bypassed.
    if source.get("visible") and source.get("visible")!=target.get("visible"):
        raise RuntimeError("Different view visibility settings; no changes.")
    return sp,si,ti

def plain_entities(card):
    if not isinstance(card,dict) or card.get("type")!="entities" or ACTION_KEYS.intersection(card):
        return set()
    result=set()
    for r in card.get("entities",[]):
        if isinstance(r,str):
            result.add(r)
        elif isinstance(r,dict) and r.get("type") in (None,"simple-entity") and not ACTION_KEYS.intersection(r):
            if isinstance(r.get("entity"),str):
                result.add(r["entity"])
    return result

def plain_entity_id(row):
    if isinstance(row,str):
        return row
    if isinstance(row,dict) and row.get("type") in (None,"simple-entity") and not ACTION_KEYS.intersection(row):
        return row.get("entity")
    return None

def exact_key(card):
    return json.dumps(card,sort_keys=True,ensure_ascii=False,separators=(",",":"))

def nested_cards(card):
    yield card
    if card.get("type") in WRAPPERS:
        for c in card.get("cards",[]):
            if isinstance(c,dict):
                yield from nested_cards(c)

def merge_config(cfg,si,ti):
    result=copy.deepcopy(cfg)
    source=result["views"][si]
    target=result["views"][ti]
    existing=list(all_cards(target))
    exact={exact_key(c) for c in existing}
    overview_rows=set()
    for c in existing:
        for cc in nested_cards(c):
            overview_rows.update(plain_entities(cc))
    append=[]
    exact_removed=0
    rows_removed=0
    # Retain all original cards. Drop exact repeats, and redundant plain overview rows.
    # Diagnostic comparisons and histories are kept even when the same entity
    # appears elsewhere, because they provide a distinct context.
    for original in source["cards"]:
        if not isinstance(original,dict):
            append.append(original)
            continue
        c=copy.deepcopy(original)
        if exact_key(c) in exact:
            exact_removed+=1
            continue
        if c.get("type")=="entities" and c.get("title")=="Produkcja PV - teraz":
            kept=[]
            for row in c.get("entities",[]):
                e=plain_entity_id(row)
                if isinstance(e,str) and e in overview_rows:
                    rows_removed+=1
                    continue
                kept.append(row)
            c["entities"]=kept
            if not kept:
                continue
        append.append(c)
        exact.add(exact_key(c))
    if target.get("type")=="sections" or "sections" in target:
        sections=target.get("sections")
        if not isinstance(sections,list):
            raise RuntimeError("Unexpected sections layout")
        # Small logically grouped sections instead of flattening the original layout.
        for start in range(0,len(append),3):
            title="Telemetria PV" if start==0 else "Diagnostyka PV"
            sections.append({"type":"grid","cards":[
                {"type":"heading","heading":title,"heading_style":"title"}
            ]+append[start:start+3]})
    else:
        if not isinstance(target.get("cards"),list):
            raise RuntimeError("Unexpected cards layout")
        target["cards"].extend(append)
    if not marker_in(target):
        raise RuntimeError("Managed marker lost during merge")
    result["views"].pop(si)
    # Verify original view metadata and all original cards are retained.
    for c in existing:
        if not any(c==n for n in all_cards(target)):
            raise RuntimeError("Original card lost during merge")
    info={"moved_cards":len(append),"exact_duplicates":exact_removed,
          "duplicate_overview_rows":rows_removed,"target_title":target.get("title"),
          "target_path":target.get("path"),"removed_view":source.get("path")}
    return result,info

def self_test():
    marker={"type":"markdown","title":MARKER,"content":"test"}
    c1={"type":"entities","entities":["sensor.pv_audit_solis_ac_w","sensor.pv_audit_growatt_ac_w"]}
    c2={"type":"entities","title":"Produkcja PV - teraz","entities":[
        "sensor.pv_audit_solis_ac_w", "sensor.pv_audit_growatt_energy_today"]}
    chart={"type":"history-graph","entities":["sensor.pv_audit_solis_ac_w"]}
    managed={"path":MANAGED_PATH,"title":"Fotowoltaika - telemetria","cards":[marker,c1,c2,chart]}
    target={"title":"Solar","path":"solar","cards":[c1]}
    cfg={"views":[target,managed,{"title":"Pompa","cards":[]}]}
    assert choose({"lovelace":cfg})==("lovelace",1,0)
    new,info=merge_config(cfg,1,0)
    assert len(new["views"])==2 and len(cfg["views"])==3
    assert new["views"][0]["cards"]==[c1,marker,{"type":"entities","title":"Produkcja PV - teraz","entities":["sensor.pv_audit_growatt_energy_today"]},chart]
    assert info["exact_duplicates"]==1 and info["duplicate_overview_rows"]==1
    assert choose({"lovelace":new}) is None
    section_target={"title":"Solar","path":"solar","type":"sections","sections":[{"type":"grid","cards":[c1]}]}
    cfg2={"views":[managed,section_target]}
    new,info=merge_config(cfg2,0,1)
    assert len(new["views"])==1 and marker_in(new["views"][0])
    assert new["views"][0]["sections"][0]==section_target["sections"][0]
    assert new["views"][0]["path"]=="solar"
    print("PASS: merge tests for masonry and sections; original cards preserved")

def run(apply):
    root=root_dir()
    ws=WS()
    try:
        dashboards=read_dashboards(ws,root)
        loc=choose(dashboards)
        if loc is None:
            return
        path,si,ti=loc
        old=dashboards[path]
        new,info=merge_config(old,si,ti)
        print("PLAN:",json.dumps(info,ensure_ascii=False))
        if not apply:
            print("AUDIT ONLY; no changes made")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("pv-merge-"+str(time.time_ns())+".json")
        with backup.open("x") as f:
            json.dump({"dashboards":[{"url_path":path,"config":old}]},
                      f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        kwargs={"url_path":path} if path is not None else {}
        if ws.call("lovelace/config",**kwargs)!=old:
            raise RuntimeError("Dashboard edited concurrently; no changes.")
        ws.call("lovelace/config/save",config=new,**kwargs)
        actual=ws.call("lovelace/config",**kwargs)
        if actual!=new:
            # Do not overwrite any unexpected concurrent edit.
            raise RuntimeError("Dashboard save differs from plan. Backup available: "+str(backup))
        print("PASS: combined PV view saved and verified.")
        print("Open /"+(path or "lovelace")+"/"+str(info["target_path"] or ti))
        print("Refresh browser. No HA restart. Energy and entities unchanged.")
    finally:
        ws.close()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    try:
        self_test()
        if not args.self_test:
            run(args.apply)
    except Exception as exc:
        print("ERROR:",type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

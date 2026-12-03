#!/usr/bin/env python3
"""Unify displayed Solis PV power to W without altering native sensors or history."""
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
from collections import Counter

AC = "sensor.pv_audit_solis_ac_w"
SPECS = {
    "sensor.solis_inverter_pv_power": ("sensor.pv_audit_solis_dc_w","PV Audit Solis DC W"),
    "sensor.solis_inverter_pv1_power": ("sensor.pv_audit_solis_pv1_w","PV Audit Solis PV1 W"),
    "sensor.solis_inverter_pv2_power": ("sensor.pv_audit_solis_pv2_w","PV Audit Solis PV2 W"),
    "sensor.solis_inverter_pv3_power": ("sensor.pv_audit_solis_pv3_w","PV Audit Solis PV3 W"),
}
REPLACE = {source:dest for source,(dest,_) in SPECS.items()}
REPLACE["sensor.solis_inverter_load_power"] = AC
FLOW = "/config/config_entries/flow"
ACTIONS = {"tap_action","hold_action","double_tap_action","features"}
SIMPLE = {"entity","tile","sensor"}
WRAPPERS = {"vertical-stack","horizontal-stack","grid"}

def root_dir():
    for d in (pathlib.Path("/config"), pathlib.Path("/homeassistant")):
        if (d/".storage/core.config_entries").is_file() and (d/".storage/core.entity_registry").is_file():
            return d
    raise RuntimeError("HA registry not accessible")

def load_registries(root):
    entries=json.loads((root/".storage/core.config_entries").read_text())["data"]["entries"]
    registry=json.loads((root/".storage/core.entity_registry").read_text())["data"]["entities"]
    return {e["entry_id"]:e for e in entries},{e["entity_id"]:e for e in registry}

def specification(source, name):
    return {"name":name,"device_class":"power","unit_of_measurement":"W","state_class":"measurement",
        "state":"{{ (states('"+source+"') | float(0) * 1000) | round(1) }}",
        "additional_options":{"availability":"{{ is_number(states('"+source+"')) and state_attr('"+source+"','unit_of_measurement') == 'kW' }}"}}

def get_states():
    return {s["entity_id"]:s for s in api("/states")}

def unit(states,e):
    return states.get(e,{}).get("attributes",{}).get("unit_of_measurement")

def create_helper(spec,dest):
    r=api(FLOW,{"handler":"template","show_advanced_options":True})
    if r.get("type")!="menu" or "sensor" not in r.get("menu_options",[]):
        raise RuntimeError("Template sensor menu not offered")
    p=FLOW+"/"+r["flow_id"]
    r=api(p,{"next_step_id":"sensor"})
    if r.get("type")!="form":
        raise RuntimeError("Template sensor form not offered")
    r=api(p,spec)
    if r.get("type")!="create_entry":
        raise RuntimeError("Helper creation failed: "+str(r.get("errors",{})))
    for _ in range(15):
        state=api("/states/"+dest,missing_ok=True)
        if state and state.get("attributes",{}).get("unit_of_measurement")=="W":
            print("CREATED:",dest)
            return
        time.sleep(1)
    raise RuntimeError("Expected new helper not confirmed: "+dest)

def convert_entity(row,counts):
    if isinstance(row,str):
        if row in REPLACE:
            counts["references"]+=1
            return REPLACE[row]
        return row
    if not isinstance(row,dict):
        return row
    e=row.get("entity")
    if not isinstance(e,str) or e not in REPLACE:
        return row
    if row.get("type") not in (None,"simple-entity") or ACTIONS.intersection(row):
        return row
    if row.get("unit") not in (None,"kW","W"):
        return row
    row["entity"]=REPLACE[e]
    if row.get("unit")=="kW":
        row["unit"]="W"
    counts["references"]+=1
    return row

def convert_gauge(card,counts):
    if card.get("entity") not in REPLACE or ACTIONS.intersection(card):
        return
    if card.get("unit") not in (None,"kW","W"):
        return
    # Only migrate gauges with explicit bounds and known numeric thresholds.
    if not isinstance(card.get("max"),(int,float)) or isinstance(card.get("max"),bool):
        return
    if "min" in card and (not isinstance(card["min"],(int,float)) or isinstance(card["min"],bool)):
        return
    sev=card.get("severity",{})
    seg=card.get("segments",[])
    if not isinstance(sev,dict) or any(not isinstance(v,(int,float)) or isinstance(v,bool) for v in sev.values()):
        return
    if not isinstance(seg,list) or any(not isinstance(s,dict) or not isinstance(s.get("from"),(int,float)) or isinstance(s.get("from"),bool) for s in seg):
        return
    if card.get("unit")=="W":
        # Ambiguous preexisting override: do not modify scaling.
        return
    card["entity"]=REPLACE[card["entity"]]
    card["max"]*=1000
    if "min" in card:
        card["min"]*=1000
    for k in sev:
        sev[k]*=1000
    for s in seg:
        s["from"]*=1000
    if card.get("unit")=="kW":
        card["unit"]="W"
    counts["gauges"]+=1

def walk(card,counts):
    if not isinstance(card,dict):
        return
    typ=card.get("type")
    if typ in {"entities","glance"} and isinstance(card.get("entities"),list):
        card["entities"]=[convert_entity(r,counts) for r in card["entities"]]
        if card.get("title")=="Solis - stringi DC (lokalnie)":
            dc=SPECS["sensor.solis_inverter_pv_power"][0]
            refs=[r if isinstance(r,str) else r.get("entity") if isinstance(r,dict) else None for r in card["entities"]]
            if dc not in refs and SPECS["sensor.solis_inverter_pv1_power"][0] in refs:
                card["entities"].insert(0,{"entity":dc,"name":"Moc DC razem"})
                counts["dc_total"]+=1
    elif typ in SIMPLE and not ACTIONS.intersection(card) and not card.get("graph"):
        e=card.get("entity")
        if isinstance(e,str) and e in REPLACE and card.get("unit") in (None,"kW"):
            card["entity"]=REPLACE[e]
            if card.get("unit")=="kW":
                card["unit"]="W"
            counts["references"]+=1
    elif typ=="gauge":
        convert_gauge(card,counts)
    elif typ in WRAPPERS:
        for c in card.get("cards",[]):
            walk(c,counts)
    elif typ=="conditional":
        walk(card.get("card"),counts)
    # Do not change chart series, chart axes, custom cards, actions or conditions.

def transform(config):
    result=copy.deepcopy(config)
    counts=Counter()
    for view in result.get("views",[]):
        if not isinstance(view,dict) or view.get("strategy"):
            continue
        for parent in [view]+[s for s in view.get("sections",[]) if isinstance(s,dict)]:
            for card in parent.get("cards",[]):
                walk(card,counts)
    return result,counts

def self_test():
    raw="sensor.solis_inverter_pv1_power"
    dst=REPLACE[raw]
    original={"views":[{"path":"pv-telemetria","cards":[
        {"type":"entities","title":"Solis - stringi DC (lokalnie)","entities":[{"entity":raw,"name":"String 1 - moc"}]},
        {"type":"history-graph","entities":[raw]},
        {"type":"gauge","entity":raw,"min":0,"max":5,"severity":{"green":1}},
        {"type":"tile","entity":raw,"tap_action":{"action":"perform-action"}},
        {"type":"gauge","entity":raw},
    ]}]}
    new,c=transform(original)
    cards=new["views"][0]["cards"]
    assert cards[0]["entities"][0]["entity"]==SPECS["sensor.solis_inverter_pv_power"][0]
    assert cards[0]["entities"][1]["entity"]==dst
    assert cards[1]==original["views"][0]["cards"][1]
    assert cards[2]["entity"]==dst and cards[2]["max"]==5000 and cards[2]["severity"]["green"]==1000
    assert cards[3]["entity"]==raw and cards[4]["entity"]==raw
    assert original["views"][0]["cards"][0]["entities"][0]["entity"]==raw
    assert transform(new)[0]==new
    assert c["references"]==1 and c["gauges"]==1 and c["dc_total"]==1
    assert "* 1000" in specification(raw,"test")["state"]
    print("PASS: offline dashboard and conversion tests")

def run(apply):
    root=root_dir()
    entries,registry=load_registries(root)
    states=get_states()
    if unit(states,AC)!="W":
        raise RuntimeError("Existing Solis AC helper is missing or not in W")
    create=[]
    for source,(dest,name) in SPECS.items():
        if unit(states,source)!="kW":
            raise RuntimeError("Source unit is not kW: "+source)
        spec=specification(source,name)
        if dest in registry or dest in states:
            entry=entries.get(registry.get(dest,{}).get("config_entry_id"),{})
            options=entry.get("options",{})
            if entry.get("domain")!="template" or any(options.get(k)!=v for k,v in spec.items() if k!="name"):
                raise RuntimeError("Existing helper differs from expected: "+dest)
            if unit(states,dest)!="W":
                raise RuntimeError("Existing destination is not in W: "+dest)
        else:
            create.append((spec,dest))
    ws=WS()
    try:
        dashboards=read_dashboards(ws,root)
        plans=[]
        for path,cfg in dashboards.items():
            new,counts=transform(cfg)
            if new!=cfg:
                print("PLAN:",path or "lovelace",dict(counts))
                plans.append((path,cfg,new))
        print("Helpers to create:",len(create))
        if not apply:
            print("AUDIT ONLY")
            return
        if not dashboards:
            raise RuntimeError("No stored editable dashboards")
        if not plans and not create:
            print("PASS: no changes needed.")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("pv-solis-w-"+str(time.time_ns())+".json")
        with backup.open("x") as f:
            json.dump({"dashboards":[{"url_path":p,"config":o} for p,o,_ in plans]},f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        for spec,dest in create:
            create_helper(spec,dest)
        applied=[]
        try:
            for path,old,new in plans:
                kwargs={"url_path":path} if path is not None else {}
                if ws.call("lovelace/config",**kwargs)!=old:
                    raise RuntimeError("Dashboard edited concurrently: "+str(path))
                ws.call("lovelace/config/save",config=new,**kwargs)
                applied.append((path,old,new))
                if ws.call("lovelace/config",**kwargs)!=new:
                    raise RuntimeError("Dashboard save not verified")
                print("UPDATED:",path or "lovelace")
        except Exception:
            for path,old,new in reversed(applied):
                try:
                    kwargs={"url_path":path} if path is not None else {}
                    if ws.call("lovelace/config",**kwargs)==new:
                        ws.call("lovelace/config/save",config=old,**kwargs)
                        print("ROLLED BACK:",path or "lovelace")
                except Exception:
                    print("Rollback not confirmed:",path,file=sys.stderr)
            print("New display helpers may remain installed.",file=sys.stderr)
            raise
        for dest,_ in SPECS.values():
            s=api("/states/"+dest,missing_ok=True) or {}
            print(dest,"=",s.get("state"),s.get("attributes",{}).get("unit_of_measurement"))
        print("PASS: display power in W. Native sensors, historical charts and energy counters unchanged.")
        print("Refresh browser. No HA restart.")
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

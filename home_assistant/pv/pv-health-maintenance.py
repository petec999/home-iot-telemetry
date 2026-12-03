#!/usr/bin/env python3
"""PV maintenance: reversible cleanup and read-only health sensors. No HA Core restart."""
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


SPECS = json.loads("{\"sensor.pv_health_grott_age\":{\"name\":\"PV Health Grott Age\",\"state\":\"{% set t=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}{% set a=as_timestamp(now())-t %}{{ (a/60)|round(1) if t>0 and a>=0 else none }}\",\"additional_options\":{\"availability\":\"{% set t=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}{% set a=as_timestamp(now())-t %}{{ t>0 and a>=0 }}\"},\"unit_of_measurement\":\"min\",\"state_class\":\"measurement\",\"device_class\":\"duration\"},\"sensor.pv_health_solis_age\":{\"name\":\"PV Health Solis Age\",\"state\":\"{% set a=as_timestamp(now())-as_timestamp(states.sensor.solis_inverter_load_power.last_reported,0) %}{{(a/60)|round(1) if a>=0 else none}}\",\"additional_options\":{\"availability\":\"{% set a=as_timestamp(now())-as_timestamp(states.sensor.solis_inverter_load_power.last_reported,0) %}{{ a>=0 and has_value('sensor.solis_inverter_load_power') }}\"},\"unit_of_measurement\":\"min\",\"state_class\":\"measurement\",\"device_class\":\"duration\"},\"sensor.pv_health_growatt_efficiency\":{\"name\":\"PV Health Growatt Efficiency\",\"state\":\"{% set t=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}{% set a=as_timestamp(now())-t %}{% set ac=states('sensor.vwhhd9u00p_pv_output_actual') %}{% set dc=states('sensor.vwhhd9u00p_pv_input_actual') %}{% set ok=t>0 and 0<=a<=720 and is_number(ac) and is_number(dc) and dc|float(0)>=1000 and ac|float(0)>=0 %}{{ (100*(ac|float(0))/(dc|float(1)))|round(1) if ok else none }}\",\"additional_options\":{\"availability\":\"{% set t=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}{% set a=as_timestamp(now())-t %}{% set ac=states('sensor.vwhhd9u00p_pv_output_actual') %}{% set dc=states('sensor.vwhhd9u00p_pv_input_actual') %}{% set ok=t>0 and 0<=a<=720 and is_number(ac) and is_number(dc) and dc|float(0)>=1000 and ac|float(0)>=0 %}{{ ok }}\"},\"unit_of_measurement\":\"%\",\"state_class\":\"measurement\"},\"sensor.pv_health_solis_efficiency\":{\"name\":\"PV Health Solis Efficiency\",\"state\":\"{% set ac=states('sensor.solis_inverter_load_power') %}{% set dc=states('sensor.solis_inverter_pv_power') %}{% set ta=as_timestamp(states.sensor.solis_inverter_load_power.last_reported,0) %}{% set td=as_timestamp(states.sensor.solis_inverter_pv_power.last_reported,0) %}{% set n=as_timestamp(now()) %}{% set ok=is_number(ac) and is_number(dc) and dc|float(0)>=1 and ac|float(0)>=0 and 0<=n-ta<=90 and 0<=n-td<=90 and (ta-td)|abs<=15 %}{{ (100*(ac|float(0))/(dc|float(1)))|round(1) if ok else none }}\",\"additional_options\":{\"availability\":\"{% set ac=states('sensor.solis_inverter_load_power') %}{% set dc=states('sensor.solis_inverter_pv_power') %}{% set ta=as_timestamp(states.sensor.solis_inverter_load_power.last_reported,0) %}{% set td=as_timestamp(states.sensor.solis_inverter_pv_power.last_reported,0) %}{% set n=as_timestamp(now()) %}{% set ok=is_number(ac) and is_number(dc) and dc|float(0)>=1 and ac|float(0)>=0 and 0<=n-ta<=90 and 0<=n-td<=90 and (ta-td)|abs<=15 %}{{ ok }}\"},\"unit_of_measurement\":\"%\",\"state_class\":\"measurement\"},\"sensor.pv_health_dts_delta\":{\"name\":\"PV Health DTS Delta\",\"state\":\"{% set x=states('sensor.dts_total_active_kw') %}{% set y=states('sensor.pompa_moc_chwilowa_liw_01') %}{% set n=as_timestamp(now()) %}{% set ok=is_number(x) and is_number(y) and 0<=n-as_timestamp(states.sensor.dts_total_active_kw.last_reported,0)<=180 and 0<=n-as_timestamp(states.sensor.pompa_moc_chwilowa_liw_01.last_reported,0)<=180 %}{{ ((x|float(0)-y|float(0))*1000)|round(1) if ok else none }}\",\"additional_options\":{\"availability\":\"{% set x=states('sensor.dts_total_active_kw') %}{% set y=states('sensor.pompa_moc_chwilowa_liw_01') %}{% set n=as_timestamp(now()) %}{% set ok=is_number(x) and is_number(y) and 0<=n-as_timestamp(states.sensor.dts_total_active_kw.last_reported,0)<=180 and 0<=n-as_timestamp(states.sensor.pompa_moc_chwilowa_liw_01.last_reported,0)<=180 %}{{ ok }}\"},\"unit_of_measurement\":\"W\",\"state_class\":\"measurement\",\"device_class\":\"power\"},\"sensor.pv_health_telemetry\":{\"name\":\"PV Health Telemetry\",\"state\":\"{% set solis=has_value('sensor.pv_audit_solis_ac_w') %}{% set src=states('sensor.pv_audit_growatt_source') %}{% set sun=states('sun.sun') %}{% set el=state_attr('sun.sun','elevation') %}{{ 'Noc / zmierzch' if sun=='below_horizon' or (is_number(el) and el|float(0)<3) else 'Brak danych obu' if not solis and src not in ['grott','cloud'] else 'Solis: brak danych' if not solis else 'OK - lokalnie' if src=='grott' else 'Growatt: chmura awaryjna' if src=='cloud' else 'Growatt: brak danych' }}\"},\"sensor.pv_health_forecast\":{\"name\":\"PV Health Forecast\",\"state\":\"{% set x=states('sensor.energy_production_today') %}{% set y=states('sensor.energy_production_today_2') %}{{ 'Jedna prognoza = 0' if is_number(x) and is_number(y) and ((x|float(0)==0 and y|float(0)>0) or (y|float(0)==0 and x|float(0)>0)) else 'Obie prognozy = 0' if is_number(x) and is_number(y) and x|float(0)==0 and y|float(0)==0 else 'Obie prognozy dodatnie' if is_number(x) and is_number(y) and x|float(0)>0 and y|float(0)>0 else 'Brak kompletu prognoz' }}\"}}")

import copy
import re
from collections import Counter

FLOW = "/config/config_entries/flow"
DTS_BAD = "sensor.dts_energy_import_kwh"
DTS_OK = "sensor.dts_energy_import_kwh_f"
ZAMEL = "sensor.zamel_liw_01_electricity_meter_value"
YEAR = "sensor.roczna_produkcja_pv"
YEAR_NAME = "Pompa ciepła - zużycie roczne (Zamel)"
EXPECTED_MODBUS = {"393H", "AF7D"}
ACTIONS = {"tap_action","hold_action","double_tap_action","features"}
WRAPPERS = {"vertical-stack","horizontal-stack","grid"}
BAD_STATES = {"unknown","unavailable","none"}
SKIP_DIRS = {".storage",".git","custom_components","www","media","backup","backups","lovelace-backups","deps","tts","__pycache__"}
FORECAST_FIELDS = {"declination","declination_sensor","azimuth","azimuth_sensor",
                   "modules_power","damping","damping_morning","damping_evening","inverter_size"}

def root_dir():
    for d in (pathlib.Path("/config"), pathlib.Path("/homeassistant")):
        if (d/".storage/core.config_entries").is_file() and (d/".storage/core.entity_registry").is_file():
            return d
    raise RuntimeError("HA registry not accessible")

def load_registries(root):
    entries=json.loads((root/".storage/core.config_entries").read_text())["data"]["entries"]
    registry=json.loads((root/".storage/core.entity_registry").read_text())["data"]["entities"]
    return {e["entry_id"]:e for e in entries},{e["entity_id"]:e for e in registry}

def get_states():
    return {s["entity_id"]:s for s in api("/states")}

def unit(states,e):
    return states.get(e,{}).get("attributes",{}).get("unit_of_measurement")

def render(template):
    req=urllib.request.Request(BASE+"/template", data=json.dumps({"template":template}).encode(),
        headers={"Authorization":"Bearer "+token(),"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=30) as resp:
        return resp.read().decode().strip()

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
    for _ in range(20):
        st=api("/states/"+dest,missing_ok=True)
        if st and st.get("attributes",{}).get("friendly_name")==spec["name"]:
            if "unit_of_measurement" in spec and st["attributes"].get("unit_of_measurement")!=spec["unit_of_measurement"]:
                raise RuntimeError("Unexpected unit for "+dest)
            print("CREATED:",dest)
            return
        time.sleep(1)
    raise RuntimeError("Expected new helper not confirmed: "+dest)

def helper_plan(entries,registry,states):
    create=[]
    for dest,spec in SPECS.items():
        if dest not in registry and dest not in states:
            create.append((dest,spec))
            continue
        entry=entries.get(registry.get(dest,{}).get("config_entry_id"),{})
        opts=entry.get("options",{})
        if entry.get("domain")!="template" or any(opts.get(k)!=v for k,v in spec.items() if k!="name"):
            raise RuntimeError("Existing helper differs from expected: "+dest)
    return create

def references(root, ids, entries, excluded):
    if not ids:
        return []
    found=[]
    # Only report file names and entry domains; never dump contents or credentials.
    patt=re.compile(r"(?<![A-Za-z0-9_])(?:"+"|".join(re.escape(x) for x in sorted(ids))+r")(?![A-Za-z0-9_])")
    for parent,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            if not f.endswith((".yaml",".yml")) or "secret" in f.lower() or "backup" in f.lower():
                continue
            path=pathlib.Path(parent)/f
            if path.is_symlink():
                continue
            try:
                if path.stat().st_size>4*1024*1024:
                    found.append("uninspected:"+str(path.relative_to(root)))
                    continue
                if patt.search(path.read_text(errors="replace")):
                    found.append("yaml:"+str(path.relative_to(root)))
            except OSError:
                found.append("unreadable:"+str(path.relative_to(root)))
    for eid,e in entries.items():
        if eid in excluded or e.get("disabled_by"):
            continue
        data={"data":e.get("data",{}),"options":e.get("options",{}),"subentries":e.get("subentries",[])}
        if patt.search(json.dumps(data,ensure_ascii=False)):
            found.append("integration:"+str(e.get("domain")))
    return sorted(set(found))

def plan_modbus(root,entries,registry,states):
    candidates={eid:e for eid,e in entries.items() if
                e.get("domain")=="solax_modbus" and "growatt" in e.get("title","").lower()
                and eid[-4:] in EXPECTED_MODBUS}
    all_candidate=set(candidates)
    result=[]
    for eid,e in candidates.items():
        if e.get("disabled_by"):
            print("MODBUS already disabled:",eid[-4:])
            continue
        rows={k:r for k,r in registry.items() if r.get("config_entry_id")==eid}
        usable=[k for k in rows if k in states and states[k].get("state","").lower() not in BAD_STATES]
        if usable:
            print("SKIP Modbus",eid[-4:],"live entities:",len(usable))
            continue
        devices={r["device_id"] for r in rows.values() if r.get("device_id")}
        shared={r.get("device_id") for r in registry.values()
                if r.get("config_entry_id") not in all_candidate and r.get("device_id")}
        # Never disable a configuration on which another registered integration shares a device.
        if devices & shared:
            print("SKIP Modbus",eid[-4:],"shared device")
            continue
        refs=references(root,set(rows)|devices|{eid},entries,all_candidate)
        if refs:
            print("SKIP Modbus",eid[-4:],"possible dependencies:",", ".join(refs[:12]))
            continue
        result.append(eid)
        print("PLAN disable unused Growatt Modbus",eid[-4:],"registered entities:",len(rows))
    return result

def forecast_audit(entries,registry,states):
    print("Forecast.Solar configuration (no coordinates or credentials):")
    for eid,e in entries.items():
        if e.get("domain")!="forecast_solar":
            continue
        def safe(x):
            return {k:v for k,v in x.items() if k in FORECAST_FIELDS and isinstance(v,(str,int,float,bool))}
        d=safe({**e.get("data",{}),**e.get("options",{})})
        sub=e.get("subentries",[]) or []
        if isinstance(sub,dict):
            sub=list(sub.values())
        planes=[safe(x.get("data",{})) for x in sub if isinstance(x,dict)]
        related={k:states.get(k,{}).get("state") for k,v in registry.items() if
                 v.get("config_entry_id")==eid and k.startswith("sensor.energy_production_today")
                 and "remaining" not in k}
        print(json.dumps({"entry_suffix":eid[-4:],"parameters":d,"planes":planes,
                          "today":related},ensure_ascii=False))

def year_plan(entries,registry):
    reg=registry.get(YEAR,{})
    entry=entries.get(reg.get("config_entry_id"),{})
    opt={**entry.get("data",{}),**entry.get("options",{})}
    source=opt.get("source")
    if entry.get("domain")!="utility_meter" or source not in {ZAMEL,registry.get(ZAMEL,{}).get("id")} or source is None:
        print("SKIP annual label: Zamel source not confirmed in utility meter options")
        return False
    if reg.get("name")==YEAR_NAME:
        return False
    if opt.get("cycle") not in (None,"yearly"):
        print("SKIP annual label: unexpected cycle")
        return False
    print("PLAN correct misleading annual meter label; entity ID unchanged")
    return True

def simple_row(row,counts,rename_year):
    if isinstance(row,str):
        if row==DTS_BAD:
            counts["dts_references"]+=1
            return DTS_OK
        if row==YEAR and rename_year:
            return {"entity":YEAR,"name":YEAR_NAME}
        return row
    if not isinstance(row,dict) or row.get("type") not in (None,"simple-entity") or ACTIONS.intersection(row):
        return row
    if row.get("entity")==DTS_BAD and row.get("unit") in (None,"kWh"):
        row["entity"]=DTS_OK
        counts["dts_references"]+=1
    if row.get("entity")==YEAR and rename_year:
        if row.get("name")!=YEAR_NAME:
            row["name"]=YEAR_NAME
            counts["year_labels"]+=1
    return row

def walk(card,counts,rename_year):
    if not isinstance(card,dict):
        return
    typ=card.get("type")
    if typ in {"entities","glance"} and isinstance(card.get("entities"),list):
        card["entities"]=[simple_row(r,counts,rename_year) for r in card["entities"]]
    elif typ in {"tile","entity","sensor"} and not ACTIONS.intersection(card) and not card.get("graph"):
        simple_row(card,counts,rename_year) if typ=="entity" and card.get("type")==None else None
        if card.get("entity")==DTS_BAD and card.get("unit") in (None,"kWh"):
            card["entity"]=DTS_OK
            counts["dts_references"]+=1
        if card.get("entity")==YEAR and rename_year and card.get("name")!=YEAR_NAME:
            card["name"]=YEAR_NAME
            counts["year_labels"]+=1
    elif typ in WRAPPERS:
        for c in card.get("cards",[]):
            walk(c,counts,rename_year)
    elif typ=="conditional":
        walk(card.get("card"),counts,rename_year)
    # Historical charts, conditions, custom cards, energy views and gauge scales unchanged.

def row(entity,name):
    return {"entity":entity,"name":name}

def health_cards():
    return [
        {"type":"entities","title":"PV Health - telemetria i liczniki","show_header_toggle":False,"entities":[
            row("sensor.pv_health_telemetry","Stan telemetrii"),
            row("sensor.pv_health_grott_age","Grott - wiek odbioru ramki"),
            row("sensor.pv_health_solis_age","Solis - wiek odczytu"),
            row("sensor.pv_health_forecast","Kontrola prognoz"),
            row("sensor.energy_production_today","Prognoza 1 - dzisiaj"),
            row("sensor.energy_production_today_2","Prognoza 2 - dzisiaj"),
            row("sensor.pv_health_dts_delta","DTS minus Zamel - moc"),
            row("sensor.dobowe_zuzycie_pompa","Pompa - energia dzisiaj"),
            row(DTS_OK,"DTS - filtr, licznik całkowity"),
            row(ZAMEL,"Zamel - licznik całkowity"),
        ]},
        {"type":"markdown","title":"PV Health - sprawność AC/DC","content":"""Porównanie orientacyjne, tylko przy mocy DC co najmniej 1000 W i aktualnych odczytach.

**Growatt:** {% set v=states('sensor.pv_health_growatt_efficiency') %}{{ v ~ '%' if is_number(v) else '— brak warunków do pomiaru' }}

**Solis:** {% set v=states('sensor.pv_health_solis_efficiency') %}{{ v ~ '%' if is_number(v) else '— brak warunków do pomiaru' }}

Stosunek AC/DC nie jest pomiarem laboratoryjnym sprawności. Wartość wieku Grott oznacza czas od odbioru, nie czas pomiaru wewnątrz ramki. DTS i Zamel mierzą prawdopodobnie ten sam obwód pompy, nie sumuj ich i nie używaj jako bilansu domu."""},
        {"type":"statistics-graph","title":"DTS i Zamel - dobowe zużycie pompy (7 dni)","chart_type":"bar","period":"day","days_to_show":7,
            "stat_types":["change"],"entities":[row(DTS_OK,"DTS - filtr"),row(ZAMEL,"Zamel")]},
    ]

def view_cards(view):
    for parent in [view]+[s for s in view.get("sections",[]) if isinstance(s,dict)]:
        for card in parent.get("cards",[]):
            if isinstance(card,dict):
                yield card

def transform(config,rename_year):
    result=copy.deepcopy(config)
    counts=Counter()
    for v in result.get("views",[]):
        if not isinstance(v,dict) or v.get("strategy") or v.get("path")=="energy":
            continue
        for c in view_cards(v):
            walk(c,counts,rename_year)
        cards=list(view_cards(v))
        if not any(c.get("title")=="PV telemetry / Grott" for c in cards):
            continue
        present={c.get("title") for c in cards}
        missing=[c for c in health_cards() if c["title"] not in present]
        if not missing:
            continue
        if v.get("type")=="sections" and isinstance(v.get("sections"),list):
            v["sections"].append({"type":"grid","cards":[
                {"type":"heading","heading":"PV Health","heading_style":"title"}
            ]+missing})
        elif isinstance(v.get("cards"),list) and v.get("type","masonry")=="masonry":
            v["cards"].extend(missing)
        else:
            print("SKIP health cards: unexpected layout",v.get("title"))
            continue
        counts["health_cards"]+=len(missing)
    return result,counts

def self_test():
    cfg={"views":[{"path":"pv-telemetria","cards":[
        {"type":"markdown","title":"PV telemetry / Grott","content":"test"},
        {"type":"entities","entities":[DTS_BAD,{"entity":YEAR,"name":"PV roczna"}]},
        {"type":"history-graph","entities":[DTS_BAD]},
        {"type":"tile","entity":DTS_BAD,"tap_action":{"action":"perform-action"}},
    ]}]}
    new,c=transform(cfg,True)
    cards=new["views"][0]["cards"]
    assert cards[1]["entities"][0]==DTS_OK
    assert cards[1]["entities"][1]["name"]==YEAR_NAME
    assert cards[2]["entities"]==[DTS_BAD] and cards[3]["entity"]==DTS_BAD
    assert len(cards)==7 and c["health_cards"]==3
    assert transform(new,True)[0]==new
    merged={"views":[{"title":"Solar","path":"solar","type":"sections",
        "sections":[{"type":"grid","cards":[{"type":"markdown","title":"PV telemetry / Grott","content":"test"}]}]}]}
    health,counts=transform(merged,True)
    assert counts["health_cards"]==3 and len(health["views"][0]["sections"])==2
    assert transform(health,True)[0]==health
    assert cfg["views"][0]["cards"][1]["entities"][0]==DTS_BAD
    assert set(SPECS)=={"sensor.pv_health_grott_age","sensor.pv_health_solis_age","sensor.pv_health_growatt_efficiency","sensor.pv_health_solis_efficiency","sensor.pv_health_dts_delta","sensor.pv_health_telemetry","sensor.pv_health_forecast"}
    print("PASS: offline dashboard transformation tests")

def run(apply):
    root=root_dir()
    entries,registry=load_registries(root)
    states=get_states()
    if unit(states,DTS_BAD)!="kWh" or unit(states,DTS_OK)!="kWh" or unit(states,ZAMEL)!="kWh":
        raise RuntimeError("DTS/Zamel source units not verified")
    required={"sensor.pv_audit_solis_ac_w","sensor.pv_audit_growatt_source",
              "sensor.vwhhd9u00p_grott_last_data_push","sensor.dts_total_active_kw",
              "sensor.pompa_moc_chwilowa_liw_01","sensor.solis_inverter_pv_power",
              "sensor.solis_inverter_load_power","sensor.vwhhd9u00p_pv_output_actual",
              "sensor.vwhhd9u00p_pv_input_actual","sensor.energy_production_today","sensor.energy_production_today_2"}
    if required-states.keys():
        raise RuntimeError("Missing prerequisite entities: "+", ".join(sorted(required-states.keys())))
    create=helper_plan(entries,registry,states)
    print("Health helpers to create:",len(create))
    for dest,spec in SPECS.items():
        value=render(spec["state"])
        if "additional_options" in spec:
            available=render(spec["additional_options"]["availability"])
            if available.lower() not in ("true","false"):
                raise RuntimeError("Invalid availability preview for "+dest)
        else:
            available="true"
        print("PREVIEW",dest,value,"available="+available)
    forecast_audit(entries,registry,states)
    disable=plan_modbus(root,entries,registry,states)
    rename=year_plan(entries,registry)
    year_label_valid=rename or registry.get(YEAR,{}).get("name")==YEAR_NAME
    ws=WS()
    try:
        dashboards=read_dashboards(ws,root)
        plans=[]
        health_targets=0
        for path,cfg in dashboards.items():
            new,counts=transform(cfg,year_label_valid)
            health_targets+=sum(1 for v in new.get("views",[]) if isinstance(v,dict)
                                and any(c.get("title")=="PV Health - telemetria i liczniki" for c in view_cards(v)))
            if new!=cfg:
                print("PLAN dashboard:",path or "lovelace",dict(counts))
                plans.append((path,cfg,new))
        if not health_targets:
            print("NOTE: managed PV view not found; no health cards appended")
        if not apply:
            print("AUDIT ONLY; no changes made")
            return
        if not plans and not create and not disable and not rename:
            print("PASS: nothing to change")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("pv-health-maintenance-"+str(time.time_ns())+".json")
        with backup.open("x") as f:
            json.dump({"dashboards":[{"url_path":p,"config":o} for p,o,_ in plans],
                       "old_entity_name":{"entity_id":YEAR,"name":registry.get(YEAR,{}).get("name")} if rename else None,
                       "modbus_entries":[{"entry_id":eid,"disabled_by":entries[eid].get("disabled_by")} for eid in disable]},
                      f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        for dest,spec in create:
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
                print("UPDATED dashboard:",path or "lovelace")
        except Exception:
            for path,old,new in reversed(applied):
                try:
                    kwargs={"url_path":path} if path is not None else {}
                    if ws.call("lovelace/config",**kwargs)==new:
                        ws.call("lovelace/config/save",config=old,**kwargs)
                        print("ROLLED BACK:",path or "lovelace")
                except Exception:
                    print("Rollback not confirmed:",path,file=sys.stderr)
            raise
        if rename:
            ws.call("config/entity_registry/update",entity_id=YEAR,name=YEAR_NAME)
            r=ws.call("config/entity_registry/get_entries",entity_ids=[YEAR])
            if not isinstance(r,dict) or r.get(YEAR,{}).get("name")!=YEAR_NAME:
                print("WARNING: annual entity label update not confirmed")
            else:
                print("RENAMED display label:",YEAR)
        for eid in disable:
            # Recheck immediately before the disable, in case the failed device became active.
            latest=get_states()
            es=[k for k,r in registry.items() if r.get("config_entry_id")==eid]
            if any(k in latest and latest[k].get("state","").lower() not in BAD_STATES for k in es):
                print("SKIP Modbus now has an available entity:",eid[-4:])
                continue
            result=ws.call("config_entries/disable",entry_id=eid,disabled_by="user")
            live=ws.call("config_entries/get",domain="solax_modbus")
            record=next((x for x in live if x.get("entry_id")==eid),{})
            if record.get("disabled_by")=="user" and not result.get("require_restart") and record.get("state")=="not_loaded":
                print("DISABLED and unloaded Modbus:",eid[-4:])
            else:
                print("CHECK Modbus:",eid[-4:],"disabled_by=",record.get("disabled_by"),
                      "state=",record.get("state"),"restart_required=",result.get("require_restart"))
                if result.get("require_restart"):
                    print("No restart performed; finish at next planned maintenance.")
        print("PASS: maintenance actions completed. No recorder edits, no cloud polling changes, no HA restart.")
        print("Refresh browser. Forecast settings were audited, not changed.")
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

#!/usr/bin/env python3
"""Finish PV maintenance: audited totals, forecast diagnosis and safe Modbus cleanup."""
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

SUMMARY_TEMPLATE = "{% set day=now().date() %}{% set start=day.replace(month=1,day=1) %}{% set cut=as_datetime('2026-12-03T00:00:00+01:00').date() %}{% set n=namespace(y=0.0,m=0.0,good=0,missing=0,bad=0,mm=0,mb=0,dup=0) %}\n{% set maps=namespace(all=[]) %}{% for id in ['sensor.solis_energy_today','pv_history:growatt_archive_2026','sensor.vwhhd9u00p_generated_energy_total'] %}{% set p=namespace(pairs=[]) %}{% for r in solar.get(id,[]) %}{% set d=as_local(as_datetime(r.start)).date() %}{% if start<=d<day and is_number(r.change) %}{% set p.pairs=p.pairs+[(d|string,r.change|float)] %}{% endif %}{% endfor %}{% set dct=dict(p.pairs) %}{% set n.dup=n.dup+(p.pairs|length-dct|length) %}{% set maps.all=maps.all+[dct] %}{% endfor %}\n{% for k in range((day-start).days) %}{% set d=start+timedelta(days=k) %}{% set key=d|string %}{% set s=maps.all[0].get(key) %}{% set a=maps.all[1].get(key) if d<=cut else 0 %}{% set g=maps.all[2].get(key) if d>=cut else 0 %}{% if s is none or g is none or a is none %}{% set n.missing=n.missing+1 %}{% if d.month==day.month %}{% set n.mm=n.mm+1 %}{% endif %}{% elif s< -0.001 or s>60 or g< -0.001 or a< -0.001 or g+a>120 %}{% set n.bad=n.bad+1 %}{% if d.month==day.month %}{% set n.mb=n.mb+1 %}{% endif %}{% else %}{% set n.good=n.good+1 %}{% set total=([s,0]|max)+([a,0]|max)+([g,0]|max) %}{% set n.y=n.y+total %}{% if d.month==day.month %}{% set n.m=n.m+total %}{% endif %}{% endif %}{% endfor %}\npv1:{{ {'y':n.y|round(2),'m':n.m|round(2),'good':n.good,'missing':n.missing,'bad':n.bad,'mm':n.mm,'mb':n.mb,'dup':n.dup,'date':day|string}|to_json }}"
SUMMARY_CARD = "{% set raw=states('input_text.pv_bilans_statystyk') %}{% set p=raw[4:]|from_json({}) if raw.startswith('pv1:') else {} %}\n{% set d=now().date() %}{% set today=states('sensor.pv_audit_produkcja_dzienna') %}{% set tok=is_number(today) and 0<=today|float(0)<=180 and state_attr('sensor.pv_audit_produkcja_dzienna','unit_of_measurement')=='kWh' %}\n{% set current=p is mapping and p.get('date')==d|string %}\n**Dzisiaj:** {{ today ~ ' kWh' if tok else 'brak kompletnych danych' }}\n\n{% if current %}\n{% set yok=p.get('missing',1)==0 and p.get('bad',1)==0 and p.get('dup',1)==0 and p.get('good',-1)==(d-d.replace(month=1,day=1)).days %}\n{% set mok=p.get('mm',1)==0 and p.get('mb',1)==0 and p.get('dup',1)==0 %}\n| Okres | Produkcja |\n|---|---:|\n| Miesiąc | {{ ((p.get('m',0)|float(0)+(today|float(0) if tok else 0))|round(1)) ~ ' kWh' if mok else 'niepełne dane' }} |\n| Rok | {{ ((p.get('y',0)|float(0)+(today|float(0) if tok else 0))|round(1)) ~ ' kWh' if yok else 'niepełne dane' }} |\n\n{% if not tok %}Miesiąc i rok obejmują zakończone dni, bez dzisiejszego wyniku.{% endif %}\n\nZweryfikowana kompletność: {{ p.get('good',0) }}/{{ (d-d.replace(month=1,day=1)).days }} zakończonych dni. {% if not yok %}Braki: {{ p.get('missing',0) }}; błędne dni: {{ p.get('bad',0) }}; duplikaty: {{ p.get('dup',0) }}.{% endif %}\n{% else %}\nOczekiwanie na aktualizację statystyk Recorder dla bieżącej daty.\n{% endif %}\n\nŹródła: Solis – energia dzienna; Growatt – odtworzone archiwum 2026 i Grott. Dane historyczne Growatt zawierają udokumentowane szacunki. Dane rozliczeniowe i oryginalna historia bez zmian."
FORECAST_CONTENT = "{% set a=states('sensor.energy_production_tomorrow') %}{% set b=states('sensor.energy_production_tomorrow_2') %}\n| Konfiguracja | Jutro |\n|---|---:|\n| Forecast.Solar 1 | {{ a ~ ' kWh' if is_number(a) else 'brak danych' }} |\n| Forecast.Solar 2 | {{ b ~ ' kWh' if is_number(b) else 'brak danych' }} |\n{% if is_number(a) and is_number(b) and a|float(0)>0 and b|float(0)>0 %}\nDwie dodatnie prognozy. Suma wymaga potwierdzenia, że dotyczą odrębnych instalacji.\n{% elif is_number(a) and is_number(b) and ((a|float(0)==0 and b|float(0)>0) or (b|float(0)==0 and a|float(0)>0)) %}\nJedna prognoza zwraca zero – nie traktuj działającej konfiguracji jako prognozy całej instalacji.\n{% else %}\nPrognoza wymaga sprawdzenia.\n{% endif %}\n\nSterowanie Adaptive pozostaje bez zmian."

import datetime as dt
import math
from zoneinfo import ZoneInfo
ZONE=ZoneInfo("Europe/Warsaw")
CUT=dt.date(2026,12,3)
SOLIS="sensor.solis_energy_today"
ARCHIVE="pv_history:growatt_archive_2026"
GROTT="sensor.vwhhd9u00p_generated_energy_total"
IDS=(SOLIS,ARCHIVE,GROTT)
CACHE="input_text.pv_bilans_statystyk"
CACHE_ID="pv_bilans_statystyk"
CACHE_NAME="PV Bilans Statystyk"
AUTO_ID="pv_verified_totals_v1"
AUTO_NAME="PV Bilans Statystyk - odświeżanie"
MANAGED="Managed by finish-pv-maintenance.py v1; display-only statistics."
OLD_CARD="Liczniki historyczne - bez zmian"
NEW_CARD="Produkcja PV – miesiąc i rok"
FORECAST_CARD="Prognoza PV – kontrola"
OPTIONS="/config/config_entries/options/flow"

def num(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def timestamp(value):
    if isinstance(value,(int,float)):
        return value/1000 if value>1e12 else value
    return dt.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()

def local_date(value):
    return dt.datetime.fromtimestamp(timestamp(value),ZONE).date()

def midnight(day):
    return dt.datetime.combine(day,dt.time(),tzinfo=ZONE)

def aggregate(data,day):
    start=day.replace(month=1,day=1)
    result={"y":0.0,"m":0.0,"good":0,"missing":0,"bad":0,"mm":0,"mb":0,"dup":0,"date":day.isoformat()}
    maps=[]
    for e in IDS:
        m={}
        for r in data.get(e,[]):
            d=local_date(r["start"])
            v=r.get("change")
            if start<=d<day and num(v):
                if d in m:
                    result["dup"]+=1
                m[d]=v
        maps.append(m)
    for k in range((day-start).days):
        d=start+dt.timedelta(days=k)
        s=maps[0].get(d)
        a=maps[1].get(d) if d<=CUT else 0
        g=maps[2].get(d) if d>=CUT else 0
        if None in (s,a,g):
            result["missing"]+=1
            if d.month==day.month:
                result["mm"]+=1
        elif s<-.001 or s>60 or a<-.001 or g<-.001 or a+g>120:
            result["bad"]+=1
            if d.month==day.month:
                result["mb"]+=1
        else:
            result["good"]+=1
            total=max(s,0)+max(a,0)+max(g,0)
            result["y"]+=total
            if d.month==day.month:
                result["m"]+=total
    result["y"]=round(result["y"],2)
    result["m"]=round(result["m"],2)
    return result

def summarize(ws,day):
    start=day.replace(month=1,day=1)
    if start==day:
        return aggregate({},day)
    data=ws.call("recorder/statistics_during_period",
                 start_time=midnight(start).isoformat(),
                 end_time=(midnight(day)-dt.timedelta(seconds=1)).isoformat(),
                 statistic_ids=list(IDS),period="day",types=["change"])
    if not isinstance(data,dict):
        raise RuntimeError("Unexpected statistics response")
    return aggregate(data,day)

def cache_value(data):
    v="pv1:"+json.dumps(data,ensure_ascii=True,separators=(",",":"))
    if len(v)>255:
        raise RuntimeError("Cache payload too long")
    return v

def automation_config():
    action={"action":"input_text.set_value","target":{"entity_id":CACHE},"data":{"value":SUMMARY_TEMPLATE}}
    return {"alias":AUTO_NAME,"description":MANAGED,"mode":"single",
            "triggers":[{"trigger":"time","at":["00:25:00","06:25:00","12:25:00","18:25:00"]},
                        {"trigger":"homeassistant","event":"start"}],
            "conditions":[],
            "actions":[{"delay":"00:00:30"},
                {"if":[{"condition":"template","value_template":"{{ now().date() != now().date().replace(month=1,day=1) }}"}],
                 "then":[{"action":"recorder.get_statistics","data":{
                    "start_time":"{{ now().replace(month=1,day=1,hour=0,minute=0,second=0,microsecond=0).isoformat() }}",
                    "end_time":"{{ (today_at('00:00')-timedelta(seconds=1)).isoformat() }}",
                    "statistic_ids":list(IDS),"period":"day","types":["change"]},
                    "response_variable":"rec"},
                    {"variables":{"solar":"{{ rec.statistics }}"}},copy.deepcopy(action)],
                 "else":[{"variables":{"solar":{}}},copy.deepcopy(action)]}]}

def preflight_cache(ws,states):
    items=ws.call("input_text/list")
    if not isinstance(items,list):
        raise RuntimeError("Cannot inspect input_text helpers")
    old=next((x for x in items if x.get("id")==CACHE_ID),None)
    if old is not None and (old.get("name")!=CACHE_NAME or old.get("max")!=255 or old.get("mode","text")!="text"):
        raise RuntimeError("Existing cache name collision")
    if old is None and CACHE in states:
        raise RuntimeError("Cache entity already exists outside storage")
    ap="/config/automation/config/"+AUTO_ID
    prev=api(ap,missing_ok=True)
    if prev is not None and (not isinstance(prev,dict) or prev.get("description")!=MANAGED):
        raise RuntimeError("Automation ID collision")
    return old,prev

def install_cache(ws,old,prev,result):
    if old is None:
        created=ws.call("input_text/create",name=CACHE_NAME,min=0,max=255,mode="text",icon="mdi:solar-power")
        if created.get("id")!=CACHE_ID:
            raise RuntimeError("Unexpected cache helper ID; no dashboard change")
        for _ in range(10):
            if CACHE in get_states():
                break
            time.sleep(1)
        else:
            raise RuntimeError("New cache helper not visible")
    v=cache_value(result)
    api("/services/input_text/set_value",{"entity_id":CACHE,"value":v})
    if get_states().get(CACHE,{}).get("state")!=v:
        raise RuntimeError("Cache state not confirmed")
    auto=automation_config()
    # Existing managed configuration can be updated; unrelated automations untouched.
    before={k:v for k,v in (prev or {}).items() if k!="id"}
    if before!=auto:
        api("/config/automation/config/"+AUTO_ID,auto)
        saved=api("/config/automation/config/"+AUTO_ID)
        if saved.get("description")!=MANAGED or saved.get("actions")!=auto["actions"]:
            raise RuntimeError("Automation configuration save not verified")
    print("VERIFIED: production cache seeded; refresh scheduled 4 times daily and on HA start")

def view_parents(v):
    yield v
    for s in v.get("sections",[]):
        if isinstance(s,dict):
            yield s

def view_cards(v):
    for p in view_parents(v):
        for c in p.get("cards",[]):
            if isinstance(c,dict):
                yield c

def transform(dashboards):
    new=copy.deepcopy(dashboards)
    targets=[(path,v) for path,cfg in new.items() for v in cfg.get("views",[])
             if isinstance(v,dict) and v.get("path")=="default_view" and
             v.get("title")=="Fotowoltaika i energia" and
             any(c.get("title")=="PV telemetry / Grott" for c in view_cards(v))]
    if len(targets)!=1:
        raise RuntimeError("Merged PV view not uniquely identified; no dashboard edits")
    path,v=targets[0]
    dashboard_card={"type":"markdown","title":NEW_CARD,"content":SUMMARY_CARD}
    changed=False
    for p in view_parents(v):
        cards=p.get("cards",[])
        for i,c in enumerate(cards):
            if not isinstance(c,dict):
                continue
            if c.get("title")==OLD_CARD and c.get("type")=="entities":
                es={x.get("entity") if isinstance(x,dict) else x for x in c.get("entities",[]) if isinstance(x,(str,dict))}
                if es=={"sensor.produkcja_pv_miesieczna","sensor.produkcja_pv_roczna"}:
                    cards[i]=copy.deepcopy(dashboard_card)
                    changed=True
                else:
                    print("SKIP old historical card: contains additional entities")
    if not any(c.get("title")==NEW_CARD for c in view_cards(v)):
        raise RuntimeError("Expected historical card missing or changed; no dashboard edits")
    if not any(c.get("title")==FORECAST_CARD for c in view_cards(v)):
        fc={"type":"markdown","title":FORECAST_CARD,"content":FORECAST_CONTENT}
        if v.get("type")=="sections" and isinstance(v.get("sections"),list):
            v["sections"].append({"type":"grid","cards":[fc]})
        elif isinstance(v.get("cards"),list) and v.get("type","masonry")=="masonry":
            v["cards"].append(fc)
        else:
            raise RuntimeError("Unexpected PV view layout")
        changed=True
    return [(path,dashboards[path],new[path])] if changed and dashboards[path]!=new[path] else []

def forecast_candidates(entries,registry,states):
    result=[]
    for eid,e in entries.items():
        if e.get("domain")!="forecast_solar" or e.get("disabled_by"):
            continue
        options=e.get("options",{})
        planes=e.get("subentries",[]) or []
        if isinstance(planes,dict):
            planes=list(planes.values())
        planes=[x.get("data",{}) for x in planes if isinstance(x,dict) and x.get("subentry_type","plane")=="plane"]
        if not planes:
            planes=[{**e.get("data",{}),**options}]
        tomorrow=[states.get(k,{}).get("state") for k,r in registry.items()
                  if r.get("config_entry_id")==eid and k.startswith("sensor.energy_production_tomorrow")]
        zero=bool(tomorrow) and all(t in ("0","0.0") for t in tomorrow)
        cap=options.get("inverter_size")
        allowed={"api_key","damping_morning","damping_evening","inverter_size"}
        powers=[p.get("modules_power") for p in planes]
        plausible=bool(powers) and all(num(x) and x>=100 for x in powers)
        print("Forecast",eid[-4:],"tomorrow",tomorrow,"panel W",powers,"inverter limit W",cap)
        if zero and num(cap) and cap<=0 and plausible and not (set(options)-allowed):
            # An optional zero/negative cap is invalid in current HA's schema.
            # Remove only the invalid cap, never guess roof geometry or kWp.
            result.append((eid,options))
            print("PLAN remove invalid zero/negative inverter cap",eid[-4:])
        elif zero:
            print("NEEDS REVIEW",eid[-4:],": compare configured planes, power and damping with real installation")
    return result

def apply_forecast(eid,options):
    r=api(OPTIONS,{"handler":eid})
    if r.get("type")!="form" or r.get("step_id")!="init":
        raise RuntimeError("Unexpected Forecast.Solar options flow")
    new={k:v for k,v in options.items() if k!="inverter_size" and v is not None and (k!="api_key" or v)}
    r=api(OPTIONS+"/"+r["flow_id"],new)
    if r.get("type")!="create_entry":
        raise RuntimeError("Forecast options update rejected")
    print("UPDATED invalid forecast cap:",eid[-4:],"forecast value requires next valid refresh")

def verify_pref_sources(ws):
    p=ws.call("energy/get_prefs")
    solar=[g.get("stat_energy_from") for g in p.get("energy_sources",[]) if g.get("type")=="solar"]
    grid=[g for g in p.get("energy_sources",[]) if g.get("type")=="grid"]
    grid_ok=False
    if len(grid)==1:
        imp=grid[0].get("stat_energy_from") or ""
        exp=grid[0].get("stat_energy_to") or ""
        grid_ok=imp.startswith("tauron_importer:") and imp.endswith("_consumption") and "_balanced_" not in imp and exp==imp.removesuffix("_consumption")+"_generation"
    solar_ok=len(solar)==3 and set(solar)==set(IDS)
    print("SYSTEM ENERGY verified: Tauron",grid_ok,"Solis + archive + Grott",solar_ok)
    if not solar_ok or not grid_ok:
        print("NOTICE: Energy settings need review; this installer does not change them")

def run(apply):
    root=root_dir()
    entries,registry=load_registries(root)
    states=get_states()
    forecast_audit(entries,registry,states)
    fplan=forecast_candidates(entries,registry,states)
    disable=plan_modbus(root,entries,registry,states)
    rename=year_plan(entries,registry)
    ws=WS()
    try:
        verify_pref_sources(ws)
        meta={x["statistic_id"]:x for x in ws.call("recorder/list_statistic_ids",statistic_type="sum")}
        for eid in IDS:
            v=meta.get(eid,{})
            if not v.get("has_sum") or v.get("statistics_unit_of_measurement",v.get("unit_of_measurement"))!="kWh":
                raise RuntimeError("Missing or incompatible statistic: "+eid)
        result=summarize(ws,dt.datetime.now(ZONE).date())
        print("STATISTICS:",json.dumps(result,ensure_ascii=False))
        if result["dup"] or result["bad"]:
            print("NOTICE: bad/duplicate data, display will mark incomplete totals")
        dashboards=read_dashboards(ws,root)
        plans=transform(dashboards)
        cache,prev=preflight_cache(ws,states)
        print("Dashboard changes:",len(plans))
        if not apply:
            print("AUDIT ONLY; no changes made")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("finish-pv-"+str(time.time_ns())+".json")
        fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f:
            # Do not back up API keys or raw config entries here.
            json.dump({"dashboards":[{"url_path":p,"config":o} for p,o,_ in plans],
                       "old_cache":states.get(CACHE,{}).get("state"),
                       "old_automation":prev,"old_meter_name":registry.get(YEAR,{}).get("name"),
                       "modbus_entries":[{"entry_id":eid,"disabled_by":entries[eid].get("disabled_by")} for eid in disable],
                       "forecast_removed_cap":[{"entry_suffix":eid[-4:],"old_cap":opts.get("inverter_size")} for eid,opts in fplan]},
                      f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        install_cache(ws,cache,prev,result)
        for path,old,new in plans:
            kwargs={"url_path":path} if path is not None else {}
            if ws.call("lovelace/config",**kwargs)!=old:
                raise RuntimeError("PV dashboard was edited concurrently; cache retained, dashboard unchanged")
            ws.call("lovelace/config/save",config=new,**kwargs)
            if ws.call("lovelace/config",**kwargs)!=new:
                raise RuntimeError("PV dashboard save not verified")
            print("UPDATED PV view in",path or "lovelace")
        if rename:
            ws.call("config/entity_registry/update",entity_id=YEAR,name=YEAR_NAME)
            r=ws.call("config/entity_registry/get_entries",entity_ids=[YEAR])
            print("Annual pump label verified:",r.get(YEAR,{}).get("name")==YEAR_NAME)
        # Re-read config and dependencies immediately before disabling.
        entries,registry=load_registries(root)
        still_safe=set(plan_modbus(root,entries,registry,get_states()))
        for eid in disable:
            if eid not in still_safe:
                print("SKIP changed Modbus dependency",eid[-4:])
                continue
            res=ws.call("config_entries/disable",entry_id=eid,disabled_by="user")
            live=ws.call("config_entries/get",domain="solax_modbus")
            row=next((x for x in live if x.get("entry_id")==eid),{})
            print("MODBUS",eid[-4:],"disabled_by",row.get("disabled_by"),"state",row.get("state"),
                  "restart_required",res.get("require_restart"))
        for eid,options in fplan:
            current,_=load_registries(root)
            if current.get(eid,{}).get("options")!=options:
                print("SKIP forecast settings changed",eid[-4:])
                continue
            apply_forecast(eid,options)
        print("PASS: PV maintenance complete. Refresh the browser. No HA Core restart, no recorder edits, no Adaptive changes.")
    finally:
        ws.close()

def self_test():
    day=dt.date(2026,1,3)
    d1=midnight(dt.date(2026,1,1)).isoformat()
    d2=midnight(dt.date(2026,1,2)).isoformat()
    data={SOLIS:[{"start":d1,"change":1},{"start":d2,"change":2}],
          ARCHIVE:[{"start":d1,"change":3},{"start":d2,"change":4}]}
    r=aggregate(data,day)
    assert r["y"]==10 and r["m"]==10 and r["good"]==2 and r["missing"]==0
    assert aggregate({},dt.date(2027,1,1))["good"]==0
    assert aggregate({},day)["missing"]==2
    assert len(cache_value(r))<=255 and cache_value(r).startswith("pv1:")
    a=automation_config()
    for branch in ("then","else"):
        assert a["actions"][-1][branch][-1]["target"]["entity_id"]==CACHE
        assert a["actions"][-1][branch][-1]["data"]["value"]==SUMMARY_TEMPLATE
    fixture={"lovelace":{"views":[{"path":"default_view","title":"Fotowoltaika i energia","cards":[
        {"type":"markdown","title":"PV telemetry / Grott"},
        {"type":"entities","title":OLD_CARD,"entities":["sensor.produkcja_pv_miesieczna","sensor.produkcja_pv_roczna"]}]}]}}
    plan=transform(fixture)
    assert len(plan)==1 and len(plan[0][2]["views"][0]["cards"])==3
    assert plan[0][2]["views"][0]["cards"][1]["title"]==NEW_CARD
    assert transform({"lovelace":plan[0][2]})==[]
    print("PASS: offline aggregation, cache and dashboard safeguards")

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

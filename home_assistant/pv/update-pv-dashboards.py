#!/usr/bin/env python3
"""Update stored Lovelace PV dashboards via the HA WebSocket API. No Core restart."""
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


import copy
import re
from collections import Counter

LOCAL = "sensor.vwhhd9u00p_"
POWER = "sensor.pv_audit_growatt_ac_w"
DAY = "sensor.pv_audit_growatt_energy_today"
DAY_SUM = "sensor.pv_audit_produkcja_dzienna"
SUM = "sensor.pv_produkcja_moc_chwilowa"
SOURCE = "sensor.pv_audit_growatt_source"
PUSH = LOCAL + "grott_last_data_push"
VIEW_PATH = "pv-telemetria"
VIEW_TITLE = "Fotowoltaika - telemetria"
MARKER = "PV telemetry / Grott"
DAY_PREFIX = """{% set l=states('sensor.vwhhd9u00p_generated_energy_today') %}
{% set c=states('sensor.garaz_total_energy_today') %}
{% set t=as_timestamp(now()) %}
{% set p=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}
{% set r=as_timestamp(states.sensor.garaz_total_energy_today.last_reported,0) %}
{% set lok=is_number(l) and 0 <= l|float(0) <= 150 and 0 <= t-p <= 720 and as_local(as_datetime(p)).date()==now().date() %}
{% set cok=is_number(c) and 0 <= c|float(0) <= 150 and 0 <= t-r <= 900 and as_local(as_datetime(r)).date()==now().date() %}
"""
DAY_STATE = DAY_PREFIX + "{{ l|float(0) if lok else c|float(0) if cok else none }}"
DAY_AVAIL = DAY_PREFIX + "{{ lok or cok }}"
FLOW = "/config/config_entries/flow"
REPLACE = {
    "sensor.garaz_total_output_power": POWER,
    "sensor.garaz_total_energy_today": DAY,
    "sensor.produkcja_pv_suma_dzienna": DAY_SUM,
    "sensor.sum_pv_current_production": SUM,
    "sensor.sum_produkcja_chwilowa": SUM,
    LOCAL + "output_power_2": POWER,
    LOCAL + "energy_today_2": DAY,
    LOCAL + "lifetime_energy_output_2": LOCAL + "generated_energy_total",
    LOCAL + "input_1_voltage_2": LOCAL + "pv1_voltage",
    LOCAL + "input_1_amperage_2": LOCAL + "pv1_current",
    LOCAL + "input_1_wattage_2": LOCAL + "pv1_watt",
    LOCAL + "input_2_voltage_2": LOCAL + "pv2_voltage",
    LOCAL + "input_2_amperage_2": LOCAL + "pv2_current",
    LOCAL + "input_2_wattage_2": LOCAL + "pv2_watt",
    LOCAL + "ac_frequency_2": LOCAL + "grid_frequency",
    LOCAL + "temperature": LOCAL + "inverter_temperature",
}
# Match numeric units before switching. Never rewrite historical series.
HISTORICAL = {"history-graph", "statistics-graph", "energy-date-selection",
              "energy-distribution", "energy-usage-graph", "energy-solar-graph",
              "custom:apexcharts-card", "custom:mini-graph-card"}
SIMPLE = {"entities", "glance", "entity", "tile", "gauge", "sensor", "button"}
# Cards with configured actions may perform device commands; leave them alone.
ACTION_FIELDS = {"tap_action", "hold_action", "double_tap_action", "features"}
WRAPPERS = {"vertical-stack", "horizontal-stack", "grid"}
ENTITY_RE = re.compile(r"\b(?:sensor|switch|number|select|button|binary_sensor)\.[a-z0-9_]+\b")

def root_dir():
    for d in (pathlib.Path("/config"), pathlib.Path("/homeassistant")):
        if (d / ".storage/core.config_entries").is_file() and (d / ".storage/core.entity_registry").is_file():
            return d
    raise RuntimeError("HA registry is not accessible; no changes made")

def read_registry(root):
    entries = json.loads((root / ".storage/core.config_entries").read_text())["data"]["entries"]
    entities = json.loads((root / ".storage/core.entity_registry").read_text())["data"]["entities"]
    return {x["entry_id"]: x for x in entries}, {x["entity_id"]: x for x in entities}

def modbus_ids(entries, registry):
    ids = {e["entry_id"] for e in entries.values()
           if e.get("domain") == "solax_modbus" and "growatt" in e.get("title","").lower()}
    # Include entities absent from the current state machine but still registered.
    return {e for e,r in registry.items() if r.get("config_entry_id") in ids}

def unit(states, entity):
    return states.get(entity,{}).get("attributes",{}).get("unit_of_measurement")

def eligible_replacements(states):
    result = {}
    for before, after in REPLACE.items():
        # DAY is created by this installer. Existing state may be unavailable.
        dst_unit = "kWh" if after == DAY else unit(states, after)
        if dst_unit is not None and unit(states,before) == dst_unit:
            result[before] = after
    return result

def row_entity(row):
    if isinstance(row,str):
        return row
    if isinstance(row,dict):
        return row.get("entity")
    return None

def plain_row(row):
    return isinstance(row,str) or (isinstance(row,dict) and
        row.get("type") in (None,"simple-entity") and not ACTION_FIELDS.intersection(row))

def history_card(card):
    return card.get("type") in HISTORICAL or card.get("graph") in ("line","bar")

def clean_card(card, bad, replace, counts):
    """Return a rewritten card or None; only known display structures are edited."""
    if not isinstance(card,dict):
        return card
    card = copy.deepcopy(card)
    typ = card.get("type","")
    direct = card.get("entity")
    if typ in SIMPLE | HISTORICAL and isinstance(direct,str) and direct in bad:
        counts["modbus_cards"] += 1
        return None
    if typ in SIMPLE and not history_card(card) and not ACTION_FIELDS.intersection(card):
        if isinstance(direct,str) and direct in replace:
            card["entity"] = replace[direct]
            counts["replaced"] += 1
            if isinstance(card.get("name"),str) and "chmur" in card["name"].lower():
                card["name"] = "Growatt - automatyczne zrodlo" if replace[direct] in (POWER,DAY) else card["name"]
    # Entities/glance/history lists: remove known stale Modbus entries.
    # Preserve graphs with historical production counters and all custom controls.
    if typ in {"entities","glance","history-graph","statistics-graph","custom:mini-graph-card"}:
        rows = card.get("entities")
        if isinstance(rows,list):
            new, seen = [], set()
            for row in rows:
                e = row_entity(row)
                if isinstance(e,str) and e in bad:
                    counts["modbus_rows"] += 1
                    continue
                old_e = e
                if typ in {"entities","glance"} and isinstance(e,str) and e in replace and plain_row(row):
                    e = replace[e]
                    if isinstance(row,str):
                        row=e
                    else:
                        row["entity"]=e
                        if isinstance(row.get("name"),str) and "chmur" in row["name"].lower() and e in (POWER,DAY):
                            row["name"]="Growatt - automatyczne zrodlo"
                    counts["replaced"] += 1
                # Only collapse identical simple rows resulting from a replacement.
                if typ in {"entities","glance"} and isinstance(row,str) and row in seen and (old_e in replace or row in replace.values()):
                    counts["duplicate_rows"] += 1
                    continue
                if isinstance(row,str):
                    seen.add(row)
                new.append(row)
            if rows and not new:
                counts["empty_cards"] += 1
                return None
            card["entities"]=new
    if typ == "custom:apexcharts-card" and isinstance(card.get("series"),list):
        old = card["series"]
        card["series"] = [s for s in old if not isinstance(s,dict) or s.get("entity") not in bad]
        counts["modbus_series"] += len(old)-len(card["series"])
        if old and not card["series"]:
            return None
    if typ in WRAPPERS and isinstance(card.get("cards"),list):
        children = [clean_card(c,bad,replace,counts) for c in card["cards"]]
        card["cards"] = [c for c in children if c is not None]
        if children and not card["cards"]:
            return None
    # Conditional cards: preserve the conditions and never rewrite actions.
    if typ == "conditional" and isinstance(card.get("card"),dict):
        child=clean_card(card["card"],bad,replace,counts)
        if child is None:
            return None
        card["card"]=child
    return card

def clean_config(config,bad,replace):
    result=copy.deepcopy(config)
    counts=Counter()
    for view in result.get("views",[]):
        if not isinstance(view,dict) or view.get("path")==VIEW_PATH:
            continue
        if view.get("strategy") or view.get("type") == "panel" or view.get("panel"):
            # Avoid invalidating single-card panel layouts.
            continue
        for parent in [view]+[s for s in view.get("sections",[]) if isinstance(s,dict)]:
            if isinstance(parent.get("cards"),list):
                parent["cards"]=[n for c in parent["cards"] if (n:=clean_card(c,bad,replace,counts)) is not None]
    return result,counts

def er(entity,name):
    return {"entity":entity,"name":name}

def entities(title,rows):
    return {"type":"entities","title":title,"show_header_toggle":False,"entities":rows}

def build_view():
    return {
        "title":VIEW_TITLE,"path":VIEW_PATH,"icon":"mdi:solar-power",
        "type":"masonry",
        "cards":[
            {"type":"markdown","title":MARKER,"content":
                """**Źródło Growatt:** {% set src=states('sensor.pv_audit_growatt_source') %}{{ 'Grott (lokalnie)' if src=='grott' else 'Chmura (awaryjnie)' if src=='cloud' else 'Brak świeżych danych' }}

**Ostatnia ramka MQTT:** {% set t=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}{% if t>0 %}{{ t|timestamp_custom('%d.%m.%Y %H:%M:%S',true) }} ({{ ((as_timestamp(now())-t)/60)|round(1) }} min temu){% else %}brak{% endif %}

Dane lokalne preferowane, chmura jako rezerwa. Liczniki rozliczeniowe i historia nie zostały zmienione."""},
            entities("Produkcja PV - teraz",[
                er(SUM,"Razem AC"),
                er(POWER,"Growatt AC - wybrane źródło"),
                er("sensor.pv_audit_solis_ac_w","Solis AC"),
                er(DAY_SUM,"Razem dzisiaj"),
                er(DAY,"Growatt dzisiaj - wybrane źródło"),
                er("sensor.solis_inverter_today_production","Solis dzisiaj"),
            ]),
            {"type":"history-graph","title":"Moc AC - ostatnie 24 h","hours_to_show":24,
             "entities":[er(POWER,"Growatt"),er("sensor.pv_audit_solis_ac_w","Solis"),er(SUM,"Razem")]},
            entities("Growatt - stringi DC (Grott)",[
                er(LOCAL+"pv_input_actual","Moc DC razem"),
                er(LOCAL+"pv1_watt","String 1 - moc"),er(LOCAL+"pv1_voltage","String 1 - napięcie"),
                er(LOCAL+"pv1_current","String 1 - prąd"),
                er(LOCAL+"pv2_watt","String 2 - moc"),er(LOCAL+"pv2_voltage","String 2 - napięcie"),
                er(LOCAL+"pv2_current","String 2 - prąd"),
            ]),
            entities("Growatt - sieć i temperatura (Grott)",[
                er(LOCAL+"phase_1_voltage","L1"),er(LOCAL+"phase_2_voltage","L2"),er(LOCAL+"phase_3_voltage","L3"),
                er(LOCAL+"grid_frequency","Częstotliwość"),
                er(LOCAL+"inverter_temperature","Temperatura falownika"),
                er(LOCAL+"generated_energy_total","Produkcja całkowita - odczyt falownika"),
            ]),
            entities("Solis - stringi DC (lokalnie)",[
                er("sensor.solis_inverter_pv1_power","String 1 - moc"),
                er("sensor.solis_inverter_pv1_voltage","String 1 - napięcie"),
                er("sensor.solis_inverter_pv1_current","String 1 - prąd"),
                er("sensor.solis_inverter_pv2_power","String 2 - moc"),
                er("sensor.solis_inverter_pv2_voltage","String 2 - napięcie"),
                er("sensor.solis_inverter_pv2_current","String 2 - prąd"),
                er("sensor.solis_inverter_inverter_temperature","Temperatura falownika"),
            ]),
            entities("Diagnostyka źródeł - porównanie",[
                er(SOURCE,"Aktywne źródło mocy"),
                er(PUSH,"Ostatnia publikacja Grott"),
                er(LOCAL+"pv_output_actual","Growatt - lokalnie"),
                er("sensor.garaz_total_output_power","Growatt - chmura (rezerwa)"),
                er(LOCAL+"generated_energy_today","Growatt - energia lokalnie"),
                er("sensor.garaz_total_energy_today","Growatt - energia z chmury"),
            ]),
            entities("Liczniki historyczne - bez zmian",[
                er("sensor.produkcja_pv_miesieczna","Produkcja miesięczna - stary licznik"),
                er("sensor.produkcja_pv_roczna","Produkcja roczna - stary licznik"),
            ]),
        ],
    }

def pv_score(config, bad):
    refs = set(ENTITY_RE.findall(json.dumps(config,ensure_ascii=False)))
    known = set(REPLACE) | set(REPLACE.values()) | {SUM,POWER,DAY_SUM,SOURCE}
    known |= {e for e in refs if e.startswith(("sensor.solis_inverter_","sensor.garaz_total_",LOCAL))}
    return len(refs & (known|bad))

def is_managed_view(v):
    return any(c.get("title")==MARKER for parent in [v]+[s for s in v.get("sections",[]) if isinstance(s,dict)]
               for c in parent.get("cards",[]) if isinstance(c,dict))

def create_day_helper():
    r=api(FLOW,{"handler":"template","show_advanced_options":True})
    if r.get("type")!="menu" or "sensor" not in r.get("menu_options",[]):
        raise RuntimeError("Template sensor menu not offered")
    p=FLOW+"/"+r["flow_id"]
    r=api(p,{"next_step_id":"sensor"})
    if r.get("type")!="form":
        raise RuntimeError("Template sensor form not offered")
    r=api(p,{"name":"PV Audit Growatt Energy Today","device_class":"energy",
             "unit_of_measurement":"kWh","state":DAY_STATE,
             "additional_options":{"availability":DAY_AVAIL}})
    if r.get("type")!="create_entry":
        raise RuntimeError("Day helper creation failed: "+str(r.get("errors",{})))
    for _ in range(15):
        st=api("/states/"+DAY,missing_ok=True)
        if st and st.get("attributes",{}).get("friendly_name")=="PV Audit Growatt Energy Today":
            return
        time.sleep(1)
    raise RuntimeError("Day helper not confirmed; dashboard unchanged")

def check_day_existing(entries, registry, states):
    if DAY not in registry and DAY not in states:
        return False
    entry=entries.get(registry.get(DAY,{}).get("config_entry_id"),{})
    opts=entry.get("options",{})
    if entry.get("domain")!="template" or opts.get("state")!=DAY_STATE or opts.get("additional_options",{}).get("availability")!=DAY_AVAIL:
        raise RuntimeError("Existing daily helper has different configuration; refusing to overwrite")
    return True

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

def self_test():
    bad={"sensor.bad_modbus"}
    mapping={"sensor.old":POWER}
    fixture={"views":[{"path":"pv","cards":[
        {"type":"entities","entities":["sensor.old",POWER,"sensor.bad_modbus",{"entity":"sensor.other","name":"Other"}]},
        {"type":"history-graph","entities":["sensor.old","sensor.bad_modbus"]},
        {"type":"custom:apexcharts-card","series":[{"entity":"sensor.bad_modbus"},{"entity":"sensor.old"}]},
        {"type":"tile","entity":"sensor.old","tap_action":{"action":"perform-action"}},
        {"type":"vertical-stack","cards":[{"type":"gauge","entity":"sensor.bad_modbus"}]},
    ]}]}
    result,c=clean_config(fixture,bad,mapping)
    cards=result["views"][0]["cards"]
    assert cards[0]["entities"]==[POWER,{"entity":"sensor.other","name":"Other"}]
    assert cards[1]["entities"]==["sensor.old"]
    assert cards[2]["series"]==[{"entity":"sensor.old"}]
    assert cards[3]["entity"]=="sensor.old" and len(cards)==4
    assert c["replaced"]==1 and c["modbus_rows"]==2 and c["modbus_series"]==1
    assert clean_config(result,bad,mapping)[0]==result
    assert is_managed_view(build_view())
    assert fixture["views"][0]["cards"][0]["entities"][0]=="sensor.old"
    print("PASS: offline dashboard transformation tests")

def run(args):
    root=root_dir()
    entries,registry=read_registry(root)
    states={s["entity_id"]:s for s in api("/states")}
    for e in (POWER,DAY_SUM,SUM,SOURCE,PUSH):
        if e not in states:
            raise RuntimeError("Missing prerequisite entity: "+e)
    day_exists=check_day_existing(entries,registry,states)
    bad=modbus_ids(entries,registry)
    replace=eligible_replacements(states)
    print("Confirmed Growatt Modbus registry entities:",len(bad))
    print("Unit-compatible display replacements:",len(replace))
    print("Daily Growatt display helper:", "exists" if day_exists else "to create")
    ws=WS()
    try:
        dashboards=read_dashboards(ws,root)
        if not dashboards:
            raise RuntimeError("No stored editable dashboards found; no changes made")
        # Prefer dashboard already containing PV references; default as tie-breaker.
        managed=[p for p,c in dashboards.items() if any(is_managed_view(v) for v in c["views"] if isinstance(v,dict))]
        if len(managed)>1:
            raise RuntimeError("Multiple managed PV views found; refusing ambiguous edit")
        target=managed[0] if managed else max(dashboards,key=lambda p:(pv_score(dashboards[p],bad),p in (None,"lovelace")))
        plans=[]
        for path,cfg in dashboards.items():
            new,counts=clean_config(cfg,bad,replace)
            if path==target:
                existing=[v for v in new["views"] if isinstance(v,dict) and (is_managed_view(v) or v.get("path")==VIEW_PATH)]
                if len(existing)>1:
                    raise RuntimeError("Multiple managed or conflicting PV views; no changes made")
                if existing and not is_managed_view(existing[0]):
                    raise RuntimeError("PV view path collision; no changes made")
                if not existing:
                    new["views"].append(build_view())
                    counts["new_view"]+=1
                telemetry_path=(existing[0].get("path") or str(new["views"].index(existing[0]))) if existing else VIEW_PATH
                # Leave existing managed view untouched (no override of user edits).
            remaining=set(ENTITY_RE.findall(json.dumps(new))) & bad
            if remaining:
                print("Unchanged Modbus references in custom/panel/condition contexts:",path,len(remaining))
                for e in sorted(remaining):
                    print("  REVIEW:",e)
            print("Dashboard:",path or "lovelace","PV score:",pv_score(cfg,bad),"changes:",dict(counts))
            if new!=cfg:
                plans.append((path,cfg,new))
        print("Telemetry view:",(target or "lovelace")+"/"+telemetry_path)
        if not args.apply:
            print("AUDIT ONLY. Re-run with --apply.")
            return
        if not plans and day_exists:
            print("PASS: no changes needed.")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("pv-grott-"+str(time.time_ns())+".json")
        with backup.open("x") as f:
            json.dump({"dashboards":[{"url_path":p,"config":o} for p,o,_ in plans]},f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        if not day_exists:
            create_day_helper()
            print("CREATED:",DAY)
        # Re-read before every write to avoid overwriting concurrent edits.
        applied=[]
        try:
            for path,old,new in plans:
                kwargs={"url_path":path} if path is not None else {}
                if ws.call("lovelace/config",**kwargs)!=old:
                    raise RuntimeError("Dashboard edited concurrently: "+str(path))
                ws.call("lovelace/config/save",config=new,**kwargs)
                applied.append((path,old,new))
                if ws.call("lovelace/config",**kwargs)!=new:
                    raise RuntimeError("Dashboard save not verified: "+str(path))
                print("UPDATED:",path or "lovelace")
        except Exception:
            for path,old,new in reversed(applied):
                try:
                    kwargs={"url_path":path} if path is not None else {}
                    if ws.call("lovelace/config",**kwargs)==new:
                        ws.call("lovelace/config/save",config=old,**kwargs)
                        print("ROLLED BACK:",path or "lovelace")
                    else:
                        print("Rollback skipped due to unexpected change:",path,file=sys.stderr)
                except Exception:
                    print("Rollback not confirmed:",path,file=sys.stderr)
            if not day_exists:
                print("New display-only day helper remains installed.",file=sys.stderr)
            raise
        print("PASS: dashboard saved and verified. Energy dashboard and integrations unchanged.")
        print("Refresh browser. No HA restart. Open /"+(target or "lovelace")+"/"+telemetry_path)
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
            run(args)
    except Exception as exc:
        print("ERROR:",type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

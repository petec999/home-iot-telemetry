#!/usr/bin/env python3
"""Finish verified PV forecast links and remember last valid readings for display only."""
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
import datetime as dt
import math
from zoneinfo import ZoneInfo

ZONE=ZoneInfo("Europe/Warsaw")
FLOW="/config/config_entries/flow"
SUBFLOW="/config/config_entries/subentries/flow"
SOLIS="sensor.solis_energy_today"
GROTT="sensor.vwhhd9u00p_generated_energy_total"
ARCHIVE="pv_history:growatt_archive_2026"
CARD="Prognoza PV – kontrola"
NEW_CARD="Prognoza PV – pięć połaci"
# HA convention: 0=N, 90=E, 180=S, 270=W.
# SW and NE are compass-sector estimates supplied by the owner.
# Horizontal plane: azimuth is retained as SW but is immaterial.
PLAN=[
    {"name":"PV Solis SW 4.44 kWp","group":"Solis","power":4440,"az":225,"tilt":25,"old":"J9NA","base":"J9NA"},
    {"name":"PV Solis NE 2.22 kWp","group":"Solis","power":2220,"az":45,"tilt":25,"old":None,"base":"J9NA"},
    {"name":"PV Growatt poziom 3 kWp","group":"Growatt","power":3000,"az":225,"tilt":0,"old":"62EP","base":"62EP"},
    {"name":"PV Growatt SW 3 kWp","group":"Growatt","power":3000,"az":225,"tilt":25,"old":None,"base":"62EP"},
    {"name":"PV Growatt NE 3 kWp","group":"Growatt","power":3000,"az":45,"tilt":25,"old":None,"base":"62EP"},
]
OLD_PLAN={"62EP":{"modules_power":1,"azimuth":180,"declination":25},
          "J9NA":{"modules_power":6000,"azimuth":180,"declination":25}}
ANGLE_CHOICES={"declination_source":"fixed","azimuth_source":"fixed"}

def root_dir():
    for d in (pathlib.Path("/config"),pathlib.Path("/homeassistant")):
        if (d/".storage/core.config_entries").is_file() and (d/".storage/core.entity_registry").is_file():
            return d
    raise RuntimeError("HA registry not accessible")

def load(root):
    entries=json.loads((root/".storage/core.config_entries").read_text())["data"]["entries"]
    registry=json.loads((root/".storage/core.entity_registry").read_text())["data"]["entities"]
    return {e["entry_id"]:e for e in entries},{e["entity_id"]:e for e in registry}

def live_forecasts(ws):
    return {e["entry_id"]:e for e in ws.call("config_entries/get",domain="forecast_solar")}

def plane_data(p):
    return {"modules_power":p["power"],"azimuth":p["az"],"declination":p["tilt"]}

def plane(e):
    sub=e.get("subentries") or []
    if isinstance(sub,dict):
        sub=list(sub.values())
    if len(sub)!=1 or sub[0].get("subentry_type")!="plane":
        raise RuntimeError("Expected exactly one Forecast.Solar plane: "+e["entry_id"][-4:])
    a=sub[0]
    if not isinstance(a.get("subentry_id"),str) or not isinstance(a.get("data"),dict):
        raise RuntimeError("Missing plane registry information")
    return a

def location(e):
    d=e.get("data",{})
    if not d:
        return {}
    if set(d)=={"latitude","longitude"} and all(isinstance(d[k],(int,float)) and math.isfinite(d[k]) for k in d):
        return d.copy()
    raise RuntimeError("Unexpected Forecast.Solar location format; no location changed")

def identify(entries):
    forecasts={k:e for k,e in entries.items() if e.get("domain")=="forecast_solar"}
    bases={}
    for suffix in OLD_PLAN:
        matched=[e for k,e in forecasts.items() if k.endswith(suffix)]
        if len(matched)!=1:
            raise RuntimeError("Expected original Forecast.Solar entry "+suffix)
        e=matched[0]
        if e.get("disabled_by"):
            raise RuntimeError("Original forecast is disabled")
        # No paid key, shading or inverter limits have been supplied.
        # Do not silently drop any non-default existing options.
        opt=e.get("options",{})
        if any(v not in (None,"",0,False) for v in opt.values()):
            raise RuntimeError("Original forecast has non-default options; review manually")
        bases[suffix]=e
    used=set()
    assigned={}
    for p in PLAN:
        name=p["name"]
        expected=plane_data(p)
        if p["old"]:
            e=bases[p["old"]]
            if plane(e)["data"] not in (OLD_PLAN[p["old"]],expected):
                raise RuntimeError("Original plane parameters changed since audit: "+p["old"])
            assigned[name]=e["entry_id"]
            used.add(e["entry_id"])
            continue
        candidates=[]
        for eid,e in forecasts.items():
            if eid in used or eid in {x["entry_id"] for x in bases.values()}:
                continue
            if plane(e)["data"]==expected and location(e)==location(bases[p["base"]]):
                if e.get("disabled_by"):
                    raise RuntimeError("Matching forecast plane is disabled")
                if any(v not in (None,"",0,False) for v in e.get("options",{}).values()):
                    raise RuntimeError("Matching plane has non-default forecast options")
                candidates.append(eid)
            elif e.get("title")==name:
                raise RuntimeError("Existing named forecast has mismatching configuration: "+name)
        if len(candidates)>1:
            raise RuntimeError("Duplicate matching forecast plane: "+name)
        if candidates:
            assigned[name]=candidates[0]
            used.add(candidates[0])
    extra=set(forecasts)-used
    if extra:
        raise RuntimeError("Unrelated or duplicate Forecast.Solar entries present; no automatic changes")
    return bases,assigned

def prefs_plan(prefs,assigned,allowed_entries):
    sources=copy.deepcopy(prefs.get("energy_sources",[]))
    solar=[g for g in sources if g.get("type")=="solar"]
    if len(solar)!=3 or {g.get("stat_energy_from") for g in solar}!={SOLIS,GROTT,ARCHIVE}:
        raise RuntimeError("Unexpected system Energy solar sources; no forecast attachment")
    ids=list(assigned.values())
    if len(ids)!=5 or len(set(ids))!=5:
        raise RuntimeError("Five distinct forecast entries required")
    for g in solar:
        old=g.get("config_entry_solar_forecast") or []
        if not isinstance(old,list) or set(old)-allowed_entries:
            raise RuntimeError("Unrelated existing forecast attachment; no automatic change")
        stat=g["stat_energy_from"]
        if stat==ARCHIVE:
            g["config_entry_solar_forecast"]=None
        else:
            group="Solis" if stat==SOLIS else "Growatt"
            g["config_entry_solar_forecast"]=[assigned[p["name"]] for p in PLAN if p["group"]==group]
    return sources

def preflight_prefs(prefs,allowed_entries):
    # Validate exactly the currently audited installation before any flow.
    fake={p["name"]:"placeholder"+str(i) for i,p in enumerate(PLAN)}
    prefs_plan(prefs,fake,allowed_entries)

def step(r,expected):
    if r.get("type")!="form" or r.get("step_id")!=expected or not r.get("flow_id") or r.get("errors"):
        raise RuntimeError("Unexpected forecast config flow step: "+str(r.get("type"))+"/"+str(r.get("step_id")))

def reconfigure(e,p):
    a=plane(e)
    r=api(SUBFLOW,{"handler":[e["entry_id"],"plane"],"subentry_id":a["subentry_id"]})
    step(r,"reconfigure")
    url=SUBFLOW+"/"+r["flow_id"]
    r=api(url,ANGLE_CHOICES)
    step(r,"reconfigure_plane")
    r=api(url,plane_data(p))
    if r.get("type")!="abort" or r.get("reason")!="reconfigure_successful":
        raise RuntimeError("Plane reconfiguration not confirmed: "+p["name"])
    print("UPDATED:",p["name"])

def create(loc,p):
    r=api(FLOW,{"handler":"forecast_solar"})
    step(r,"user")
    url=FLOW+"/"+r["flow_id"]
    r=api(url,{**ANGLE_CHOICES,"location":"fixed" if loc else "home"})
    step(r,"plane")
    data=plane_data(p)
    if loc:
        data["coordinates"]=loc
    r=api(url,data)
    result=r.get("result")
    if r.get("type")!="create_entry" or not isinstance(result,dict) or not result.get("entry_id"):
        raise RuntimeError("Forecast plane creation not confirmed: "+p["name"])
    print("CREATED:",p["name"])
    return result["entry_id"]

def wait_registry(root,assigned):
    # The supported flows write the config registry asynchronously.
    # No direct editing of .storage and no extra reload/API forecast requests.
    for _ in range(35):
        entries,registry=load(root)
        if all(eid in entries and plane(entries[eid])["data"]==plane_data(p)
               for p in PLAN for eid in [assigned[p["name"]]]):
            return entries,registry
        time.sleep(1)
    raise RuntimeError("Stored plane configuration not yet confirmed; rerun safely")

def forecast_entities(registry,assigned):
    keys=("energy_production_today","energy_production_tomorrow")
    rows={}
    for p in PLAN:
        eid=assigned[p["name"]]
        found={}
        for key in keys:
            candidates=[entity for entity,r in registry.items()
                        if r.get("config_entry_id")==eid and r.get("unique_id")==eid+"_"+key
                        and entity.startswith("sensor.") and not r.get("disabled_by")]
            if len(candidates)!=1:
                return None
            found[key]=candidates[0]
        rows[p["name"]]=found
    return rows

def states_map():
    return {s["entity_id"]:s for s in api("/states")}

def read_number(states,e):
    s=states.get(e,{})
    try:
        value=float(s["state"])
    except (ValueError,TypeError,KeyError):
        return None
    if not math.isfinite(value) or value<0 or s.get("attributes",{}).get("unit_of_measurement")!="kWh":
        return None
    try:
        reported=dt.datetime.fromisoformat(s["last_reported"].replace("Z","+00:00"))
        age=(dt.datetime.now(dt.timezone.utc)-reported).total_seconds()
    except (ValueError,TypeError,KeyError):
        return None
    return value if 0<=age<=7200 else None

def card_content(entities):
    # Use exact registered entity IDs and require complete, fresh data for totals.
    rows=[]
    for p in PLAN:
        e=entities[p["name"]]
        rows.append([p["group"],p["name"].removeprefix("PV "),e["energy_production_today"],e["energy_production_tomorrow"]])
    j=String_template_start + json.dumps(rows,ensure_ascii=False) + String_template_end
    return j

String_template_start="{% set rows="
String_template_end=r""" %}
{%- macro fmt(e) -%}
{%- set v=states(e) -%}
{%- if is_number(v) and v|float(0)>=0 and state_attr(e,'unit_of_measurement')=='kWh' and 0<=as_timestamp(now())-as_timestamp(states[e].last_reported,0)<=7200 -%}
{{ v|float|round(2) }} kWh
{%- else -%}brak danych{%- endif -%}
{%- endmacro -%}
{%- macro total(group,col) -%}
{%- set n=namespace(sum=0,ok=true) -%}
{%- for r in rows if group=='PV' or r[0]==group -%}
{%- set e=r[col] -%}{%- set v=states(e) -%}
{%- if is_number(v) and v|float(0)>=0 and state_attr(e,'unit_of_measurement')=='kWh' and 0<=as_timestamp(now())-as_timestamp(states[e].last_reported,0)<=7200 -%}
{%- set n.sum=n.sum+v|float -%}
{%- else -%}{%- set n.ok=false -%}{%- endif -%}
{%- endfor -%}
{{ n.sum|round(2) ~ ' kWh' if n.ok else 'niepełna prognoza' }}
{%- endmacro %}

| Instalacja | Dzisiaj | Jutro |
|---|---:|---:|
| Solis 6,66 kWp | {{ total('Solis',2) }} | {{ total('Solis',3) }} |
| Growatt 9 kWp | {{ total('Growatt',2) }} | {{ total('Growatt',3) }} |
| **Razem 15,66 kWp** | **{{ total('PV',2) }}** | **{{ total('PV',3) }}** |

| Połać | Jutro |
|---|---:|
{% for r in rows %}| {{r[1]}} | {{fmt(r[3])}} |
{% endfor %}

Prognoza z pięciu osobnych orientacji, bez szacowania brakujących odczytów jako zera. Azymuty SW/NE przyjęte jako 225°/45°. Pozioma połać: 0°. Model nie został jeszcze skalibrowany na zacienienie. Adaptive pozostaje bez zmian.
"""

def view_parents(v):
    yield v
    for s in v.get("sections",[]):
        if isinstance(s,dict):
            yield s

def find_card(dashboards):
    matches=[]
    for path,cfg in dashboards.items():
        for v in cfg.get("views",[]):
            if not isinstance(v,dict) or v.get("title")!="Fotowoltaika i energia":
                continue
            for parent in view_parents(v):
                for card in parent.get("cards",[]):
                    if isinstance(card,dict) and card.get("type")=="markdown" and card.get("title") in (CARD,NEW_CARD):
                        matches.append((path,card))
    if len(matches)!=1:
        raise RuntimeError("Expected one managed forecast card in PV view")
    return matches[0]

def update_card(ws,root,entities):
    dashboards=read_dashboards(ws,root)
    path,old_card=find_card(dashboards)
    old=dashboards[path]
    new=copy.deepcopy(dashboards)
    _,c=find_card(new)
    c.update({"title":NEW_CARD,"content":card_content(entities)})
    config=new[path]
    kwargs={"url_path":path} if path is not None else {}
    if config!=old:
        if ws.call("lovelace/config",**kwargs)!=old:
            raise RuntimeError("Dashboard edited concurrently")
        ws.call("lovelace/config/save",config=config,**kwargs)
        if ws.call("lovelace/config",**kwargs)!=config:
            raise RuntimeError("Forecast card save not verified")
    print("VERIFIED: forecast card updated")

def run(apply):
    root=root_dir()
    entries,registry=load(root)
    bases,assigned=identify(entries)
    ws=WS()
    try:
        live=live_forecasts(ws)
        if set(live)!={k for k,e in entries.items() if e.get("domain")=="forecast_solar"}:
            raise RuntimeError("Live forecast entries differ from stored configuration")
        prefs=ws.call("energy/get_prefs")
        preflight_prefs(prefs,set(live))
        dashboards=read_dashboards(ws,root)
        path,_=find_card(dashboards)
        for p in PLAN:
            name=p["name"]
            eid=assigned.get(name)
            action="CREATE" if eid is None else "KEEP" if plane(entries[eid])["data"]==plane_data(p) else "RECONFIGURE"
            print("PLAN",action,name,plane_data(p))
        if not apply:
            print("AUDIT ONLY; no changes made")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("forecast-planes-before-"+str(time.time_ns())+".json")
        fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f:
            json.dump({"old_energy_preferences":prefs,
                       "old_dashboard":{"url_path":path,"config":dashboards[path]},
                       "old_forecast_entries":[{"entry_id":eid,"title":entries[eid].get("title"),
                         "plane":plane(entries[eid])} for eid in live]},f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        for p in PLAN:
            name=p["name"]
            eid=assigned.get(name)
            if eid is None:
                eid=create(location(bases[p["base"]]),p)
                assigned[name]=eid
            elif plane(entries[eid])["data"]!=plane_data(p):
                reconfigure(entries[eid],p)
            # Config-entry title only; existing entity IDs remain unchanged.
            if live_forecasts(ws).get(eid,{}).get("title")!=name:
                ws.call("config_entries/update",entry_id=eid,title=name)
        entries,registry=wait_registry(root,assigned)
        if set(identify(entries)[1].values())!=set(assigned.values()):
            raise RuntimeError("Final plane inventory differs from plan")
        live=live_forecasts(ws)
        if set(live)!=set(assigned.values()):
            raise RuntimeError("Unexpected live forecast inventory")
        for p in PLAN:
            eid=assigned[p["name"]]
            print("PLANE",p["name"],"state",live[eid].get("state"),"verified",plane(entries[eid])["data"]==plane_data(p))
        if any(live[eid].get("state")!="loaded" for eid in assigned.values()):
            print("NOTICE: not all forecasts loaded (possible provider limit). Existing forecast entries kept.")
            print("Energy and dashboard not changed; rerun after the integrations report loaded.")
            return
        entities=forecast_entities(registry,assigned)
        if entities is None:
            # Entity registry may be saved later than the config entries.
            for _ in range(20):
                time.sleep(1)
                _,registry=load(root)
                entities=forecast_entities(registry,assigned)
                if entities:
                    break
        if not entities:
            raise RuntimeError("Forecast sensor registry not confirmed; Energy/dashboard unchanged, rerun safely")
        states=states_map()
        sums={"Solis":0.0,"Growatt":0.0}
        complete=True
        for p in PLAN:
            e=entities[p["name"]]["energy_production_tomorrow"]
            val=read_number(states,e)
            print("TOMORROW",p["name"],e,val if val is not None else "unavailable/stale")
            if val is None:
                complete=False
            else:
                sums[p["group"]]+=val
        if not complete:
            print("NOTICE: forecast not complete; no Energy/dashboard changes, rerun once all sensors have valid data")
            return
        print("FORECAST TOMORROW kWh:",json.dumps({**{k:round(v,3) for k,v in sums.items()},"total":round(sum(sums.values()),3)}))
        latest=ws.call("energy/get_prefs")
        if latest!=prefs:
            raise RuntimeError("Energy preferences changed concurrently")
        planned=prefs_plan(prefs,assigned,set(live))
        if planned!=prefs["energy_sources"]:
            ws.call("energy/save_prefs",energy_sources=planned)
        saved=ws.call("energy/get_prefs")
        if saved.get("energy_sources")!=planned or any(saved.get(k)!=prefs.get(k) for k in ("device_consumption","device_consumption_water")):
            raise RuntimeError("Energy attachment not verified; backup available")
        print("VERIFIED: Energy forecasts assigned 2 to Solis, 3 to Grott, 0 to historical archive")
        forecast=ws.call("energy/solar_forecast")
        print("Energy forecast series:",len(forecast.get("forecasts",forecast)) if isinstance(forecast,dict) else "unexpected response")
        update_card(ws,root,entities)
        print("PASS: all five physical planes configured; forecasts attached, PV dashboard updated.")
        print("No changes to actual energy counters, history, Adaptive or polling intervals. No HA Core restart.")
    finally:
        ws.close()

def self_test():
    assert sum(p["power"] for p in PLAN)==15660
    assert sum(p["power"] for p in PLAN if p["group"]=="Solis")==6660
    assert sum(p["power"] for p in PLAN if p["group"]=="Growatt")==9000
    assigned={p["name"]:str(i) for i,p in enumerate(PLAN)}
    prefs={"energy_sources":[{"type":"solar","stat_energy_from":x,"config_entry_solar_forecast":None} for x in (SOLIS,GROTT,ARCHIVE)]}
    result=prefs_plan(prefs,assigned,set())
    assert result[0]["config_entry_solar_forecast"]==["0","1"]
    assert result[1]["config_entry_solar_forecast"]==["2","3","4"]
    assert result[2]["config_entry_solar_forecast"] is None
    assert prefs["energy_sources"][0]["config_entry_solar_forecast"] is None
    fake={p["name"]:{"energy_production_today":"sensor.test_today_"+str(i),"energy_production_tomorrow":"sensor.test_tomorrow_"+str(i)} for i,p in enumerate(PLAN)}
    assert "sensor.test_tomorrow_4" in card_content(fake)
    print("PASS: plane power sums and non-overlapping forecast assignments")

GROUPS = json.loads("[{\"key\":\"pv_ostatni_growatt_dc\",\"name\":\"PV Ostatni Growatt DC\",\"title\":\"Growatt - stringi DC (Grott)\",\"source\":\"growatt\",\"rows\":[[\"sensor.vwhhd9u00p_pv1_voltage\",\"String 1 – napięcie\",\"V\",0,1600],[\"sensor.vwhhd9u00p_pv1_current\",\"String 1 – prąd\",\"A\",0,100],[\"sensor.vwhhd9u00p_pv1_watt\",\"String 1 – moc\",\"W\",0,16000],[\"sensor.vwhhd9u00p_pv2_voltage\",\"String 2 – napięcie\",\"V\",0,1600],[\"sensor.vwhhd9u00p_pv2_current\",\"String 2 – prąd\",\"A\",0,100],[\"sensor.vwhhd9u00p_pv2_watt\",\"String 2 – moc\",\"W\",0,16000],[\"sensor.vwhhd9u00p_pv_input_actual\",\"Moc DC razem\",\"W\",0,20000]]},{\"key\":\"pv_ostatni_growatt_ac\",\"name\":\"PV Ostatni Growatt AC\",\"title\":\"Growatt - sieć i temperatura (Grott)\",\"source\":\"growatt\",\"rows\":[[\"sensor.vwhhd9u00p_generated_energy_total\",\"Licznik całkowity\",\"kWh\",0,100000000],[\"sensor.vwhhd9u00p_grid_frequency\",\"Częstotliwość\",\"Hz\",0,100],[\"sensor.vwhhd9u00p_inverter_temperature\",\"Temperatura falownika\",\"°C\",-50,160],[\"sensor.vwhhd9u00p_phase_1_voltage\",\"Napięcie L1\",\"V\",0,500],[\"sensor.vwhhd9u00p_phase_2_voltage\",\"Napięcie L2\",\"V\",0,500],[\"sensor.vwhhd9u00p_phase_3_voltage\",\"Napięcie L3\",\"V\",0,500]]},{\"key\":\"pv_ostatni_solis_dc\",\"name\":\"PV Ostatni Solis DC\",\"title\":\"Solis - stringi DC (lokalnie)\",\"source\":\"solis\",\"rows\":[[\"sensor.pv_audit_solis_dc_w\",\"Moc DC razem\",\"W\",0,16000],[\"sensor.pv_audit_solis_pv1_w\",\"String 1 – moc\",\"W\",0,16000],[\"sensor.pv_audit_solis_pv2_w\",\"String 2 – moc\",\"W\",0,16000],[\"sensor.solis_inverter_inverter_temperature\",\"Temperatura falownika\",\"°C\",-50,160],[\"sensor.solis_inverter_pv1_current\",\"String 1 – prąd\",\"A\",0,100],[\"sensor.solis_inverter_pv1_voltage\",\"String 1 – napięcie\",\"V\",0,1600],[\"sensor.solis_inverter_pv2_current\",\"String 2 – prąd\",\"A\",0,100],[\"sensor.solis_inverter_pv2_voltage\",\"String 2 – napięcie\",\"V\",0,1600]]}]")
CAPTURE = "{% set raw=states(cache) %}\n{% set old=raw[8:]|from_json([]) if raw.startswith('pvlast1:') else [] %}\n{% set old=old if old is sequence and old is not string and old|length==rows|length else [] %}\n{% set nowts=as_timestamp(now()) %}\n{% set gts=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}\n{% set st=states.sensor.solis_inverter_load_power %}\n{% set sts=as_timestamp(st.last_reported,0) if st is not none else 0 %}\n{% set fresh=(gts>0 and 0<=nowts-gts<=900) if source=='growatt' else (has_value('sensor.solis_inverter_load_power') and sts>0 and 0<=nowts-sts<=180) %}\n{% set n=namespace(out=[]) %}\n{% for r in rows %}{% set e=r[0] %}{% set v=states(e) %}\n{% set t=as_timestamp(states[e].last_reported,0) if has_value(e) else 0 %}\n{% if fresh and is_number(v) and state_attr(e,'unit_of_measurement')==r[2] and r[3]<=v|float(0)<=r[4] and 0<t<=nowts %}\n{% set n.out=n.out+[[v|float|round(3),t|int]] %}\n{% else %}{% set n.out=n.out+[(old[loop.index0] if old else none)] %}{% endif %}\n{% endfor %}\npvlast1:{{ n.out|to_json }}"
DISPLAY = "{% set raw=states(cache) %}\n{% set old=raw[8:]|from_json([]) if raw.startswith('pvlast1:') else [] %}\n{% set old=old if old is sequence and old is not string and old|length==rows|length else [] %}\n{% set nowts=as_timestamp(now()) %}\n{% set gts=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}\n{% set st=states.sensor.solis_inverter_load_power %}\n{% set sts=as_timestamp(st.last_reported,0) if st is not none else 0 %}\n{% set fresh=(gts>0 and 0<=nowts-gts<=900) if source=='growatt' else (has_value('sensor.solis_inverter_load_power') and sts>0 and 0<=nowts-sts<=180) %}\n{% if fresh %}**Telemetria lokalna aktywna.**{% elif is_state('sun.sun','below_horizon') %}**Noc – falownik nie nadaje.** Pokazano ostatnie zapisane wartości, nie aktualne pomiary.{% else %}**Brak świeżej telemetrii lokalnej.** Pokazano ostatnie zapisane wartości.{% endif %}\n\n| Parametr | Wartość | Odczyt |\n|---|---:|---|\n{% for r in rows -%}\n{% set e=r[0] %}{% set v=states(e) %}{% set x=old[loop.index0] if old else none %}\n{% if fresh and is_number(v) and state_attr(e,'unit_of_measurement')==r[2] and r[3]<=v|float(0)<=r[4] -%}\n| {{r[1]}} | {{v|float|round(3)}} {{r[2]}} | bieżący |\n{% elif x is sequence and x is not string and x|length==2 and is_number(x[0]) and is_number(x[1]) and 0<x[1]|float(0)<=nowts -%}\n| {{r[1]}} | {{x[0]}} {{r[2]}} | {{as_local(as_datetime(x[1])).strftime('%d.%m %H:%M')}} · ostatni |\n{% else -%}\n| {{r[1]}} | — | brak zapisu |\n{% endif -%}\n{% endfor %}\n\nDane rozliczeniowe i surowa dostępność czujników pozostają bez zmian."
NIGHT_SUMMARY = "<!-- pv-night-summary-v1 -->\n{% set night=is_state('sun.sun','below_horizon') %}\n{% set l=states('sensor.pv_audit_solis_ac_w') %}\n{% set g=states('sensor.pv_audit_growatt_ac_w') %}\n{% set sd=states('sensor.solis_energy_today') %}\n{% set gd=states('sensor.pv_audit_growatt_energy_today') %}\n{% set total=states('sensor.pv_audit_produkcja_dzienna') %}\n{% set sok=is_number(sd) and as_local(states.sensor.solis_energy_today.last_reported).date()==now().date() %}\n{% set gok=is_number(gd) and as_local(states.sensor.pv_audit_growatt_energy_today.last_reported).date()==now().date() %}\n**{{ 'Noc – falowniki w spoczynku, jeżeli brak lokalnych danych' if night else 'Produkcja bieżąca' }}**\n\n| Instalacja | Moc AC | Energia dzisiaj |\n|---|---:|---:|\n| Solis | {{ l ~ ' W' if is_number(l) else 'noc / brak pomiaru' if night else 'brak pomiaru' }} | {{ sd ~ ' kWh' if sok else 'brak danych' }} |\n| Growatt | {{ g ~ ' W' if is_number(g) else 'noc / brak pomiaru' if night else 'brak pomiaru' }} | {{ gd ~ ' kWh' if gok else 'brak danych' }} |\n| Razem | {{ ((l|float+g|float)|round(1)) ~ ' W' if is_number(l) and is_number(g) else 'noc / niepełny pomiar' if night else 'niepełny pomiar' }} | {{ total ~ ' kWh' if is_number(total) else 'brak danych' }} |\n\nBrak pomiaru nie jest zamieniany na fałszywy odczyt 0 W."

import urllib.parse
NIGHT_ID="pv_last_good_telemetry_v1"
NIGHT_DESC="Managed display-only last-valid PV snapshots v1."
NIGHT_TAG="pvlast1:"
NIGHT_MARK="<!-- pv-last-good-v1 -->"
CURRENT_CARD="Produkcja PV - teraz"

def cache_id(group):
    return "input_text."+group["key"]

def context(group):
    return "{% set rows="+json.dumps(group["rows"],ensure_ascii=False)+" %}{% set cache="+json.dumps(cache_id(group))+" %}{% set source="+json.dumps(group["source"])+" %}\n"

def capture_template(group):
    return context(group)+CAPTURE

def display_template(group):
    return NIGHT_MARK+"\n"+context(group)+DISPLAY

def numeric(value):
    try:
        n=float(value)
        return n if math.isfinite(n) else None
    except (ValueError,TypeError):
        return None

def epoch(value):
    try:
        if isinstance(value,(int,float)):
            return int(value)
        return int(dt.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp())
    except (ValueError,TypeError,AttributeError,OverflowError):
        return 0

def valid_sample(value,stamp,row,now):
    return (value is not None and row[3]<=value<=row[4] and 0<stamp<=now+1)

def unpack_cache(raw,count):
    if not isinstance(raw,str) or not raw.startswith(NIGHT_TAG):
        return [None]*count
    try:
        data=json.loads(raw[len(NIGHT_TAG):])
    except ValueError:
        return [None]*count
    return data if isinstance(data,list) and len(data)==count else [None]*count

def pack_cache(rows):
    raw=NIGHT_TAG+json.dumps(rows,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    if len(raw)>255:
        raise RuntimeError("Last-value snapshot exceeds HA input_text limit")
    return raw

def history_samples(rows):
    # Bounded history read, no changes to Recorder. Exact state values, not averages.
    end=dt.datetime.now(dt.timezone.utc)
    start=end-dt.timedelta(hours=24)
    query=urllib.parse.urlencode({"filter_entity_id":",".join(r[0] for r in rows),
                                  "end_time":end.isoformat()})
    url="/history/period/"+urllib.parse.quote(start.isoformat(),safe="")+"?"+query+"&minimal_response&no_attributes&skip_initial_state"
    result=api(url)
    if not isinstance(result,list):
        raise RuntimeError("Unexpected history API response")
    found={}
    specs={r[0]:r for r in rows}
    now=int(end.timestamp())
    for series in result:
        if not isinstance(series,list) or not series:
            continue
        eid=series[0].get("entity_id")
        if eid not in specs:
            continue
        for x in series:
            v=numeric(x.get("state"))
            stamp=epoch(x.get("last_updated") or x.get("last_changed"))
            if valid_sample(v,stamp,specs[eid],now) and (eid not in found or stamp>=found[eid][1]):
                found[eid]=[round(v,3),stamp]
    return found

def seed(group,states):
    rows=group["rows"]
    old=unpack_cache(states.get(cache_id(group),{}).get("state"),len(rows))
    try:
        historical=history_samples(rows)
    except Exception as exc:
        print("NOTICE: historical seed unavailable for",group["key"],type(exc).__name__,"; keeping existing snapshot, next live data will update")
        historical={}
    now=int(time.time())
    result=[]
    for i,r in enumerate(rows):
        e=r[0]
        state=states.get(e,{})
        choices=[]
        for item in (old[i],historical.get(e)):
            if isinstance(item,list) and len(item)==2 and valid_sample(numeric(item[0]),epoch(item[1]),r,now):
                choices.append([round(float(item[0]),3),epoch(item[1])])
        v=numeric(state.get("state"))
        stamp=epoch(state.get("last_reported") or state.get("last_updated"))
        if state.get("attributes",{}).get("unit_of_measurement")==r[2] and valid_sample(v,stamp,r,now):
            if now-stamp<=(900 if group["source"]=="growatt" else 180):
                choices.append([round(v,3),stamp])
        result.append(max(choices,key=lambda a:a[1]) if choices else None)
    print("SNAPSHOT",group["key"],sum(x is not None for x in result),"/",len(rows),"valid saved values")
    return pack_cache(result)

def night_config():
    actions=[]
    for group in GROUPS:
        cache=cache_id(group)
        actions.append({"variables":{"pv_snapshot":capture_template(group)}})
        actions.append({"if":[{"condition":"template","value_template":"{{ pv_snapshot != states('"+cache+"') }}"}],
                        "then":[{"action":"input_text.set_value","target":{"entity_id":cache},
                                 "data":{"value":"{{ pv_snapshot }}"}}]})
    return {"alias":"PV Ostatnie prawidłowe odczyty","description":NIGHT_DESC,
            "mode":"single","triggers":[{"trigger":"time_pattern","minutes":"/2"},
                                        {"trigger":"homeassistant","event":"start"}],
            "conditions":[],"actions":actions}

def prepare_night(dashboards):
    new=copy.deepcopy(dashboards)
    targets=[(path,v) for path,cfg in new.items() for v in cfg.get("views",[])
             if isinstance(v,dict) and v.get("title")=="Fotowoltaika i energia" and v.get("path")=="default_view"]
    if len(targets)!=1:
        raise RuntimeError("Expected one merged PV view")
    path,view=targets[0]
    for group in GROUPS:
        matches=[(parent,i,c) for parent in view_parents(view)
                 for i,c in enumerate(parent.get("cards",[]))
                 if isinstance(c,dict) and c.get("title")==group["title"]]
        if len(matches)!=1:
            raise RuntimeError("Expected exactly one technical card: "+group["title"])
        parent,i,c=matches[0]
        expected={r[0] for r in group["rows"]}
        if c.get("type")=="entities":
            es={x.get("entity") if isinstance(x,dict) else x for x in c.get("entities",[]) if isinstance(x,(str,dict))}
            if es!=expected:
                raise RuntimeError("Technical card contains modified entity set: "+group["title"])
            if set(c)-{"type","title","entities","show_header_toggle","state_color","visibility","grid_options","view_layout","theme","layout_options"}:
                raise RuntimeError("Technical card contains customized settings: "+group["title"])
        elif c.get("type")!="markdown" or not c.get("content","").startswith(NIGHT_MARK):
            raise RuntimeError("Unexpected technical card type")
        parent["cards"][i]={**{k:c[k] for k in ("visibility","grid_options","view_layout","theme","layout_options") if k in c},
                             "type":"markdown","title":group["title"],"content":display_template(group)}
    # Preserve the title and position of the audited small production card.
    matches=[(p,i,c) for p in view_parents(view) for i,c in enumerate(p.get("cards",[]))
             if isinstance(c,dict) and c.get("title")==CURRENT_CARD]
    if len(matches)==1:
        p,i,c=matches[0]
        es={x.get("entity") if isinstance(x,dict) else x for x in c.get("entities",[]) if isinstance(x,(str,dict))}
        if ((c.get("type")=="entities" and es=={"sensor.pv_audit_solis_ac_w","sensor.solis_inverter_today_production"}
             and not set(c)-{"type","title","entities","show_header_toggle","state_color","visibility","grid_options","view_layout","theme","layout_options"})
             or (c.get("type")=="markdown" and c.get("content","").startswith("<!-- pv-night-summary-v1 -->"))):
            p["cards"][i]={**{k:c[k] for k in ("visibility","grid_options","view_layout","theme","layout_options") if k in c},
                           "type":"markdown","title":CURRENT_CARD,"content":NIGHT_SUMMARY}
        else:
            print("NOTICE: production card customized, left unchanged")
    return path,dashboards[path],new[path]

def night_run(apply):
    root=root_dir()
    ws=WS()
    try:
        states=states_map()
        for g in GROUPS:
            for r in g["rows"]:
                if r[0] not in states or states[r[0]].get("attributes",{}).get("unit_of_measurement")!=r[2]:
                    raise RuntimeError("Expected raw sensor/unit missing: "+r[0])
        dashboards=read_dashboards(ws,root)
        path,old,new=prepare_night(dashboards)
        existing=ws.call("input_text/list")
        if not isinstance(existing,list):
            raise RuntimeError("Cannot verify cache helper registry")
        existing={x.get("id"):x for x in existing}
        for g in GROUPS:
            x=existing.get(g["key"])
            if x is None and cache_id(g) in states:
                raise RuntimeError("Snapshot helper ID collision")
            if x is not None and (x.get("name")!=g["name"] or x.get("max")!=255 or x.get("mode","text")!="text"):
                raise RuntimeError("Snapshot helper configuration collision")
        ap="/config/automation/config/"+NIGHT_ID
        prev=api(ap,missing_ok=True)
        if prev is not None and (not isinstance(prev,dict) or prev.get("description")!=NIGHT_DESC):
            raise RuntimeError("Automation ID collision")
        print("PLAN: display-only snapshots; original MQTT and Solis sensors unchanged")
        if not apply:
            print("AUDIT ONLY: no night-view changes")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("pv-night-view-"+str(time.time_ns())+".json")
        fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f:
            json.dump({"old_dashboard":{"url_path":path,"config":old},"old_automation":prev,
                       "old_cache":{cache_id(g):states.get(cache_id(g),{}).get("state") for g in GROUPS}},f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        for g in GROUPS:
            if g["key"] not in existing:
                item=ws.call("input_text/create",name=g["name"],min=0,max=255,mode="text",icon="mdi:history")
                if item.get("id")!=g["key"]:
                    raise RuntimeError("Unexpected helper entity ID")
            for _ in range(10):
                if cache_id(g) in states_map():
                    break
                time.sleep(1)
            else:
                raise RuntimeError("Snapshot helper not available")
            raw=seed(g,states_map())
            api("/services/input_text/set_value",{"entity_id":cache_id(g),"value":raw})
            if states_map().get(cache_id(g),{}).get("state")!=raw:
                raise RuntimeError("Snapshot seed not verified")
        conf=night_config()
        if {k:v for k,v in (prev or {}).items() if k!="id"}!=conf:
            api(ap,conf)
            saved=api(ap)
            if saved.get("description")!=NIGHT_DESC or saved.get("actions")!=conf["actions"]:
                raise RuntimeError("Snapshot automation save not verified")
        # No writes to raw sensors, MQTT discovery topics or statistics.
        kwargs={"url_path":path} if path is not None else {}
        if old!=new:
            if ws.call("lovelace/config",**kwargs)!=old:
                raise RuntimeError("PV dashboard changed concurrently")
            ws.call("lovelace/config/save",config=new,**kwargs)
            if ws.call("lovelace/config",**kwargs)!=new:
                raise RuntimeError("PV night view save not verified")
        print("PASS: PV technical cards show live or last saved values with date/time.")
        print("Snapshot automation updates every 2 minutes. No retain injection, no Recorder edits, no restart.")
    finally:
        ws.close()

def night_test():
    now=int(time.time())
    g=GROUPS[0]
    sample=[[123.456,now]]*len(g["rows"])
    assert unpack_cache(pack_cache(sample),len(sample))==sample
    assert len(pack_cache([[100000000.0,now]]*8))<255
    assert unpack_cache("unknown",2)==[None,None]
    assert len(night_config()["actions"])==2*len(GROUPS)
    fixtures={"lovelace":{"views":[{"title":"Fotowoltaika i energia","path":"default_view","cards":
             [{"type":"entities","title":g["title"],"entities":[r[0] for r in g["rows"]]} for g in GROUPS]}]}}
    path,old,new=prepare_night(fixtures)
    assert old!=new and all(c["type"]=="markdown" for c in new["views"][0]["cards"])
    assert prepare_night({path:new})[1]==prepare_night({path:new})[2]
    print("PASS: cache size, preserved raw entity sets and idempotent night cards")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    try:
        self_test()
        night_test()
        if not args.self_test:
            # First finish the existing, idempotent forecast attachment.
            run(args.apply)
            night_run(args.apply)
    except Exception as exc:
        print("ERROR:",type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

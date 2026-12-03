#!/usr/bin/env python3
"""Configure five confirmed PV planes using Home Assistant Forecast.Solar config flows."""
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

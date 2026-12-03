#!/usr/bin/env python3
"""Integrate Tauron hourly statistics and add dated grid information to existing dashboards."""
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
import re
import unicodedata
from zoneinfo import ZoneInfo

ZONE=ZoneInfo("Europe/Warsaw")
CARD="Tauron – bilans sieci"
SOLIS="sensor.solis_inverter_total_production"
GROTT="sensor.vwhhd9u00p_generated_energy_total"
ZAMEL="sensor.zamel_liw_01_electricity_meter_value"
AIR="sensor.klimatyzacja_energia_suma"
PUMP_ALIASES={ZAMEL,"sensor.dts_energy_import_kwh","sensor.dts_energy_import_kwh_f",
              "sensor.roczna_produkcja_pv","sensor.dobowe_zuzycie_pompa"}
AIR_ALIASES={AIR,"sensor.zamel_lew_01_electricity_meter_total_forward_active_energy",
             "sensor.zamel_lew_01_electricity_meter_total_forward_active_energy_phase_1",
             "sensor.klimatyzacja_energia_dzis","sensor.klimatyzacja_energia_tydzien",
             "sensor.klimatyzacja_energia_miesiac"}
BAD_GRID_POWER={"sensor.dts_total_active_power_w","sensor.dts_total_active_kw",
                "sensor.pompa_moc_chwilowa_liw_01","sensor.haier_bilans_moc_pradu"}
BAD_GRID_ENERGY=PUMP_ALIASES|AIR_ALIASES|{"sensor.dts_energy_export_kwh",
                "sensor.dts_energy_export_kwh_f"}
MARKER="PV telemetry / Grott"

def root_dir():
    for p in (pathlib.Path("/config"),pathlib.Path("/homeassistant")):
        if (p/".storage").is_dir():
            return p
    raise RuntimeError("HA configuration directory not accessible")

def get_states():
    return {s["entity_id"]:s for s in api("/states")}

def number(x):
    try:
        n=float(x)
        return n if math.isfinite(n) else None
    except (TypeError,ValueError):
        return None

def meter(states, ws):
    candidates=[]
    for e,s in states.items():
        m=re.fullmatch(r"sensor\.tauron_amiplus_(\d+)_daily_energy_consumption",e)
        if not m or number(s.get("state")) is None:
            continue
        p=e.removesuffix("daily_energy_consumption")
        g=states.get(p+"daily_energy_generation",{})
        if number(g.get("state")) is None:
            continue
        a=s.get("attributes",{})
        b=g.get("attributes",{})
        if a.get("unit_of_measurement")!="kWh" or b.get("unit_of_measurement")!="kWh":
            continue
        candidates.append((m.group(1),p))
    if len(candidates)!=1:
        raise RuntimeError("Expected exactly one active bidirectional Tauron meter")
    _, prefix=candidates[0]
    entities=[prefix+"daily_energy_consumption",prefix+"daily_energy_generation"]
    registry=ws.call("config/entity_registry/get_entries",entity_ids=entities)
    devices={registry.get(e,{}).get("device_id") for e in entities}
    if len(devices)!=1 or None in devices:
        raise RuntimeError("Tauron consumption/generation do not share one registered device")
    device_id=next(iter(devices))
    record=next((d for d in ws.call("config/device_registry/list") if d.get("id")==device_id),{})
    ids={str(i[1]).lower() for i in record.get("identifiers",[])
         if isinstance(i,(list,tuple)) and len(i)==2 and i[0]=="tauron_amiplus" and i[1]}
    if len(ids)!=1:
        raise RuntimeError("Cannot identify unique Tauron meter in device registry")
    # Entity names use a different identifier (often PPE), NOT the statistics ID.
    return next(iter(ids)),prefix

def stat_ids(ws):
    rows=ws.call("recorder/list_statistic_ids",statistic_type="sum")
    if not isinstance(rows,list):
        raise RuntimeError("Unexpected recorder metadata")
    return {r["statistic_id"]:r for r in rows if isinstance(r,dict) and r.get("statistic_id")}

def stat_ok(meta,s):
    r=meta.get(s,{})
    return bool(r.get("has_sum")) and r.get("statistics_unit_of_measurement",r.get("unit_of_measurement"))=="kWh"

def grid_ids(mid):
    return ["tauron_importer:"+mid+"_consumption","tauron_importer:"+mid+"_generation"]

def timestamp(value):
    if isinstance(value,(int,float)):
        return value/1000 if value>1e12 else float(value)
    try:
        return dt.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()
    except (AttributeError,TypeError,ValueError):
        return None

def check_hourly(ws,meta,mid,p,states):
    ids=grid_ids(mid)
    if not all(stat_ok(meta,s) for s in ids):
        print("GRID NOT CHANGED: hourly tauron_importer statistics missing; enable Store statistics in integration options.")
        return False
    a=states[p+"daily_energy_consumption"]
    b=states[p+"daily_energy_generation"]
    try:
        day=dt.datetime.strptime(a["attributes"]["date"],"%d.%m.%Y").date()
        if b["attributes"]["date"]!=a["attributes"]["date"]:
            raise ValueError("different daily dates")
        if day>=dt.datetime.now(ZONE).date():
            raise ValueError("not a closed day")
    except (KeyError,ValueError,TypeError):
        print("GRID NOT CHANGED: cannot validate closed-day date")
        return False
    start=dt.datetime.combine(day,dt.time(),tzinfo=ZONE)
    end=dt.datetime.combine(day+dt.timedelta(days=1),dt.time(),tzinfo=ZONE)
    expected=round((end.timestamp()-start.timestamp())/3600)
    data=ws.call("recorder/statistics_during_period",start_time=start.isoformat(),
                 end_time=end.isoformat(),statistic_ids=ids,period="hour",types=["state","sum"])
    for sid,entity in zip(ids,(a,b)):
        rows=[r for r in data.get(sid,[]) if timestamp(r.get("start")) is not None
              and start.timestamp()<=timestamp(r["start"])<end.timestamp()]
        values=[number(r.get("state")) for r in rows]
        expected_times={round(start.timestamp()+3600*i) for i in range(expected)}
        times={round(timestamp(r["start"])) for r in rows}
        if len(rows)!=expected or times!=expected_times or any(v is None or v<0 for v in values):
            print("GRID NOT CHANGED: incomplete hourly data on",day,"(expected",expected,"hours, found",len(rows),")")
            return False
        total=sum(values)
        target=number(entity["state"])
        if target is None or abs(total-target)>max(.1,.003*target):
            print("GRID NOT CHANGED: daily sensor and hourly statistics differ on",day)
            return False
        print("Verified hourly",sid.rsplit("_",1)[-1],day,"hours",expected,"kWh",round(total,3))
    return True

def same_meter_stat(s,mid,p):
    wrong_id=p.removeprefix("sensor.tauron_amiplus_").removesuffix("_")
    return isinstance(s,str) and (s.startswith("tauron_importer:"+mid+"_") or s.startswith("tauron_importer:"+wrong_id+"_") or s.startswith(p))

def configured_rates(g):
    r=[]
    if g.get("stat_rate"):
        r.append(g["stat_rate"])
    power=g.get("power_config")
    if isinstance(power,dict):
        r.extend(v for k,v in power.items() if k.startswith("stat_rate") and isinstance(v,str))
    return r

def plan_grid(sources,mid,p,verified):
    if not verified:
        return sources
    imp,exp=grid_ids(mid)
    grids=[g for g in sources if g.get("type")=="grid"]
    if len(grids)==1 and grids[0].get("stat_energy_from")==imp and grids[0].get("stat_energy_to")==exp:
        if any(r in BAD_GRID_POWER for r in configured_rates(grids[0])):
            new=copy.deepcopy(sources)
            target=next(g for g in new if g.get("type")=="grid")
            target.pop("stat_rate",None)
            target.pop("power_config",None)
            print("PLAN remove pump power from grid power display")
            return new
        print("Grid already uses Tauron raw hourly statistics")
        return sources
    for g in grids:
        if "flow_from" in g or "flow_to" in g:
            print("GRID NOT CHANGED: legacy or unknown grid schema")
            return sources
        for key in ("stat_energy_from","stat_energy_to"):
            stat=g.get(key)
            if stat and stat not in BAD_GRID_ENERGY and not same_meter_stat(stat,mid,p):
                print("GRID NOT CHANGED: an existing independent grid source needs review")
                return sources
        if any(g.get(k) is not None for k in ("stat_cost","stat_compensation","entity_energy_price",
                "number_energy_price","entity_energy_price_export","number_energy_price_export")):
            print("GRID NOT CHANGED: preserve existing cost/compensation settings for manual review")
            return sources
        if any(r not in BAD_GRID_POWER for r in configured_rates(g)):
            print("GRID NOT CHANGED: preserve existing independent grid power measurement")
            return sources
        if g.get("cost_adjustment_day",0)!=0:
            print("GRID NOT CHANGED: existing daily cost adjustment needs review")
            return sources
        allowed={"type","stat_energy_from","stat_energy_to","stat_cost","stat_compensation",
                 "entity_energy_price","number_energy_price","entity_energy_price_export",
                 "number_energy_price_export","stat_rate","power_config","cost_adjustment_day","name"}
        if set(g)-allowed:
            print("GRID NOT CHANGED: unfamiliar grid settings")
            return sources
    new_grid={"type":"grid","name":"Tauron – sieć (godzinowe)",
              "stat_energy_from":imp,"stat_energy_to":exp,"cost_adjustment_day":0.0}
    new=[g for g in sources if g.get("type")!="grid"]
    new.insert(0,new_grid)
    print("PLAN set a single grid connection to Tauron hourly raw import/export; no cost assumptions")
    return new

def plan_solar(sources,meta):
    solar=[g for g in sources if g.get("type")=="solar"]
    if solar:
        print("PV sources preserved for historical audit. Existing solar sources:",len(solar))
        if any(g.get("stat_energy_from") in PUMP_ALIASES for g in solar):
            print("WARNING: existing solar configuration includes a pump meter; needs review")
        return sources
    if not all(stat_ok(meta,e) for e in (SOLIS,GROTT)):
        print("PV sources not added: both inverter energy statistics must exist")
        return sources
    print("PLAN add two separate PV lifetime counters; Grott history starts on installation day")
    return sources+[{"type":"solar","name":"Solis","stat_energy_from":SOLIS,
                     "stat_rate":"sensor.pv_audit_solis_ac_w"},
                    {"type":"solar","name":"Growatt (Grott)","stat_energy_from":GROTT,
                     "stat_rate":"sensor.pv_audit_growatt_ac_w"}]

def plan_devices(devices,meta):
    new=copy.deepcopy(devices)
    for aliases,preferred,name,rate in (
            (PUMP_ALIASES,ZAMEL,"Pompa ciepła","sensor.pompa_moc_chwilowa_liw_01"),
            (AIR_ALIASES,AIR,"Klimatyzacja",None)):
        if not stat_ok(meta,preferred):
            print("Device source missing statistics:",name)
            continue
        matches=[d for d in new if d.get("stat_consumption") in aliases]
        # Never change an existing hierarchy or duplicate separately monitored devices.
        if len(matches)==1:
            print("Existing device source preserved:",name)
            continue
        if len(matches)>1:
            print("WARNING: duplicate device aliases need review:",name)
            continue
        item={"stat_consumption":preferred,"name":name}
        if rate:
            item["stat_rate"]=rate
        new.append(item)
        print("PLAN add individual consumption:",name)
    return new

def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKD",str(text).lower()) if not unicodedata.combining(c))

def cards(view):
    for parent in [view]+[s for s in view.get("sections",[]) if isinstance(s,dict)]:
        for c in parent.get("cards",[]):
            if isinstance(c,dict):
                yield c

def card_content(p,verified):
    # The meter prefix is discovered locally. Never hard-code customer identifiers in GitHub.
    text=r"""{% set i='PREFIXdaily_energy_consumption' %}
{% set e='PREFIXdaily_energy_generation' %}
{% set d=state_attr(i,'date') %}
{% set ok=is_number(states(i)) and is_number(states(e)) and d and d==state_attr(e,'date') %}

**Ostatni pełny dzień: {{ d if d else 'brak danych' }}**
{% if ok %}

| Sieć | kWh |
|---|---:|
| Pobór | {{ states(i)|float|round(3) }} |
| Oddanie | {{ states(e)|float|round(3) }} |
| Pobór netto (pobór − oddanie) | {{ (states(i)|float-states(e)|float)|round(3) }} |

{% else %}
Brak kompletu danych za ten sam dzień.
{% endif %}

**Taryfa {{ state_attr(i,'tariff') or '—' }} — pobór:**
T1: {{ state_attr(i,'Szczyt (T1)') if state_attr(i,'Szczyt (T1)') is not none else '—' }} kWh · T2: {{ state_attr(i,'Poza szczytem (T2)') if state_attr(i,'Poza szczytem (T2)') is not none else '—' }} kWh

| Okres (wg Taurona) | Pobór kWh | Oddanie kWh |
|---|---:|---:|
| Miesiąc | {{ states('PREFIXmonthly_energy_consumption') }} | {{ states('PREFIXmonthly_energy_generation') }} |
| Rok | {{ states('PREFIXyearly_energy_consumption') }} | {{ states('PREFIXyearly_energy_generation') }} |

Dane z eLicznika są opóźnione, nie są pomiarem mocy na żywo. Oddanie do sieci ≠ produkcja PV. Bilans netto nie oznacza rozliczenia opustów ani kosztów."""
    return text.replace("PREFIX",p)+("\n\nStatystyki godzinowe sprawdzone przy instalacji." if verified else "\n\nStatystyki godzinowe wymagają weryfikacji; nie używaj tych encji jako dzisiejszych przyrostów w panelu Energia.")

def targets(dashboards):
    marked=[]
    energy=[]
    for path,cfg in dashboards.items():
        for i,v in enumerate(cfg.get("views",[])):
            if not isinstance(v,dict) or v.get("strategy") or v.get("subview") or v.get("panel") or v.get("type","masonry") not in ("masonry","sections"):
                continue
            if any(c.get("title")==MARKER for c in cards(v)):
                marked.append((path,i))
            elif re.search(r"\b(energia|energy)\b",normalized(v.get("title",""))) and len(list(cards(v)))>0:
                energy.append((path,i))
    if len(marked)>1:
        print("Multiple PV markers: PV view left unchanged")
        marked=[]
    if len(energy)>1:
        print("Multiple custom energy views: left unchanged")
        energy=[]
    return marked+energy

def dashboard_plan(dashboards,p,verified):
    locations=targets(dashboards)
    new=copy.deepcopy(dashboards)
    for path,i in locations:
        v=new[path]["views"][i]
        if any(c.get("title")==CARD for c in cards(v)):
            # Do not overwrite any user-customized card on rerun.
            continue
        c={"type":"markdown","title":CARD,"content":card_content(p,verified)}
        if v.get("type")=="sections" and isinstance(v.get("sections"),list):
            v["sections"].append({"type":"grid","cards":[c]})
        elif isinstance(v.get("cards"),list) and v.get("type","masonry")=="masonry":
            v["cards"].append(c)
        else:
            continue
        print("PLAN add dated Tauron card to",path or "lovelace",v.get("title"))
    return [(path,old,new[path]) for path,old in dashboards.items() if new[path]!=old]

def graph(title,series,days,period):
    return {"type":"statistics-graph","title":title,"chart_type":"bar","period":period,
            "days_to_show":days,"stat_types":["change"],"entities":[{"entity":e,"name":n} for e,n in series]}

def rebuild_energy_view(v,mid,p,verified,states,meta):
    """Replace only the selected custom view, never the system Energy dashboard."""
    today=r"""**Produkcja i ogrzewanie – dane bieżące**

| Urządzenie | Moc | Energia dzisiaj |
|---|---:|---:|
| Solis | {{ states('sensor.pv_audit_solis_ac_w') ~ ' W' if has_value('sensor.pv_audit_solis_ac_w') else '—' }} | {{ states('sensor.solis_inverter_today_production') ~ ' kWh' if has_value('sensor.solis_inverter_today_production') and as_local(states.sensor.solis_inverter_today_production.last_reported).date()==now().date() else '—' }} |
| Growatt | {{ states('sensor.pv_audit_growatt_ac_w') ~ ' W' if has_value('sensor.pv_audit_growatt_ac_w') else '—' }} | {{ states('sensor.pv_audit_growatt_energy_today') ~ ' kWh' if has_value('sensor.pv_audit_growatt_energy_today') else '—' }} |
| Pompa ciepła | {{ ((states('sensor.pompa_moc_chwilowa_liw_01')|float)*1000)|round(0) ~ ' W' if has_value('sensor.pompa_moc_chwilowa_liw_01') else '—' }} | {{ states('sensor.dobowe_zuzycie_pompa') ~ ' kWh' if has_value('sensor.dobowe_zuzycie_pompa') else '—' }} |
| Klimatyzacja | {{ states('sensor.zamel_lew_01_electricity_meter_power_active_phase_1') ~ ' W' if has_value('sensor.zamel_lew_01_electricity_meter_power_active_phase_1') else '—' }} | {{ states('sensor.klimatyzacja_energia_dzis') ~ ' kWh' if has_value('sensor.klimatyzacja_energia_dzis') else '—' }} |

**PV razem dzisiaj:** {{ states('sensor.pv_audit_produkcja_dzienna') ~ ' kWh' if has_value('sensor.pv_audit_produkcja_dzienna') else 'brak kompletnych danych' }}

Źródło Growatt: {{ states('sensor.pv_audit_growatt_source') }}. Dane falowników mogą być niedostępne po zmroku. Pobór Taurona nie jest mierzony na żywo."""
    grid=[{"type":"markdown","title":CARD,"content":card_content(p,verified)}]
    if verified:
        imp,exp=grid_ids(mid)
        series=[(imp,"Pobór z sieci"),(exp,"Oddanie do sieci")]
        grid.extend([graph("Sieć – 3 dni, godzinowo (kWh)",series,3,"hour"),
                     graph("Sieć – ostatnie 30 dni (kWh/dobę)",series,30,"day"),
                     graph("Sieć – ostatnie 12 miesięcy",series,365,"month")])
    live=[{"type":"markdown","title":"Bieżąca energia","content":today}]
    consumers=[]
    series=[(e,n) for e,n in [(ZAMEL,"Pompa ciepła"),(AIR,"Klimatyzacja")] if stat_ok(meta,e)]
    if series:
        consumers.append(graph("Ogrzewanie – zużycie 14 dni",series,14,"day"))
    rows=[{"entity":e,"name":n} for e,n in [
        ("sensor.dobowe_zuzycie_pompa","Pompa dzisiaj"),
        ("sensor.miesieczne_zuzycie_pompa","Pompa w tym miesiącu"),
        ("sensor.klimatyzacja_energia_dzis","Klimatyzacja dzisiaj"),
        ("sensor.klimatyzacja_energia_miesiac","Klimatyzacja w tym miesiącu")
    ] if e in states]
    if rows:
        consumers.append({"type":"entities","title":"Ogrzewanie – liczniki","show_header_toggle":False,"entities":rows})
    consumers.append({"type":"markdown","title":"Jak czytać dane","content":
        "Sieć: rzeczywisty pobór i oddanie z Taurona, z opóźnieniem. "
        "Pompa i klimatyzacja: osobne liczniki odbiorników, nie sumujemy ich ponownie z poborem z sieci. "
        "Produkcja PV nie jest tym samym co eksport. Nie pokazujemy autokonsumpcji ani rocznego bilansu domu, "
        "dopóki liczniki historyczne obu falowników nie będą uzgodnione. Koszty i opusty wymagają osobnych danych rozliczeniowych."})
    out=copy.deepcopy(v)
    # User explicitly requested replacing their own energy cards.
    for key in ("cards","sections","badges","strategy","panel","type","max_columns","dense_section_placement"):
        out.pop(key,None)
    out.update({"type":"sections","max_columns":3,"sections":[
        {"type":"grid","cards":[{"type":"heading","heading":title,"heading_style":"title"}]+group}
        for title,group in [("Tauron – sieć",grid),("Fotowoltaika i pomiary na żywo",live),("Ogrzewanie",consumers)]
    ]})
    return out

def custom_energy_target(dashboards, dashboard_entries):
    exact={"energia","energy"}
    named_dash={x.get("url_path") for x in dashboard_entries
                if normalized(x.get("title","")).strip() in exact}
    found=[]
    for path,cfg in dashboards.items():
        vs=cfg.get("views",[])
        for i,v in enumerate(vs):
            if not isinstance(v,dict) or v.get("subview") or any(c.get("title")==MARKER for c in cards(v)):
                continue
            if (normalized(v.get("title","")).strip() in exact
                or normalized(v.get("path","")).strip() in exact
                or (path in named_dash and len(vs)==1)):
                found.append((path,i))
    if len(found)==1:
        return found[0]
    print("Custom Energy view not uniquely identified; no destructive rebuild. Candidates:",len(found))
    for path,i in found:
        print("  candidate:",path or "lovelace",dashboards[path]["views"][i].get("title"))
    return None

def plan_rebuild(dashboards,entries,mid,p,verified,states,meta):
    # Rebuild the custom Energy view and only append the dated summary to PV.
    location=custom_energy_target(dashboards,entries)
    new=copy.deepcopy(dashboards)
    pv=[(path,i) for path,cfg in new.items() for i,v in enumerate(cfg.get("views",[]))
        if isinstance(v,dict) and any(c.get("title")==MARKER for c in cards(v))]
    if len(pv)==1:
        path,i=pv[0]
        v=new[path]["views"][i]
        c={"type":"markdown","title":CARD,"content":card_content(p,verified)}
        existing=[x for x in cards(v) if x.get("title")==CARD]
        if len(existing)==1 and existing[0]=={"type":"markdown","title":CARD,"content":card_content(p,not verified)}:
            # Update only our exact old generated card; preserve user-edited cards.
            existing[0]["content"]=c["content"]
        elif not existing:
            if v.get("type")=="sections" and isinstance(v.get("sections"),list):
                v["sections"].append({"type":"grid","cards":[c]})
            elif isinstance(v.get("cards"),list) and v.get("type","masonry")=="masonry":
                v["cards"].append(c)
    if location:
        path,i=location
        v=new[path]["views"][i]
        new[path]["views"][i]=rebuild_energy_view(v,mid,p,verified,states,meta)
        print("PLAN rebuild custom view:",path or "lovelace",v.get("title"),"path=",v.get("path"))
    return [(path,old,new[path]) for path,old in dashboards.items() if old!=new[path]]

def self_test():
    m="1234";p="sensor.tauron_amiplus_1234_";a,b=grid_ids(m)
    wrong=[{"type":"grid","stat_energy_from":"sensor.dts_energy_import_kwh",
            "stat_energy_to":"sensor.dts_energy_export_kwh","stat_rate":"sensor.dts_total_active_power_w",
            "cost_adjustment_day":0}]
    new=plan_grid(wrong,m,p,True)
    assert len(new)==1 and new[0]["stat_energy_from"]==a and new[0]["stat_energy_to"]==b
    assert "stat_rate" not in new[0] and plan_grid(new,m,p,True)==new
    assert plan_grid(wrong,m,p,False)==wrong
    unknown=[{"type":"grid","stat_energy_from":"sensor.other_meter","cost_adjustment_day":0}]
    assert plan_grid(unknown,m,p,True)==unknown
    price=[{**wrong[0],"number_energy_price":1.0}]
    assert plan_grid(price,m,p,True)==price
    meta={e:{"has_sum":True,"statistics_unit_of_measurement":"kWh"} for e in (SOLIS,GROTT,ZAMEL,AIR)}
    assert len(plan_solar([],meta))==2
    assert len(plan_devices([],meta))==2
    assert len(plan_devices([{"stat_consumption":ZAMEL},{"stat_consumption":AIR}],meta))==2
    cfg={"lovelace":{"views":[{"title":"Solar","path":"solar","cards":[{"type":"markdown","title":MARKER}]}]}}
    planned=dashboard_plan(cfg,p,True)
    assert len(planned)==1 and len(planned[0][2]["views"][0]["cards"])==2
    assert dashboard_plan({"lovelace":planned[0][2]},p,True)==[]
    assert "PREFIX" not in card_content(p,True)
    class MockWS:
        def call(self,kind,**kwargs):
            if kind=="config/entity_registry/get_entries":
                return {e:{"device_id":"test-device"} for e in kwargs["entity_ids"]}
            if kind=="config/device_registry/list":
                return [{"id":"test-device","identifiers":[["tauron_amiplus","123_456_789"]]}]
            raise AssertionError(kind)
    st={p+suffix:{"state":"1","attributes":{"unit_of_measurement":"kWh"}}
        for suffix in ("daily_energy_consumption","daily_energy_generation")}
    assert meter(st,MockWS())==("123_456_789",p)
    assert timestamp("2026-12-01T00:00:00+01:00")==timestamp(1796079600000)
    cfg2={"lovelace":{"views":[{"title":"Energia","path":"energia","cards":[{"type":"markdown","content":"old"}]},
           {"title":"Solar","path":"solar","cards":[{"type":"markdown","title":MARKER}]}]}}
    planned=plan_rebuild(cfg2,[],"123_456_789",p,True,{},meta)
    assert len(planned)==1
    v=planned[0][2]["views"][0]
    assert v["path"]=="energia" and v["type"]=="sections" and "cards" not in v
    assert "tauron_importer:123_456_789_consumption" in json.dumps(v)
    assert cfg2["lovelace"]["views"][0]["cards"][0]["content"]=="old"
    assert plan_rebuild({"lovelace":planned[0][2]},[],"123_456_789",p,True,{},meta)==[]
    print("PASS: grid safeguards, duplicate prevention and dashboard tests")

def run(apply,rebuild_custom=False):
    root=root_dir()
    states=get_states()
    ws=WS()
    try:
        mid,p=meter(states,ws)
        meta=stat_ids(ws)
        verified=check_hourly(ws,meta,mid,p,states)
        try:
            oldprefs=ws.call("energy/get_prefs")
        except RuntimeError as exc:
            if "not_found" not in str(exc):
                raise
            oldprefs=None
        prefs=oldprefs or {"energy_sources":[],"device_consumption":[]}
        if not isinstance(prefs,dict) or not isinstance(prefs.get("energy_sources"),list) or not isinstance(prefs.get("device_consumption"),list):
            raise RuntimeError("Unrecognized Energy preferences")
        changes={}
        grid=plan_grid(prefs["energy_sources"],mid,p,verified)
        solar=plan_solar(grid,meta) if verified else grid
        if solar!=prefs["energy_sources"]:
            changes["energy_sources"]=solar
        device=plan_devices(prefs["device_consumption"],meta)
        if device!=prefs["device_consumption"]:
            changes["device_consumption"]=device
        dashboards=read_dashboards(ws,root)
        plans=(plan_rebuild(dashboards,ws.call("lovelace/dashboards/list"),mid,p,verified,states,meta)
               if rebuild_custom else dashboard_plan(dashboards,p,verified))
        print("Energy changes:",", ".join(changes) or "none","Dashboard changes:",len(plans))
        if not apply:
            print("AUDIT ONLY; no changes made")
            return
        if not changes and not plans:
            print("No changes needed or safe changes available")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("tauron-energy-"+str(time.time_ns())+".json")
        with backup.open("x") as f:
            json.dump({"energy_preferences":oldprefs,"dashboards":[{"url_path":path,"config":old} for path,old,_ in plans]},
                      f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        if changes:
            try:
                current=ws.call("energy/get_prefs")
            except RuntimeError as exc:
                if "not_found" not in str(exc):
                    raise
                current=None
            if current!=oldprefs:
                raise RuntimeError("Energy preferences changed concurrently")
            ws.call("energy/save_prefs",**changes)
            saved=ws.call("energy/get_prefs")
            # Server may insert default fields. Verify every planned value.
            for field,items in changes.items():
                actual=saved.get(field,[])
                if len(actual)!=len(items) or any(
                        not all(a.get(k)==v for k,v in wanted.items()) for a,wanted in zip(actual,items)):
                    raise RuntimeError("Energy preference save needs review; backup available")
            print("UPDATED and verified system Energy preferences")
        for path,old,new in plans:
            kwargs={"url_path":path} if path is not None else {}
            if ws.call("lovelace/config",**kwargs)!=old:
                print("SKIP concurrently edited dashboard:",path or "lovelace")
                continue
            ws.call("lovelace/config/save",config=new,**kwargs)
            if ws.call("lovelace/config",**kwargs)!=new:
                raise RuntimeError("Dashboard save not confirmed; backup available")
            print("UPDATED dashboard:",path or "lovelace")
        print("PASS: configuration complete. No recorder edits, no meter refresh, no restart.")
        print("Review Energy date coverage; historical PV totals and tariffs still require audit.")
    finally:
        ws.close()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--rebuild-custom-energy",action="store_true",help="Replace only the unambiguously identified custom Energy view, preserving other views")
    args=p.parse_args()
    try:
        self_test()
        if not args.self_test:
            run(args.apply,args.rebuild_custom_energy)
    except Exception as exc:
        # Never print source data, authentication information or full server payloads.
        print("ERROR:",type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

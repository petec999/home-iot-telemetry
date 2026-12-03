#!/usr/bin/env python3
"""Rebuild only the built-in HA /energy preferences from verified source meters."""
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
import datetime as dt
import math
import re
from zoneinfo import ZoneInfo

ZONE=ZoneInfo("Europe/Warsaw")
SOLIS="sensor.solis_energy_total"
GROTT="sensor.vwhhd9u00p_generated_energy_total"
PUMP="sensor.zamel_liw_01_electricity_meter_value"
AIR="sensor.klimatyzacja_energia_suma"
PUMP_POWER="sensor.pompa_moc_chwilowa_liw_01"
AIR_POWER="sensor.zamel_lew_01_electricity_meter_power_active_phase_1"
OLD_GRID={"sensor.shellypro3em_34987a452d60_total_active_energy",
          "sensor.dobowe_zuzycie_pompa"}
OLD_SOLAR={"sensor.solis_energy_today","sensor.garaz_total_energy_today"}
EXPECTED_DEVICES={PUMP,AIR}

def number(x):
    try:
        n=float(x)
        return n if math.isfinite(n) else None
    except (ValueError,TypeError):
        return None

def root_dir():
    for d in (pathlib.Path("/config"),pathlib.Path("/homeassistant")):
        if (d/".storage").is_dir():
            return d
    raise RuntimeError("HA configuration directory not accessible")

def get_states():
    return {s["entity_id"]:s for s in api("/states")}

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


def label(stat):
    if isinstance(stat,str) and stat.startswith("tauron_importer:"):
        return "tauron_importer:<meter>_"+stat.split("_",3)[-1]
    return stat

def get_prefs(ws):
    p=ws.call("energy/get_prefs")
    if not isinstance(p,dict) or not isinstance(p.get("energy_sources"),list) or not isinstance(p.get("device_consumption"),list):
        raise RuntimeError("Unexpected system Energy preferences")
    return p

def desired(old,mid,meta):
    imp,exp=grid_ids(mid)
    # This migration is deliberately restricted to the audited installation:
    # an unexpected independent grid or solar source requires manual review.
    old_grid=[g for g in old["energy_sources"] if g.get("type")=="grid"]
    old_solar=[g for g in old["energy_sources"] if g.get("type")=="solar"]
    permitted_grid=OLD_GRID|{imp,exp}
    for g in old_grid:
        for key in ("stat_energy_from","stat_energy_to"):
            if g.get(key) is not None and g[key] not in permitted_grid:
                raise RuntimeError("Unexpected grid source: "+str(label(g[key])))
        if g.get("stat_rate") or g.get("power_config") or "flow_from" in g or "flow_to" in g:
            raise RuntimeError("Grid power or legacy grid configuration changed since audit")
        if any(g.get(k) is not None for k in ("stat_cost","stat_compensation","entity_energy_price",
                "number_energy_price","entity_energy_price_export","number_energy_price_export")) or g.get("cost_adjustment_day",0)!=0:
            raise RuntimeError("New cost settings detected; review before replacing grid sources")
    for g in old_solar:
        if g.get("stat_energy_from") not in OLD_SOLAR|{SOLIS,GROTT}:
            raise RuntimeError("Unexpected solar source: "+str(g.get("stat_energy_from")))
        if g.get("config_entry_solar_forecast"):
            raise RuntimeError("Existing forecast link detected; review before replacing solar sources")
    if {d.get("stat_consumption") for d in old["device_consumption"]} != EXPECTED_DEVICES or len(old["device_consumption"])!=2:
        raise RuntimeError("Device list differs from audited two-device configuration")
    if any(d.get("included_in_stat") for d in old["device_consumption"]):
        raise RuntimeError("Device hierarchy changed since audit")
    for eid in (imp,exp,SOLIS,GROTT,PUMP,AIR):
        if not stat_ok(meta,eid):
            raise RuntimeError("Missing or incompatible energy statistic: "+str(label(eid)))
    # Never use daily-reset energy counters, dubious old cloud Growatt history,
    # or the pump meter as a grid import. Keep unrelated source types unchanged.
    sources=[
        {"type":"grid","name":"Tauron – sieć","cost_adjustment_day":0.0,
         "stat_energy_from":imp,"stat_energy_to":exp},
        {"type":"solar","name":"Solis","stat_energy_from":SOLIS,
         "config_entry_solar_forecast":None},
        {"type":"solar","name":"Growatt – Grott","stat_energy_from":GROTT,
         "config_entry_solar_forecast":None},
    ]
    sources.extend(copy.deepcopy(g) for g in old["energy_sources"] if g.get("type") not in ("grid","solar"))
    # Preserve the already-correct consumers and their existing settings.
    devices=copy.deepcopy(old["device_consumption"])
    for d in devices:
        if d["stat_consumption"]==PUMP:
            d["name"]="Pompa ciepła"
            d["stat_rate"]=PUMP_POWER
        elif d["stat_consumption"]==AIR:
            d["name"]="Klimatyzacja"
            # Its independently metered instantaneous power is optional.
            if AIR_POWER in meta:
                d["stat_rate"]=AIR_POWER
    return {"energy_sources":sources,"device_consumption":devices}

def report(prefs):
    for g in prefs["energy_sources"]:
        print("SOURCE",g.get("type"),g.get("name",""),"import/production",label(g.get("stat_energy_from")),
              "export/consumption",label(g.get("stat_energy_to")))
    for d in prefs["device_consumption"]:
        print("DEVICE",d.get("name",""),d.get("stat_consumption"))

def same_configuration(saved,plan):
    for field,items in plan.items():
        actual=saved.get(field,[])
        if len(actual)!=len(items):
            return False
        for a,w in zip(actual,items):
            if not all(a.get(k)==v for k,v in w.items()):
                return False
    return True

def verify_grott_history(ws):
    now=dt.datetime.now(ZONE)
    start=now-dt.timedelta(days=2)
    result=ws.call("recorder/statistics_during_period",
                   start_time=start.isoformat(),end_time=now.isoformat(),
                   statistic_ids=[GROTT],period="hour",types=["state","sum","change"])
    rows=result.get(GROTT,[])
    if not rows:
        raise RuntimeError("Grott has no recorded lifetime counter history yet")
    print("GROTT: confirmed lifetime-counter statistics; recent hourly rows:",len(rows))
    print("NOTICE: Grott history starts at commissioning, 2026-12-03. Older PV/house balances are incomplete.")

def self_test():
    mid="test_123_456"
    imp,exp=grid_ids(mid)
    meta={e:{"has_sum":True,"statistics_unit_of_measurement":"kWh"} for e in
          (imp,exp,SOLIS,GROTT,PUMP,AIR)}
    old={"energy_sources":[
        {"type":"solar","stat_energy_from":"sensor.solis_energy_today","config_entry_solar_forecast":None},
        {"type":"grid","stat_energy_from":"sensor.shellypro3em_34987a452d60_total_active_energy","stat_energy_to":None,"cost_adjustment_day":0.0},
        {"type":"grid","stat_energy_from":"sensor.dobowe_zuzycie_pompa","stat_energy_to":None,"cost_adjustment_day":0.0},
        {"type":"solar","stat_energy_from":"sensor.garaz_total_energy_today","config_entry_solar_forecast":None}],
        "device_consumption":[{"stat_consumption":PUMP,"name":"Pompa ciepła","stat_rate":PUMP_POWER},
                              {"stat_consumption":AIR,"name":"Klimatyzacja"}],
        "device_consumption_water":[]}
    plan=desired(old,mid,meta)
    assert len(plan["energy_sources"])==3
    assert plan["energy_sources"][0]["stat_energy_from"]==imp
    assert plan["energy_sources"][0]["stat_energy_to"]==exp
    assert [g["stat_energy_from"] for g in plan["energy_sources"][1:]]==[SOLIS,GROTT]
    assert len(plan["device_consumption"])==2 and len(old["energy_sources"])==4
    assert desired(plan,mid,meta)==plan
    assert same_configuration(plan,plan)
    unknown=copy.deepcopy(old)
    unknown["energy_sources"][1]["stat_energy_from"]="sensor.other_meter"
    try:
        desired(unknown,mid,meta)
    except RuntimeError:
        pass
    else:
        raise AssertionError("Unexpected grid source was not rejected")
    print("PASS: offline preference replacement and safety tests")

def run(apply):
    root=root_dir()
    states=get_states()
    ws=WS()
    try:
        mid,p=meter(states,ws)
        meta=stat_ids(ws)
        if not check_hourly(ws,meta,mid,p,states):
            raise RuntimeError("Tauron hourly validation failed; Energy preferences unchanged")
        verify_grott_history(ws)
        old=get_prefs(ws)
        plan=desired(old,mid,meta)
        print("CURRENT system /energy:")
        report(old)
        print("PROPOSED system /energy:")
        report(plan)
        if same_configuration(old,plan):
            print("PASS: system Energy is already configured correctly")
            return
        if not apply:
            print("AUDIT ONLY; no changes made")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("system-energy-before-rebuild-"+str(time.time_ns())+".json")
        fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f:
            json.dump(old,f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        if get_prefs(ws)!=old:
            raise RuntimeError("Energy preferences changed concurrently")
        # Save only the two fields we intend to modify; preserve water preferences.
        ws.call("energy/save_prefs",**plan)
        saved=get_prefs(ws)
        if not same_configuration(saved,plan):
            raise RuntimeError("Saved configuration differs from planned sources; backup available")
        if saved.get("device_consumption_water",[])!=old.get("device_consumption_water",[]):
            raise RuntimeError("Water preferences unexpectedly changed; backup available")
        print("VERIFIED system /energy:")
        report(saved)
        print("PASS: system Energy preferences rebuilt and verified. Other dashboards unchanged.")
        print("No restart; refresh the browser and select /energy. Historical PV before Grott installation remains incomplete.")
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

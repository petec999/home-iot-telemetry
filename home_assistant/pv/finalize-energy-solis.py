#!/usr/bin/env python3
"""Verify the reconstructed PV history and select the consistent Solis daily statistic in system Energy."""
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
from zoneinfo import ZoneInfo

ZONE=ZoneInfo("Europe/Warsaw")
START=dt.date(2026,1,1)
END=dt.date(2026,12,3)  # Exclusive end of audited, closed days.
SOLIS_OLD="sensor.solis_energy_total"
SOLIS_NEW="sensor.solis_energy_today"
ARCHIVE="pv_history:growatt_archive_2026"
GROTT="sensor.vwhhd9u00p_generated_energy_total"

def root_dir():
    for d in (pathlib.Path("/config"),pathlib.Path("/homeassistant")):
        if (d/".storage").is_dir():
            return d
    raise RuntimeError("HA configuration directory not accessible")

def num(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def timestamp(value):
    if isinstance(value,(int,float)):
        return value/1000 if value>1e12 else value
    return dt.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()

def date(value):
    return dt.datetime.fromtimestamp(timestamp(value),ZONE).date()

def midnight(d):
    return dt.datetime.combine(d,dt.time(),tzinfo=ZONE).isoformat()

def mapping(rows,entity):
    out={}
    for row in rows:
        day=date(row["start"])
        if not START<=day<END:
            continue
        if day in out or not num(row.get("change")):
            raise RuntimeError("Invalid daily statistics: "+entity+" "+str(day))
        out[day]=row["change"]
    expected={START+dt.timedelta(days=i) for i in range((END-START).days)}
    if set(out)!=expected:
        raise RuntimeError("Incomplete audited dates for "+entity)
    return out

def energy_ok(meta,e):
    r=meta.get(e,{})
    return r.get("has_sum") and r.get("statistics_unit_of_measurement",r.get("unit_of_measurement"))=="kWh"

def get_prefs(ws):
    p=ws.call("energy/get_prefs")
    if not isinstance(p,dict) or not isinstance(p.get("energy_sources"),list):
        raise RuntimeError("Unexpected system Energy preferences")
    return p

def select(prefs):
    sources=copy.deepcopy(prefs["energy_sources"])
    grid=[g for g in sources if g.get("type")=="grid"]
    if len(grid)!=1:
        raise RuntimeError("Expected one Tauron grid connection")
    imp=grid[0].get("stat_energy_from") or ""
    exp=grid[0].get("stat_energy_to") or ""
    if not (imp.startswith("tauron_importer:") and imp.endswith("_consumption") and "_balanced_" not in imp and exp==imp.removesuffix("_consumption")+"_generation"):
        raise RuntimeError("Expected audited Tauron import/export")
    solar=[g for g in sources if g.get("type")=="solar"]
    ids=[g.get("stat_energy_from") for g in solar]
    if len(ids)!=3 or ids.count(ARCHIVE)!=1 or ids.count(GROTT)!=1 or ids.count(SOLIS_OLD)+ids.count(SOLIS_NEW)!=1:
        raise RuntimeError("Expected Solis, archive and native Grott exactly once; no changes made")
    for g in solar:
        if g.get("stat_energy_from")==SOLIS_OLD:
            g["stat_energy_from"]=SOLIS_NEW
    return sources,imp,exp

def equivalent(a,b):
    return len(a)==len(b) and all(all(x.get(k)==v for k,v in y.items()) for x,y in zip(a,b))

def run(apply):
    root=root_dir()
    ws=WS()
    try:
        prefs=get_prefs(ws)
        plan,imp,exp=select(prefs)
        meta={r["statistic_id"]:r for r in ws.call("recorder/list_statistic_ids",statistic_type="sum")}
        ids=[SOLIS_NEW,SOLIS_OLD,ARCHIVE,imp,exp]
        if not all(energy_ok(meta,e) for e in ids):
            raise RuntimeError("Required kWh statistic metadata missing")
        data=ws.call("recorder/statistics_during_period",start_time=midnight(START),end_time=midnight(END),
                     statistic_ids=ids,period="day",types=["change","state"])
        maps={e:mapping(data.get(e,[]),e) for e in ids}
        d=maps[SOLIS_NEW]
        l=maps[SOLIS_OLD]
        g=maps[ARCHIVE]
        imported=maps[imp]
        exported=maps[exp]
        if any(not -.001<=x<=60 for x in d.values()):
            raise RuntimeError("Solis daily source contains implausible values")
        if any(g[x]+d[x]<exported[x]-.3 for x in d):
            raise RuntimeError("Solis daily and Growatt archive fail the physical export bound")
        if any(x<-.001 for x in g.values()):
            raise RuntimeError("Growatt archive contains negative production")
        if abs(sum(d.values())-sum(l.values()))>max(50,.02*sum(d.values())):
            raise RuntimeError("Solis daily and lifetime annual totals differ substantially")
        # Show unresolved discrepancies transparently; do not overwrite source data.
        bad=[(str(x),round(v,3)) for x,v in l.items() if v<0 or v>60]
        print("Closed days audited:",len(d))
        print("Solis lifetime invalid daily changes:",bad)
        print("Solis daily: no negative days; total",round(sum(d.values()),3),"kWh")
        pv=sum(d.values())+sum(g.values())
        used=pv-sum(exported.values())
        home=sum(imported.values())+used
        print("Estimated closed-period PV:",round(pv,3),"kWh")
        print("Estimated home use:",round(home,3),"kWh")
        print("Estimated self-consumption:",round(100*used/pv,2),"%")
        print("Estimated self-sufficiency:",round(100*used/home,2),"%")
        print("Note: Growatt archive includes documented estimates.")
        if prefs["energy_sources"]==plan:
            print("PASS: system Energy already uses the Solis daily statistic and both Growatt sources.")
            return
        if not apply:
            print("AUDIT ONLY; no changes made")
            return
        folder=root/"lovelace-backups"
        folder.mkdir(exist_ok=True)
        backup=folder/("energy-solis-before-"+str(time.time_ns())+".json")
        fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f:
            json.dump(prefs,f,ensure_ascii=False,indent=2)
        print("Backup:",backup)
        if get_prefs(ws)!=prefs:
            raise RuntimeError("Energy preferences changed concurrently")
        ws.call("energy/save_prefs",energy_sources=plan)
        actual=get_prefs(ws)
        if not equivalent(actual["energy_sources"],plan):
            raise RuntimeError("Saved source verification failed; backup available")
        if any(actual.get(k)!=prefs.get(k) for k in ("device_consumption","device_consumption_water")):
            raise RuntimeError("Device preferences changed unexpectedly; backup available")
        print("PASS: Solis source replaced and system Energy verified. Tauron, Growatt, device meters and history unchanged.")
        print("Refresh /energy; no restart.")
    finally:
        ws.close()

def self_test():
    p={"energy_sources":[
        {"type":"grid","stat_energy_from":"tauron_importer:test_consumption","stat_energy_to":"tauron_importer:test_generation"},
        {"type":"solar","stat_energy_from":SOLIS_OLD},
        {"type":"solar","stat_energy_from":GROTT},
        {"type":"solar","stat_energy_from":ARCHIVE}]}
    plan,_,_=select(p)
    assert plan[1]["stat_energy_from"]==SOLIS_NEW
    assert p["energy_sources"][1]["stat_energy_from"]==SOLIS_OLD
    assert select({"energy_sources":plan})[0]==plan
    assert equivalent(plan,plan)
    try:
        select({"energy_sources":p["energy_sources"][:-1]})
    except RuntimeError:
        pass
    else:
        raise AssertionError("Missing archive was not rejected")
    print("PASS: offline configuration safeguards")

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

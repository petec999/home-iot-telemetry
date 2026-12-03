#!/usr/bin/env python3
"""Preserve dated daily PV display after sunset; verify built-in Energy sources."""
import argparse
import copy
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

BASE = "http://supervisor/core/api"
OPTIONS = "/config/config_entries/options/flow"
FLOW = "/config/config_entries/flow"
POWER = "sensor.pv_audit_growatt_ac_w"
DAY = "sensor.pv_audit_produkcja_dzienna"
SOURCE = "sensor.pv_audit_growatt_source"

FORM_KEYS = {"state", "device_class", "state_class", "unit_of_measurement",
             "device_id", "additional_options"}

def request(path, data=None, raw=False):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RuntimeError("Run inside HA Terminal & SSH.")
    req = urllib.request.Request(
        BASE + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            body = resp.read().decode()
            return body if raw else json.loads(body or "{}")
    except urllib.error.HTTPError as exc:
        raise RuntimeError("HA API " + path + " HTTP " + str(exc.code)) from None

def render(template):
    return request("/template", {"template": template}, raw=True).strip()

def storage():
    for root in (pathlib.Path("/config"), pathlib.Path("/homeassistant")):
        d = root / ".storage"
        if (d / "core.config_entries").is_file() and (d / "core.entity_registry").is_file():
            return d
    raise RuntimeError("Cannot locate HA registry; no changes made.")

def registries(d):
    entries = json.loads((d / "core.config_entries").read_text())["data"]["entries"]
    entities = json.loads((d / "core.entity_registry").read_text())["data"]["entities"]
    return {e["entry_id"]: e for e in entries}, {e["entity_id"]: e for e in entities}

def options_for(entries, entities, entity):
    reg = entities.get(entity, {})
    entry = entries.get(reg.get("config_entry_id"), {})
    options = entry.get("options", {})
    if entry.get("domain") != "template" or options.get("template_type") != "sensor":
        raise RuntimeError("Unexpected configuration for " + entity)
    extra = set(options) - FORM_KEYS - {"name", "template_type"}
    if extra:
        raise RuntimeError("Unknown template options: " + ", ".join(sorted(extra)))
    return entry["entry_id"], {k: copy.deepcopy(v) for k, v in options.items() if k in FORM_KEYS}

def check_flow(r, kind, label):
    if r.get("type") != kind:
        raise RuntimeError(label + ": " + str(r.get("type")) +
                           " errors=" + str(r.get("errors", {})))

def update_template(entry_id, data):
    r = request(OPTIONS, {"handler": entry_id})
    check_flow(r, "form", "template options")
    if r.get("step_id") != "sensor":
        raise RuntimeError("Unexpected template options step: " + str(r.get("step_id")))
    r = request(OPTIONS + "/" + r["flow_id"], data)
    check_flow(r, "create_entry", "update template")


import base64
import hashlib
import socket
import struct
import math

HOST="supervisor"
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

DAILY_PREFIX = "{% set d=now().date() %}\n{% set n=as_timestamp(now()) %}\n{% set rise=as_datetime(state_attr('sun.sun','next_rising'),none) %}\n{% set evening=is_state('sun.sun','below_horizon') and rise is not none and as_local(rise).date()>d %}\n{% set after_rise=is_state('sun.sun','above_horizon') or evening %}\n{% set local='sensor.solis_inverter_today_production' %}\n{% set cloud='sensor.solis_energy_today' %}\n{% set grow='sensor.pv_audit_growatt_energy_today' %}\n{% set gc='sensor.garaz_total_energy_today' %}\n{% set l=states(local) %}{% set c=states(cloud) %}{% set g=states(grow) %}{% set k=states(gc) %}\n{% set lok=is_number(l) and 0<=l|float(0)<=150 and state_attr(local,'unit_of_measurement')=='kWh' and as_local(states[local].last_reported).date()==d and 0<=n-as_timestamp(states[local].last_reported,0)<=180 and (l|float(0)==0 or (after_rise and as_local(states[local].last_changed).date()==d)) %}\n{% set cok=is_number(c) and 0<=c|float(0)<=150 and state_attr(cloud,'unit_of_measurement')=='kWh' and as_local(states[cloud].last_reported).date()==d and (evening or 0<=n-as_timestamp(states[cloud].last_reported,0)<=1800) and (c|float(0)==0 or (after_rise and as_local(states[cloud].last_changed).date()==d)) %}\n{% set gok=is_number(g) and 0<=g|float(0)<=150 and state_attr(grow,'unit_of_measurement')=='kWh' and as_local(states[grow].last_reported).date()==d and (g|float(0)==0 or (after_rise and as_local(states[grow].last_changed).date()==d)) %}\n{% set kok=evening and is_number(k) and 0<=k|float(0)<=150 and state_attr(gc,'unit_of_measurement')=='kWh' and as_local(states[gc].last_reported).date()==d and (k|float(0)==0 or as_local(states[gc].last_changed).date()==d) %}\n"
DAILY_STATE = DAILY_PREFIX + "{{ ((l|float(0) if lok else c|float(0))+(g|float(0) if gok else k|float(0)))|round(2) if (lok or cok) and (gok or kok) else none }}"
DAILY_AVAIL = DAILY_PREFIX + "{{ (lok or cok) and (gok or kok) }}"


def preview():
    avail=render(DAILY_AVAIL).lower()
    raw=render(DAILY_STATE)
    print("LIVE PREVIEW:",raw,"available:",avail)
    if avail not in ("true","false"):
        raise RuntimeError("Invalid availability template result")
    if avail=="true":
        val=float(raw)
        if not math.isfinite(val) or not 0<=val<=300:
            raise RuntimeError("Invalid preview value")
        return val
    return None

def audit_energy():
    ws=WS()
    try:
        p=ws.call("energy/get_prefs")
        gs=[g for g in p.get("energy_sources",[]) if g.get("type")=="grid"]
        ss={g.get("stat_energy_from") for g in p.get("energy_sources",[]) if g.get("type")=="solar"}
        ds={d.get("stat_consumption") for d in p.get("device_consumption",[])}
        im=gs[0].get("stat_energy_from") or "" if len(gs)==1 else ""
        ex=gs[0].get("stat_energy_to") or "" if len(gs)==1 else ""
        grid=(len(gs)==1 and im.startswith("tauron_importer:") and im.endswith("_consumption") and
              ex==im.removesuffix("_consumption")+"_generation" and "_balanced_" not in im)
        solar=ss=={"sensor.solis_energy_total","sensor.vwhhd9u00p_generated_energy_total"}
        consumers={"sensor.zamel_liw_01_electricity_meter_value","sensor.klimatyzacja_energia_suma"}<=ds
        print("SYSTEM ENERGY: grid=Tauron:",grid,"solar=Solis+Grott:",solar,"two monitored consumers:",consumers)
        if not (grid and solar and consumers):
            print("NOTICE: Energy configuration differs from the intended sources. Not changed.")
    finally:
        ws.close()

def main(apply):
    d=storage()
    entries,entities=registries(d)
    eid,old=options_for(entries,entities,DAY)
    if old.get("device_class")!="energy" or old.get("unit_of_measurement")!="kWh" or old.get("state_class") not in (None,""):
        raise RuntimeError("Expected display-only daily energy helper")
    if "sensor.solis_inverter_today_production" not in old.get("state",""):
        raise RuntimeError("Unexpected original daily helper")
    value=preview()
    new=copy.deepcopy(old)
    new["state"]=DAILY_STATE
    new.setdefault("additional_options",{})["availability"]=DAILY_AVAIL
    if not apply:
        print("AUDIT ONLY; no changes made")
    elif new==old:
        print("Daily display already updated")
    else:
        backup=d.parent/("pv-daily-display-backup-"+str(time.time_ns())+".json")
        fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f:
            json.dump({"entity_id":DAY,"entry_id":eid,"options":old},f,indent=2)
        print("Backup:",backup)
        try:
            update_template(eid,new)
            for _ in range(10):
                avail=render(DAILY_AVAIL).lower()
                observed=render("{{ states('"+DAY+"') }}")
                if avail=="false" and observed in ("unknown","unavailable"):
                    break
                if avail=="true":
                    expected=render(DAILY_STATE)
                    try:
                        if abs(float(observed)-float(expected))<.011:
                            break
                    except ValueError:
                        pass
                time.sleep(1)
            else:
                raise RuntimeError("Daily helper state not verified after update")
            print("VERIFIED daily display:",observed)
        except Exception:
            try:
                update_template(eid,old)
                print("Restored previous template")
            except Exception:
                print("Rollback not confirmed; backup:",backup,file=sys.stderr)
            raise
    try:
        audit_energy()
    except Exception as exc:
        print("NOTICE: could not read Energy preferences:",type(exc).__name__)
    print("No changes to Energy configuration, history, cloud polling or HA Core.")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true")
    args=p.parse_args()
    try:
        main(args.apply)
    except Exception as exc:
        print("ERROR:",type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

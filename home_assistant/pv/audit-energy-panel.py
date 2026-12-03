#!/usr/bin/env python3
"""Read-only inventory of HA sidebar Energy panel and energy preferences."""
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



import datetime as dt
from zoneinfo import ZoneInfo
import re

def display_source(value,states):
    if not isinstance(value,str):
        return value
    if value.startswith("tauron_importer:"):
        return "tauron_importer:<meter>_"+value.split("_",3)[-1]
    if value.startswith("sensor.tauron_amiplus_"):
        return re.sub(r"(?<=tauron_amiplus_)\d+","<meter>",value)
    return value

def clean(obj,states):
    if isinstance(obj,dict):
        return {k:clean(v,states) for k,v in obj.items()}
    if isinstance(obj,list):
        return [clean(x,states) for x in obj]
    return display_source(obj,states)

def cards(v):
    for p in [v]+[s for s in v.get("sections",[]) if isinstance(s,dict)]:
        for c in p.get("cards",[]):
            if isinstance(c,dict):
                yield c

def refs(value):
    return sorted(set(re.findall(r"(?:sensor\.[a-z0-9_]+|tauron_importer:[a-z0-9_]+)",json.dumps(value))))

def run():
    ws=WS()
    try:
        states={s["entity_id"]:s for s in api("/states")}
        panels=ws.call("get_panels")
        print("SIDEBAR:")
        for path,p in panels.items():
            if isinstance(p,dict) and p.get("title"):
                print(json.dumps({"path":path,"title":p.get("title"),"component":p.get("component_name")},ensure_ascii=False))
        try:
            prefs=ws.call("energy/get_prefs")
        except RuntimeError as exc:
            if "not_found" not in str(exc):
                raise
            prefs={}
        print("SYSTEM ENERGY /energy – current configured sources:")
        print(json.dumps(clean(prefs,states),indent=2,ensure_ascii=False))
        ids=set()
        for source in prefs.get("energy_sources",[]):
            ids.update(v for k,v in source.items() if k.startswith("stat_energy_") and isinstance(v,str))
        for source in prefs.get("device_consumption",[]):
            if isinstance(source.get("stat_consumption"),str):
                ids.add(source["stat_consumption"])
        if ids:
            zone=ZoneInfo("Europe/Warsaw")
            today=dt.datetime.now(zone).date()
            start=dt.datetime.combine(today-dt.timedelta(days=1),dt.time(),tzinfo=zone)
            end=dt.datetime.combine(today,dt.time(),tzinfo=zone)
            data=ws.call("recorder/statistics_during_period",start_time=start.isoformat(),end_time=end.isoformat(),
                         statistic_ids=sorted(ids),period="hour",types=["change","state"])
            print("CONFIGURED SOURCES – LAST CLOSED DAY",start.date())
            for sid in sorted(ids):
                rows=data.get(sid,[])
                vals=[r.get("change") for r in rows if isinstance(r.get("change"),(int,float))]
                print(display_source(sid,states),"rows",len(rows),"kWh",round(sum(vals),3) if vals else "no data")
        entries=ws.call("lovelace/dashboards/list")
        print("CUSTOM DASHBOARDS AND VIEWS:")
        for d in entries:
            path=d.get("url_path")
            if not isinstance(path,str):
                continue
            print("DASHBOARD",path,d.get("title"),"mode",d.get("mode"))
            try:
                cfg=ws.call("lovelace/config",url_path=path)
            except RuntimeError:
                print("  no readable configuration")
                continue
            if not isinstance(cfg,dict):
                continue
            for v in cfg.get("views",[]):
                if not isinstance(v,dict):
                    continue
                print("  VIEW",v.get("title"),"path",v.get("path"),"cards",len(list(cards(v))))
                is_energy=any(x in (str(v.get("title",""))+" "+str(v.get("path",""))+" "+str(d.get("title",""))).lower()
                    for x in ("energia","energy"))
                if is_energy:
                    for c in cards(v):
                        print("    CARD",c.get("type"),c.get("title",c.get("name","")),clean(refs(c),states))
        print("READ ONLY – no changes")
    finally:
        ws.close()

if __name__=="__main__":
    try:
        run()
    except Exception as exc:
        print("ERROR:",type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

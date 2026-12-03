#!/usr/bin/env python3
"""Limit Growatt Server API v1.0.4 polling using supported HA APIs.

Default is read-only. --apply creates one guarded automation, then switches
off native polling (which reloads only the Growatt integration).
--restore-default restores native polling, keeping the automation inert.
No cloud API calls made directly, no inverter writes, no Core restart.
"""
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
AUTO_ID = "pv_growatt_cloud_poll_guard_v1"
ALIAS = "PV - Growatt ograniczone odpytywanie"
MAIN = "sensor.garaz_total_output_power"
DETAIL = "sensor.vwhhd9u00p_output_power_2"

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

def inspect():
    state_list = api("/states")
    states = {s["entity_id"]: s for s in state_list}
    for entity in (MAIN, DETAIL):
        if entity not in states:
            raise RuntimeError("Expected Growatt sensor not found: " + entity)
    template = (
        "{% set id=config_entry_id('" + MAIN + "') %}"
        "{{ {'id': id, 'domain': config_entry_attr(id,'domain'), "
        "'state': config_entry_attr(id,'state')|string, "
        "'disabled': config_entry_attr(id,'pref_disable_polling'), "
        "'entities': integration_entities('growatt_server_api')}|to_json }}"
    )
    # HA returns template rendering as plain text, so read directly.
    req = urllib.request.Request(BASE + "/template",
        data=json.dumps({"template": template}).encode(),
        headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        info = json.loads(resp.read().decode())
    if info.get("domain") != "growatt_server_api" or not info.get("id"):
        raise RuntimeError("Unexpected Growatt configuration entry")
    if info.get("state") != "loaded":
        raise RuntimeError("Growatt integration is not loaded; no changes made")
    if not isinstance(info.get("disabled"), bool):
        raise RuntimeError("Could not verify native polling preference")
    entities = set(info["entities"]) & states.keys()
    main = sorted(e for e in entities if e.startswith("sensor.garaz_total_"))
    detail = sorted(e for e in entities if e.startswith("sensor.vwhhd9u00p_"))
    if MAIN not in main or DETAIL not in detail:
        raise RuntimeError("Unexpected Growatt entity groups")
    if len(main) < 3 or len(detail) < 2:
        raise RuntimeError("Incomplete Growatt entity groups")
    return info, states, main, detail

def update_action(entities):
    return {"action": "homeassistant.update_entity",
            "target": {"entity_id": list(entities)}}

def group_sequence(first, group):
    # Refresh the representative first. Other entities share the same probe;
    # upstream's 1-minute throttle normally serves the cached response.
    return [update_action([first]), update_action([e for e in group if e != first])]

def config(entry_id, main, detail):
    guard = ("{{ config_entry_attr('" + entry_id +
             "','pref_disable_polling') == true and "
             "config_entry_attr('" + entry_id + "','state')|string == 'loaded' }}")
    return {
        "alias": ALIAS, "description": "Managed by PV Growatt polling installer v1. "
        "No inverter writes. Native polling guard prevents parallel polling.",
        "mode": "single", "max_exceeded": "silent", "initial_state": True,
        "triggers": [{"trigger": "time_pattern", "minutes": "/5", "seconds": "30"}],
        "conditions": [],
        "actions": [
            {"condition": "template", "value_template": guard},
            {"choose": [
                {"conditions": [{"condition": "template",
                                 "value_template": "{{ now().minute % 10 == 0 }}"}],
                 "sequence": group_sequence(MAIN, main)},
                {"conditions": [{"condition": "template",
                                 "value_template": "{{ now().minute % 30 == 5 }}"}],
                 "sequence": group_sequence(DETAIL, detail)}
            ]}
        ]
    }

def automation_entity(states):
    matches = [s for s in states.values() if s["entity_id"].startswith("automation.")
               and str(s.get("attributes", {}).get("id")) == AUTO_ID]
    if len(matches) > 1:
        raise RuntimeError("Multiple matching automation entities")
    return matches[0] if matches else None

def backup(info, previous):
    root = pathlib.Path("/config")
    if not root.is_dir():
        root = pathlib.Path("/homeassistant")
    if not root.is_dir():
        raise RuntimeError("No accessible config directory for backup")
    path = root / ("pv-growatt-poll-backup-" + str(time.time_ns()) + ".json")
    with path.open("x") as f:
        json.dump({"entry_id": info["id"], "pref_disable_polling": info["disabled"],
                   "automation": previous}, f, indent=2)
    print("Backup:", path)

def verify_automation():
    for _ in range(10):
        states = {s["entity_id"]: s for s in api("/states")}
        s = automation_entity(states)
        if s and s["state"] == "on":
            return s["entity_id"]
        time.sleep(1)
    raise RuntimeError("New automation not confirmed active; native polling untouched")

def set_polling(ws, entry_id, disabled):
    result = ws.call("config_entries/update", entry_id=entry_id,
                     pref_disable_polling=disabled)
    if not isinstance(result, dict):
        raise RuntimeError("Unexpected preference update result; inspect before retrying")
    if result.get("require_restart"):
        raise RuntimeError("HA reports a restart requirement. Do NOT restart automatically. "
                           "Inspect integration state before any retry.")
    return result

def run(args):
    info, states, main, detail = inspect()
    current = info["disabled"]
    print("Native polling:", "disabled" if current else "enabled")
    print("Plant group:", len(main), "sensors; detail group:", len(detail), "sensors")
    print("Plan: plant every 10 min, details every 30 min, no overlap.")
    path = "/config/automation/config/" + AUTO_ID
    previous = api(path, missing_ok=True)
    desired = config(info["id"], main, detail)
    if previous is not None and previous.get("alias") != ALIAS:
        raise RuntimeError("Automation ID collision; no changes made")
    if not (args.apply or args.restore_default):
        print("AUDIT ONLY. No changes.")
        return
    # Prove WebSocket connectivity and authentication before any changes.
    ws = WS()
    try:
        backup(info, previous)
        if args.restore_default:
            if current:
                set_polling(ws, info["id"], False)
            final, _, _, _ = inspect()
            if final["disabled"]:
                raise RuntimeError("Could not confirm restoration; do not retry blindly")
            print("PASS: native polling enabled. Guarded automation is inert.")
            return
        if previous is None:
            if current:
                raise RuntimeError("Native polling already disabled without our automation. "
                                   "Inspect existing configuration manually.")
            api(path, desired)
        else:
            old = {k:v for k,v in previous.items() if k != "id"}
            if old != desired:
                raise RuntimeError("Existing managed automation differs. No overwrite; "
                                   "inspect its configuration manually.")
        name = verify_automation()
        print("Automation active:", name)
        if not current:
            print("Switching polling preference once; Growatt integration reload only.")
            set_polling(ws, info["id"], True)
        final, _, _, _ = inspect()
        if not final["disabled"]:
            raise RuntimeError("Polling preference not confirmed; guard remains inert.")
        print("PASS: custom polling enabled. No HA Core restart.")
        print("Cloud lockout is not guaranteed to disappear; verify subsequent cycles.")
    finally:
        ws.close()

def self_test():
    sample = config("entry", [MAIN, "sensor.garaz_total_energy_today"],
                    [DETAIL, "sensor.vwhhd9u00p_energy_today_2"])
    assert sample["actions"][0]["condition"] == "template"
    assert "pref_disable_polling" in sample["actions"][0]["value_template"]
    assert sample["mode"] == "single"
    assert sample["actions"][1]["choose"][0]["sequence"][0]["target"]["entity_id"] == [MAIN]
    assert sample["actions"][1]["choose"][1]["sequence"][0]["target"]["entity_id"] == [DETAIL]
    schedule = [(m, m % 10 == 0, m % 30 == 5) for m in range(0, 60, 5)]
    assert sum(a for _, a, _ in schedule) == 6
    assert sum(b for _, _, b in schedule) == 2
    assert not any(a and b for _, a, b in schedule)
    print("PASS: offline guard and schedule checks")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--restore-default", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    try:
        self_test()
        if not args.self_test:
            run(args)
    except Exception as exc:
        print("ERROR:", type(exc).__name__, str(exc), file=sys.stderr)
        sys.exit(1)

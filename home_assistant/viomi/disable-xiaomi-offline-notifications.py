#!/usr/bin/env python3
"""Disable only Xiaomi Home offline notifications using the v0.5.0 options flow."""
import json
import os
import pathlib
import time
import urllib.request
import urllib.error

KEY = "display_devices_changed_notify"
FLOW = "/config/config_entries/options/flow"
BASE = "http://supervisor/core/api"

def api(path, body):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + os.environ["SUPERVISOR_TOKEN"],
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError("HA API HTTP " + str(e.code)) from None

def main():
    root = next((p for p in (pathlib.Path("/config"), pathlib.Path("/homeassistant"))
                 if (p / ".storage/core.config_entries").is_file()), None)
    if root is None:
        raise RuntimeError("Home Assistant configuration not found")
    manifest = json.loads((root / "custom_components/xiaomi_home/manifest.json").read_text())
    if manifest.get("version", "").lstrip("v") != "0.5.0":
        raise RuntimeError("This installer is verified for Xiaomi Home v0.5.0 only")
    def entry():
        entries = json.loads((root / ".storage/core.config_entries").read_text())["data"]["entries"]
        matches = [e for e in entries if e.get("domain") == "xiaomi_home" and not e.get("disabled_by")]
        if len(matches) != 1:
            raise RuntimeError("Expected exactly one enabled Xiaomi Home entry")
        return matches[0]
    before = entry()
    previous = before["data"].get(KEY, ["add", "del", "offline"])
    if not isinstance(previous, list) or not set(previous) <= {"add", "del", "offline"}:
        raise RuntimeError("Unexpected notification settings")
    wanted = [v for v in previous if v != "offline"]
    print("Current:", previous, "-> requested:", wanted)
    if previous == wanted:
        print("PASS: offline notifications already disabled")
        return
    if before.get("options"):
        raise RuntimeError("Nonempty legacy options: aborting to avoid overwriting them")
    flow = api(FLOW, {"handler": before["entry_id"]})
    if flow.get("type") != "form" or flow.get("step_id") != "config_options":
        raise RuntimeError("Unexpected options flow; no settings submitted")
    url = FLOW + "/" + flow["flow_id"]
    fields = {x["name"]: x for x in flow["data_schema"]}
    expected = {"integration_language", "update_user_info", "network_detect_config",
                "update_devices", KEY, "update_lan_ctrl_config", "action_debug",
                "hide_non_standard_entities", "display_binary_mode",
                "cover_dead_zone_width", "update_trans_rules"}
    if set(fields) != expected:
        raise RuntimeError("Unexpected options schema; no settings submitted")
    switches = {"update_user_info", "network_detect_config", "update_devices",
                "update_lan_ctrl_config", "update_trans_rules"}
    payload = {}
    for name in expected:
        if name in switches:
            payload[name] = False
        elif name == KEY:
            payload[name] = wanted
        elif "default" in fields[name]:
            payload[name] = fields[name]["default"]
        else:
            raise RuntimeError("Missing current field default: " + name)
    for name in expected - switches - {KEY}:
        if name in before["data"] and payload[name] != before["data"][name]:
            raise RuntimeError("Stored and displayed options differ: " + name)
    confirm = api(url, payload)
    if confirm.get("type") != "form" or confirm.get("step_id") != "config_confirm":
        raise RuntimeError("Unexpected confirmation step; no changes confirmed")
    result = api(url, {"confirm": True})
    if result.get("type") != "create_entry":
        raise RuntimeError("Options update not confirmed by HA")
    for _ in range(25):
        after = entry()
        if after["data"].get(KEY) == wanted:
            old_other = {k:v for k,v in before["data"].items() if k != KEY}
            new_other = {k:v for k,v in after["data"].items() if k != KEY}
            if old_other != new_other or after.get("options") != before.get("options"):
                raise RuntimeError("Notification updated, but other options differ; review HA settings")
            print("PASS: offline notifications disabled; remaining notification types:", wanted)
            print("Verified saved configuration. No HA restart or device list refresh requested.")
            return
        time.sleep(1)
    raise RuntimeError("Saved configuration not yet verified; inspect Xiaomi Home options")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        raise SystemExit("ERROR: " + str(e))

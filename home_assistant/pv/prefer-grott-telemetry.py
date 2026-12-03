#!/usr/bin/env python3
"""Prefer fresh Grott data, fall back to existing Growatt cloud readings.

Update only the two existing PV Audit template helpers and add a source
indicator. Preserve entity IDs, the legacy accounting sum, and cloud polling.
No inverter commands, MQTT injections, .storage writes or HA Core restart.
"""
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

POWER_PREFIX = """{% set l=states('sensor.vwhhd9u00p_pv_output_actual') %}
{% set c=states('sensor.garaz_total_output_power') %}
{% set t=as_timestamp(now()) %}
{% set la=t-as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}
{% set ca=t-as_timestamp(states.sensor.garaz_total_output_power.last_reported,0) %}
{% set lok=is_number(l) and 0 <= l|float(0) <= 12000 and 0 <= la <= 720 %}
{% set cok=is_number(c) and 0 <= c|float(0) <= 12000 and 0 <= ca <= 900 %}
"""
DAY_PREFIX = """{% set l=states('sensor.vwhhd9u00p_generated_energy_today') %}
{% set c=states('sensor.garaz_total_energy_today') %}
{% set s=states('sensor.solis_inverter_today_production') %}
{% set t=as_timestamp(now()) %}
{% set push=as_timestamp(states('sensor.vwhhd9u00p_grott_last_data_push'),0) %}
{% set cr=as_timestamp(states.sensor.garaz_total_energy_today.last_reported,0) %}
{% set sr=as_timestamp(states.sensor.solis_inverter_today_production.last_reported,0) %}
{% set day=now().date() %}
{% set lok=is_number(l) and 0 <= l|float(0) <= 150 and 0 <= t-push <= 720 and as_local(as_datetime(push)).date()==day %}
{% set cok=is_number(c) and 0 <= c|float(0) <= 150 and 0 <= t-cr <= 900 and as_local(as_datetime(cr)).date()==day %}
{% set sok=is_number(s) and 0 <= s|float(0) <= 150 and as_local(as_datetime(sr)).date()==day %}
"""
POWER_STATE = POWER_PREFIX + "{{ (l|float(0) if lok else c|float(0) if cok else none) }}"
POWER_AVAIL = POWER_PREFIX + "{{ lok or cok }}"
DAY_STATE = DAY_PREFIX + "{{ (s|float(0)+(l|float(0) if lok else c|float(0)))|round(2) if sok and (lok or cok) else none }}"
DAY_AVAIL = DAY_PREFIX + "{{ sok and (lok or cok) }}"
SOURCE_STATE = POWER_PREFIX + "{{ 'grott' if lok else 'cloud' if cok else 'none' }}"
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

def create_source():
    r = request(FLOW, {"handler": "template", "show_advanced_options": True})
    check_flow(r, "menu", "new template")
    if "sensor" not in r.get("menu_options", []):
        raise RuntimeError("Sensor menu not offered")
    path = FLOW + "/" + r["flow_id"]
    r = request(path, {"next_step_id": "sensor"})
    check_flow(r, "form", "new sensor")
    r = request(path, {"name": "PV Audit Growatt Source", "state": SOURCE_STATE})
    check_flow(r, "create_entry", "create source indicator")

def validate():
    result = {}
    for name, template in (("source", SOURCE_STATE), ("power_available", POWER_AVAIL),
                           ("power", POWER_STATE), ("day_available", DAY_AVAIL),
                           ("day", DAY_STATE)):
        result[name] = render(template)
    print("LIVE PREVIEW:", json.dumps(result, ensure_ascii=False))
    if result["source"] != "grott":
        raise RuntimeError("Grott not currently fresh; apply only when local telemetry is verified.")
    if result["power_available"].lower() != "true" or result["day_available"].lower() != "true":
        raise RuntimeError("One of the live templates is unavailable; no changes made.")
    float(result["power"])
    float(result["day"])

def main(apply):
    d = storage()
    entries, entities = registries(d)
    plans = []
    for entity, state, avail, original in (
        (POWER, POWER_STATE, POWER_AVAIL, "sensor.garaz_total_output_power"),
        (DAY, DAY_STATE, DAY_AVAIL, "sensor.garaz_total_energy_today"),
    ):
        eid, old = options_for(entries, entities, entity)
        if original not in old.get("state", ""):
            raise RuntimeError("Refusing to overwrite an unrelated template: " + entity)
        new = copy.deepcopy(old)
        new["state"] = state
        new.setdefault("additional_options", {})["availability"] = avail
        if new != old:
            plans.append((entity, eid, old, new))
        print("Plan:", entity, "update" if new != old else "already current")
    if SOURCE in entities:
        _, source_options = options_for(entries, entities, SOURCE)
        if source_options.get("state") != SOURCE_STATE:
            raise RuntimeError("Source indicator entity ID already used by another template.")
    validate()
    print("Legacy daily sum and utility meters: untouched.")
    if not apply:
        print("AUDIT ONLY. Re-run with --apply.")
        return

    backup = d.parent / ("pv-local-first-backup-" + time.strftime("%Y%m%d-%H%M%S") + ".json")
    with backup.open("x") as f:
        json.dump({"templates": [{"entity_id": e, "entry_id": i, "options": old}
                                 for e, i, old, _ in plans]}, f, indent=2)
    print("Backup:", backup)
    applied = []
    try:
        for entity, eid, old, new in plans:
            applied.append((entity, eid, old))
            update_template(eid, new)
            print("UPDATED:", entity)
    except Exception:
        for entity, eid, old in reversed(applied):
            try:
                update_template(eid, old)
                print("ROLLED BACK:", entity)
            except Exception:
                print("ROLLBACK NOT CONFIRMED:", entity, file=sys.stderr)
        raise
    if SOURCE not in entities:
        try:
            create_source()
            print("CREATED:", SOURCE)
        except Exception as exc:
            print("WARNING: source indicator not created:", exc, file=sys.stderr)
    time.sleep(2)
    print(render("{% for e in ['" + POWER + "','" + DAY + "','" + SOURCE +
                 "','sensor.pv_produkcja_moc_chwilowa','sensor.sum_produkcja_chwilowa'] %}"
                 "{{ e }} = {{ states(e) }}\n{% endfor %}"))
    print("PASS: PV templates updated. Cloud polling and legacy accounting unchanged.")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    try:
        main(args.apply)
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)

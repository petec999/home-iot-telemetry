#!/usr/bin/env python3
"""Repair HA PV display helpers using cached states and config-entry flows.
No inverter commands, cloud refreshes, restarts or .storage writes.
Default: audit only. --apply: create/update display helpers.
"""
import argparse
import json
import math
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

BASE = "http://supervisor/core/api"
SOLIS_AC = "sensor.solis_inverter_load_power"
SOLIS_DAY = "sensor.solis_inverter_today_production"
GROWATT_AC = "sensor.garaz_total_output_power"
GROWATT_DAY = "sensor.garaz_total_energy_today"
OLD_POWER = ("sensor.pv_produkcja_moc_chwilowa", "sensor.sum_produkcja_chwilowa")
OLD_DAY = "sensor.produkcja_pv_suma_dzienna"
NEW_SOLIS = "sensor.pv_audit_solis_ac_w"
NEW_GROWATT = "sensor.pv_audit_growatt_ac_w"
NEW_DAY = "sensor.pv_audit_produkcja_dzienna"
FLOW = "/config/config_entries/flow"
OPTIONS = "/config/config_entries/options/flow"

def request(path, data=None, method=None):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RuntimeError("Run in the HA Terminal & SSH add-on with SUPERVISOR_TOKEN.")
    req = urllib.request.Request(
        BASE + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method=method or ("GET" if data is None else "POST"),
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        # Never print credentials or full API responses.
        raise RuntimeError("HA API " + path + " returned HTTP " + str(exc.code)) from None

def storage():
    for root in (pathlib.Path("/config"), pathlib.Path("/homeassistant")):
        d = root / ".storage"
        if (d / "core.config_entries").is_file() and (d / "core.entity_registry").is_file():
            return d
    raise RuntimeError("HA configuration registry not accessible. No changes made.")

def registries(d):
    entries = json.loads((d / "core.config_entries").read_text())["data"]["entries"]
    entities = json.loads((d / "core.entity_registry").read_text())["data"]["entities"]
    return ({e["entry_id"]: e for e in entries},
            {e["entity_id"]: e for e in entities})

def numeric(states, entity, unit):
    s = states.get(entity, {})
    if s.get("attributes", {}).get("unit_of_measurement") != unit:
        raise RuntimeError("Missing or unexpected unit: " + entity)
    try:
        value = float(s["state"])
        if not math.isfinite(value) or value < 0:
            raise ValueError
        return value
    except (ValueError, KeyError, TypeError):
        return None

def snapshot():
    return {s["entity_id"]: s for s in request("/states")}

def fresh(entity, seconds):
    return (
        "is_number(states('" + entity + "')) and "
        "as_timestamp(now()) - as_timestamp(states." + entity + ".last_reported, 0) < "
        + str(seconds)
    )

def day_valid(entity):
    return (
        "is_number(states('" + entity + "')) and "
        "as_local(states." + entity + ".last_reported).date() == now().date()"
    )

def make_specs():
    return {
        NEW_SOLIS: {
            "name": "PV Audit Solis AC W", "unit_of_measurement": "W",
            "device_class": "power", "state_class": "measurement",
            "state": "{{ (states('" + SOLIS_AC + "') | float(0) * 1000) | round(1) }}",
            "additional_options": {"availability": "{{ " + fresh(SOLIS_AC, 90) + " }}"},
        },
        NEW_GROWATT: {
            "name": "PV Audit Growatt AC W", "unit_of_measurement": "W",
            "device_class": "power", "state_class": "measurement",
            "state": "{{ states('" + GROWATT_AC + "') | float(0) | round(1) }}",
            "additional_options": {"availability": "{{ " + fresh(GROWATT_AC, 900) + " }}"},
        },
        NEW_DAY: {
            "name": "PV Audit Produkcja dzienna", "unit_of_measurement": "kWh",
            "device_class": "energy",
            # Display only: not a long-term total due to asynchronous midnight resets.
            "state": "{{ (states('" + SOLIS_DAY + "') | float(0) + states('" +
                     GROWATT_DAY + "') | float(0)) | round(2) }}",
            "additional_options": {"availability": "{{ " + day_valid(SOLIS_DAY) +
                                   " and " + day_valid(GROWATT_DAY) + " }}"},
        },
    }

def check_flow(result, expected, label):
    if result.get("type") != expected:
        raise RuntimeError(label + ": unexpected flow type " + str(result.get("type")) +
                           " errors=" + str(result.get("errors", {})))

def create_template(spec):
    result = request(FLOW, {"handler": "template", "show_advanced_options": True})
    check_flow(result, "menu", "template")
    if "sensor" not in result.get("menu_options", []):
        raise RuntimeError("Template sensor menu not offered")
    path = FLOW + "/" + result["flow_id"]
    result = request(path, {"next_step_id": "sensor"})
    check_flow(result, "form", "template sensor")
    result = request(path, spec)
    check_flow(result, "create_entry", "create " + spec["name"])
    return result.get("result", {}).get("entry_id")

def update_minmax(entry_id, options):
    r = request(OPTIONS, {"handler": entry_id})
    check_flow(r, "form", "min_max")
    r = request(OPTIONS + "/" + r["flow_id"], options)
    check_flow(r, "create_entry", "min_max options")

def old_options(entry):
    opt = entry.get("options", {})
    data = entry.get("data", {})
    opt = {**data, **opt}
    if not all(k in opt for k in ("entity_ids", "type")):
        raise RuntimeError("Unexpected Min/Max configuration")
    return {"entity_ids": opt["entity_ids"], "type": opt["type"],
            "round_digits": opt.get("round_digits", 2)}

def depends_on(entries, entity):
    result = []
    for e in entries.values():
        if e.get("domain") != "utility_meter":
            continue
        opt = {**e.get("data", {}), **e.get("options", {})}
        if opt.get("source") == entity:
            result.append(e.get("title") or e.get("entry_id") or "unnamed utility meter")
    return result

def wait_entity(entity, title):
    for _ in range(20):
        s = snapshot().get(entity)
        if s and s.get("attributes", {}).get("friendly_name") == title:
            return
        time.sleep(1)
    raise RuntimeError("Expected helper did not appear: " + entity)

def main(apply):
    d = storage()
    entries, registry = registries(d)
    states = snapshot()
    values = {e: numeric(states, e, u) for e, u in (
        (SOLIS_AC, "kW"), (GROWATT_AC, "W"),
        (SOLIS_DAY, "kWh"), (GROWATT_DAY, "kWh"))}
    print(json.dumps(values, indent=2))
    if values[SOLIS_AC] is not None and values[GROWATT_AC] is not None:
        print("Cached AC estimate W:", round(values[SOLIS_AC]*1000+values[GROWATT_AC], 1))
    specs = make_specs()
    plans = []
    daily_deps = depends_on(entries, OLD_DAY)
    for entity in OLD_POWER + (OLD_DAY,):
        reg = registry.get(entity)
        entry = entries.get((reg or {}).get("config_entry_id"))
        if not entry or entry.get("domain") != "min_max":
            print("SKIP non-UI or missing helper:", entity)
            continue
        old = old_options(entry)
        if old["type"] != "sum":
            raise RuntimeError("Refusing to alter non-sum helper: " + entity)
        if entity == OLD_DAY and daily_deps:
            print("SKIP old daily helper: feeds utility meters:", ", ".join(daily_deps))
            print("Use new daily display helper instead; historical counters preserved.")
            continue
        sources = [SOLIS_DAY, GROWATT_DAY] if entity == OLD_DAY else [NEW_SOLIS, NEW_GROWATT]
        new = {**old, "entity_ids": sources}
        print(entity, ":", old["entity_ids"], "->", sources)
        if old != new:
            plans.append((entry["entry_id"], old, new))
    for entity, spec in specs.items():
        if entity in registry or entity in states:
            reg = registry.get(entity)
            entry = entries.get((reg or {}).get("config_entry_id"))
            opt = (entry or {}).get("options", {})
            if not entry or entry.get("domain") != "template" or any(
                opt.get(k) != v for k, v in spec.items() if k != "additional_options"
            ) or opt.get("additional_options", {}).get("availability") != spec["additional_options"]["availability"]:
                raise RuntimeError("Existing helper differs from expected: " + entity)
            print("EXISTS", entity)
        else:
            print("CREATE", entity)
    if not apply:
        print("AUDIT ONLY. Re-run with --apply to modify helpers.")
        return
    if any(v is None for v in values.values()):
        print("NOTE: source currently unavailable. Availability guards prevent false zero.")
    # Backup only Min/Max options, not credentials or full registries.
    backup = d.parent / ("pv-helper-backup-" + time.strftime("%Y%m%d-%H%M%S") + ".json")
    with backup.open("x") as f:
        json.dump({"min_max": [{"entry_id": eid, "options": old} for eid, old, _ in plans]}, f, indent=2)
    print("Local backup:", backup.name)
    applied = []
    try:
        for entity, spec in specs.items():
            if entity not in registry and entity not in states:
                create_template(spec)
                wait_entity(entity, spec["name"])
                print("CREATED", entity)
        for eid, old, new in plans:
            update_minmax(eid, new)
            applied.append((eid, old))
        print("UPDATED", len(applied), "existing helpers")
    except Exception:
        for eid, old in reversed(applied):
            try:
                update_minmax(eid, old)
                print("ROLLED BACK", eid)
            except Exception:
                print("ROLLBACK FAILED for one helper; see local backup", file=sys.stderr)
        print("New display helpers may remain, but no inverter configuration was changed.", file=sys.stderr)
        raise
    current = snapshot()
    for e in (NEW_SOLIS, NEW_GROWATT, NEW_DAY) + OLD_POWER + (OLD_DAY,):
        print(e, "=", current.get(e, {}).get("state", "missing"))
    print("PASS: helper configuration applied. No cloud requests or HA restart.")

def self_test():
    assert set(make_specs()) == {NEW_SOLIS, NEW_GROWATT, NEW_DAY}
    assert "900" in make_specs()[NEW_GROWATT]["additional_options"]["availability"]
    assert "1000" in make_specs()[NEW_SOLIS]["state"]
    assert "state_class" not in make_specs()[NEW_DAY]
    assert numeric({"x": {"state": "1.25", "attributes": {"unit_of_measurement": "kW"}}}, "x", "kW") == 1.25
    assert numeric({"x": {"state": "unavailable", "attributes": {"unit_of_measurement": "kW"}}}, "x", "kW") is None
    assert depends_on({"1": {"domain": "utility_meter", "data": {"source": OLD_DAY}, "title": "test"}}, OLD_DAY) == ["test"]
    assert depends_on({"1": {"domain": "utility_meter", "data": {"source": OLD_DAY}, "entry_id": "fallback"}}, OLD_DAY) == ["fallback"]
    assert depends_on({"1": {"domain": "utility_meter", "data": {"source": OLD_DAY}}}, OLD_DAY) == ["unnamed utility meter"]
    print("PASS: offline configuration and numeric checks")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    try:
        self_test()
        if not args.self_test:
            main(args.apply)
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)

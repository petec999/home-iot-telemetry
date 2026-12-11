#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only qualification after a completed native floor transfer.

This diagnostic is NOT a start operation, proof of physical placement, or
permission to ignore Floor Control review. It checks the completed journal
and live native bytes without depending on the cloud raster. A later,
separately reviewed full-floor start must independently requalify evidence,
obtain fresh physical-floor consent, and preserve room/zone guards.
"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import time

import run_upper_floor_transfer_release as release

FORMAT = "viomi-full-clean-native-preflight-v1"
MIN_BATTERY = 50
BRIDGE_MAX_AGE = 20

TEMPLATE = """{% set v=states.vacuum.viomi_v8_local %}
{{dict(bridge=states('input_text.viomi_floor_status'),
now=as_timestamp(now()), reported=as_timestamp(v.last_reported,0),
state=v.state, firmware=v.attributes.get('firmware'),
charging=v.attributes.get('charging'), has_map=v.attributes.get('has_map'),
battery=v.attributes.get('battery_level'), error=v.attributes.get('error_code'))|to_json}}"""


def need(ok):
    if not ok:
        raise ValueError("Unqualified full-clean diagnostic")


def pending_absent(j):
    j._check()
    path = j.root / "pending.json"
    need(not path.exists() and not path.is_symlink())


def bridge_marker(device, floor):
    d = device.ha("/template", {"template": TEMPLATE})
    now = d["now"]
    reported = d["reported"]
    need(type(now) in (float, int) and type(reported) in (float, int)
         and abs(now - time.time()) < 10 and -2 <= now-reported <= 150)
    need(d["firmware"] == "3.5.3_0017"
         and d["has_map"] in ("on", True, 1)
         and type(d["battery"]) in (int, float)
         and MIN_BATTERY <= d["battery"] <= 100
         and type(d["error"]) is int and d["error"] == 0)
    need((d["state"], d["charging"]) ==
         (("idle", "off") if floor == "pietro" else ("docked", "on")))
    raw = d["bridge"]
    need(type(raw) is str and len(raw) <= 255)
    s = json.loads(raw)
    need(type(s) is dict and type(s.get("v")) is int and s["v"] == 2
         and s.get("a") == floor and type(s.get("t")) is int
         and -2 <= now-s["t"] <= BRIDGE_MAX_AGE)
    need(all(type(s.get(k)) is int for k in ("b", "p", "r"))
         and s["b"] == s["p"] == 0 and s["r"] in (0, 1))
    # No interpretation of the V2 private identity hash is required.
    # It is only an additional unchanged-marker check, not a map proof.
    need(type(s.get("h")) is str and len(s["h"]) == 64
         and all(c in "0123456789abcdef" for c in s["h"])
         and type(s.get("k")) is str and 0 < len(s["k"]) <= 40)
    return (s["a"], s["r"], s["h"], s["k"])


def check(life, j, device, kw, *, txid, digest, floor, report):
    need(floor in life.journal.LABELS and kw["target_label"] == floor)
    life.journal.valid_id(txid)
    life.journal.valid_sha(digest)
    report["stage"] = "completed_journal"
    pending_absent(j)
    checked = j.verify(txid, references_raw=kw["references_raw"],
                       source_label=kw["source_label"], target_label=floor,
                       target_sha=kw["pins"][floor], mrpt=kw["mrpt"])
    need(checked["plan_sha256"] == digest
         and checked["plan"]["id"] == txid
         and checked["plan"]["target_label"] == floor)
    origin = life.receipt(j, checked, "origin")
    isolated = life.receipt(j, checked, "isolated")
    intent = life.receipt(j, checked, "boot-intent")
    done = life.receipt(j, checked, "completed")
    need(origin and isolated and intent and done
         and origin["boot"] != isolated["boot"]
         and intent["boot"] == isolated["boot"]
         and done["boot"] not in (origin["boot"], isolated["boot"])
         and done["target_verified"] is True)
    report["completed_receipt_verified"] = True
    report["stage"] = "stationary_and_service"
    device.fresh_stationary(floor, min_battery=MIN_BATTERY)
    before = bridge_marker(device, floor)
    observed = device.probe()
    need(observed["enabled"] is True and observed["normal"] is True
         and observed["quiet"] is False and observed["boot"] == done["boot"])
    device.wall_guard()
    report["stage"] = "strict_native_capture"
    _, _, current = device.capture(floor, strict=True)
    need(current == checked["target"])
    device.fresh_stationary(floor, min_battery=MIN_BATTERY)
    need(bridge_marker(device, floor) == before)
    need(device.probe() == observed)
    device.wall_guard()
    device.references_unchanged()
    pending_absent(j)
    need(j.verify(txid, references_raw=kw["references_raw"],
                  source_label=kw["source_label"], target_label=floor,
                  target_sha=kw["pins"][floor], mrpt=kw["mrpt"]) == checked)
    need(life.receipt(j, checked, "completed") == done)
    report.update(stage="complete", outcome="qualified_native_evidence",
                  completed_receipt_verified=True, target_byte_exact=True,
                  target_member_count=len(current),
                  normal_boot_verified=True, pending_absent=True,
                  review_unchanged=True, fresh_stationary_guards_passed=2)
    return report


def run(*, txid, digest, floor):
    """Fixed, individually reviewed caller supplies exact transaction inputs."""
    report = {"format": FORMAT, "stage": "release"}
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with release.packaged() as life:
                need(floor in life.journal.LABELS)
                life.journal.valid_id(txid)
                life.journal.valid_sha(digest)
                deadline = time.monotonic() + 145
                import native_mrpt
                wrapper = life.preflight.load_reviewed(
                    life.preflight.WRAPPER, life.preflight.WRAPPER_SHA, 250000)
                control = life.preflight.load_reviewed(
                    life.preflight.CONTROL, life.preflight.CONTROL_SHA, 60000)
                with tempfile.TemporaryDirectory(prefix="viomi-full-clean-check-") as work:
                    reader = wrapper.load_modules(Path(work))
                    with life.journal.locked(life.shadow.FLOORS) as j:
                        pin_read = life.shadow.fixed_file(life.shadow.PINS, 4096, private=True)
                        pins_doc = life.shadow.source_pins(pin_read[0])
                        pins = {k: pins_doc[k]["archive_sha256"] for k in life.journal.LABELS}
                        refs = {k: life.shadow.fixed_file(life.shadow.FLOORS/(k+".zip"), life.LIMIT)
                                for k in life.journal.LABELS}
                        for k, v in refs.items():
                            need(life.shadow.sha(v[0]) == pins[k])
                            a, b = control.read_saved(reader, life.shadow.FLOORS, k)
                            need(life.preflight.verified_capture(a, b) == life.codec.archive_files(v[0]))
                        kw = {"references_raw": {k: v[0] for k, v in refs.items()},
                              "pins": pins, "source_label": next(k for k in life.journal.LABELS if k != floor),
                              "target_label": floor, "mrpt": native_mrpt}
                        device = life.Device(wrapper, control, reader, work, deadline, pin_read, refs)
                        check(life, j, device, kw, txid=txid, digest=digest, floor=floor, report=report)
        code = 0
    except Exception as error:
        report.update(outcome="refused_or_interrupted", error_type=type(error).__name__)
        code = 2
    print(json.dumps({**report, "physical_floor_confirmed": False,
                      "navigation_authorized": False, "full_clean_authorized": False,
                      "room_cleaning_authorized": False, "cleaning_started": False,
                      "robot_file_writes": 0, "private_map_bytes_exported": False},
                     allow_nan=False), flush=True)
    return code


# No CLI, no dispatch, no HA status writes, no map writes, no service changes.

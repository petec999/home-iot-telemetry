#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Finalize an already completed native transfer, never execute a transfer.

This distinct operation only verifies an exact pending transaction whose
boot-intent already exists and whose target is running normally. No
service changes, restart, map writes, stage creation, movement, or
recovery from an isolated boot. The only durable change is the original
completion receipt and clearance of that exact pending pointer in HA,
after all existing qualification checks pass. Preserve review and backups.
"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import time

import run_upper_floor_transfer_release as release


def finalize(life,j,device,kw,*,txid,digest,physical_floor,report):
    report["stage"]="verify_existing_journal"
    checked=life.pending_checked(j,kw,digest)
    plan=checked["plan"]
    life.need(plan["id"]==txid and plan["target_label"]==physical_floor)
    origin=life.receipt(j,checked,"origin")
    iso=life.receipt(j,checked,"isolated")
    intent=life.receipt(j,checked,"boot-intent")
    done=life.receipt(j,checked,"completed")
    life.need(origin and iso and intent and origin["boot"]!=iso["boot"] and
              intent["boot"]==iso["boot"])
    report.update(journal_verified=True,source_backup_verified=True,
                  strict_target_verified=True,boot_intent_verified=True)
    report["stage"]="verify_normal_boot"
    observed=device.probe()
    life.need(observed["enabled"] and observed["normal"] and not observed["quiet"]
              and observed["boot"] not in (origin["boot"],iso["boot"]))
    life.need(not done or done["boot"]==observed["boot"])
    report["normal_new_boot_verified"]=True
    report["stage"]="verify_live_target"
    device.fresh_stationary(physical_floor,min_battery=30,after=intent["issued_at"])
    _,_,current=device.capture(plan["target_label"],strict=True)
    life.need(current==checked["target"])
    device.fresh_stationary(physical_floor,min_battery=30,after=intent["issued_at"])
    life.need(device.probe()==observed)
    device.references_unchanged()
    life.need(life.pending_checked(j,kw,digest)==checked)
    report.update(target_byte_exact=True,target_member_count=len(current),
                  fresh_stationary_guards_passed=2)
    report["stage"]="record_verified_completion"
    # This is the existing completion primitive, not a bypass of
    # transfer checks. It reopens the exact pending journal, saves a
    # write-once completion receipt and clears only the matching pointer.
    life.clear_completed(j,checked,kw,observed["boot"])
    return {**report,"outcome":"completed","pending_retained":False,
            "source_backup_retained":True,"normal_boot_verified":True,
            "active_floor_ui_confirmation_required":True}


def run(*,txid,digest,physical_floor):
    report={"format":"viomi-verified-completion-v1","stage":"release",
            "id":txid,"plan_sha256":digest}
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            with release.packaged() as life:
                life.journal.valid_id(txid)
                life.journal.valid_sha(digest)
                life.need(physical_floor in life.journal.LABELS)
                report["stage"]="load_verified_archives"
                deadline=time.monotonic()+145
                import native_mrpt
                wrapper=life.preflight.load_reviewed(life.preflight.WRAPPER,life.preflight.WRAPPER_SHA,250000)
                control=life.preflight.load_reviewed(life.preflight.CONTROL,life.preflight.CONTROL_SHA,60000)
                with tempfile.TemporaryDirectory(prefix="viomi-completion-") as work:
                    reader=wrapper.load_modules(Path(work))
                    with life.journal.locked(life.shadow.FLOORS) as j:
                        pin_read=life.shadow.fixed_file(life.shadow.PINS,4096,private=True)
                        pins_doc=life.shadow.source_pins(pin_read[0])
                        pins={k:pins_doc[k]["archive_sha256"] for k in life.journal.LABELS}
                        raw_refs={k:life.shadow.fixed_file(life.shadow.FLOORS/(k+".zip"),life.LIMIT)
                                  for k in life.journal.LABELS}
                        for k,v in raw_refs.items():
                            life.need(life.shadow.sha(v[0])==pins[k])
                            a,b=control.read_saved(reader,life.shadow.FLOORS,k)
                            life.need(life.preflight.verified_capture(a,b)==life.codec.archive_files(v[0]))
                        kw={"references_raw":{k:v[0] for k,v in raw_refs.items()},"pins":pins,
                            "source_label":next(k for k in life.journal.LABELS if k!=physical_floor),
                            "target_label":physical_floor,"mrpt":native_mrpt}
                        device=life.Device(wrapper,control,reader,work,deadline,pin_read,raw_refs)
                        result=finalize(life,j,device,kw,txid=txid,digest=digest,
                                        physical_floor=physical_floor,report=report)
        code=0
    except Exception as error:
        result={**report,"outcome":"refused_or_interrupted",
                "error_type":type(error).__name__,"failed_function":release.failure_stage(error),
                **release.pending_status()}
        code=2
    print(json.dumps({**result,"navigation_authorized":False,"cleaning_started":False,
                      "robot_file_writes":0,"service_changes":0,"reboots":0,
                      "private_map_bytes_exported":False},allow_nan=False),flush=True)
    return code


# No CLI. A separate exact approved entry supplies transaction ID, digest and floor.

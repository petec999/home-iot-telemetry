#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline catalogue preflight for stock rename_room's fixed plan field 1.

Inspect existing plan records and construct hypothetical name-only deltas
in RAM, then verify them with the unchanged strict readback guard.
These deltas are NOT an emulation of vendor firmware, a native editor,
an RPC payload, or authority to write. No filesystem/network/device APIs.
Only aggregate evidence is returned; private identifiers and names are
never included in the report.
"""
from __future__ import annotations

from dataclasses import replace
from collections import Counter
import hashlib
import io
import json
import re
import stat
import zipfile

import customer_map_codec as customers
import native_map_catalogue as catalogue
import native_rename_guard as guard

MAX_ARCHIVE=10*1024*1024
MAX_MEMBER=4*1024*1024
MAX_TOTAL=18*1024*1024
MAX_FILES=32
MAX_ROOM_TRIALS=64
NATIVE_FILE=re.compile(
    r"mnt/UDISK/(?:log/(?:carto_slam\.data|unfinished_carto_slam\.data|"
    r"resume_data\.info|unfinished_data\.info|customer_map_list_path\.plan|"
    r"scheme_data\.info[1-9][0-9]{0,9})|config/memory_map_specail\.ini)\Z")
MANIFEST_NAME=re.compile(r"(?:[a-zA-Z0-9_.-]+/){0,6}[a-zA-Z0-9_.-]*manifest\.json\Z")


def need(ok):
    if not ok:
        raise ValueError("Unqualified offline rename preflight")


def _pairs(pairs):
    out={}
    for k,v in pairs:
        need(k not in out)
        out[k]=v
    return out


def _member(z,info):
    need(0<=info.file_size<=MAX_MEMBER and
         info.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) and
         not info.is_dir() and not info.flag_bits&1 and
         stat.S_IFMT(info.external_attr>>16) in (0,stat.S_IFREG))
    with z.open(info) as h:
        raw=h.read(MAX_MEMBER+1)
    need(len(raw)==info.file_size)
    return raw


def archive_files(raw):
    """Existing capture manifest and bytes only; never extract a ZIP."""
    need(type(raw) is bytes and 0<len(raw)<=MAX_ARCHIVE)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        names=[i.filename for i in infos]
        need(len(names)==len(set(names)) and 2<=len(names)<=MAX_FILES+1)
        manifests=[n for n in names if n.endswith("manifest.json")]
        need(len(manifests)==1 and MANIFEST_NAME.fullmatch(manifests[0]) and
             all(p not in (".","..") for p in manifests[0].split("/")))
        name=manifests[0]
        manifest=json.loads(_member(z,z.getinfo(name)),object_pairs_hook=_pairs,
                            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        need(type(manifest) is dict and
             manifest.get("format")=="viomi-native-readonly-evidence-v1" and
             type(manifest.get("matching_read_passes")) is int and
             manifest["matching_read_passes"]==2 and
             manifest.get("remote_write_requested") is False)
        files={}
        total=0
        for info in infos:
            if info.filename==name:
                continue
            need(info.filename.startswith("raw/") and NATIVE_FILE.fullmatch(info.filename[4:]))
            total+=info.file_size
            need(total<=MAX_TOTAL)
            files[info.filename[4:]]=_member(z,info)
        expected=manifest.get("files")
        need(type(expected) is dict and set(expected)==set(files))
        for key,payload in files.items():
            entry=expected[key]
            need(type(entry) is dict and type(entry.get("bytes")) is int and
                 entry["bytes"]==len(payload) and
                 entry.get("sha256")==hashlib.sha256(payload).hexdigest())
    return dict(catalogue.select({k.removeprefix("mnt/UDISK/"):v for k,v in files.items()}))


def plan_profile(plan):
    """Compare plan #1 with the native rooms without exporting any IDs."""
    by_id={r.field_4:r for r in plan.rooms}
    ids=[p.plan_id for p in plan.plans]
    found=[p for p in plan.plans if p.plan_id==1]
    result={"native_room_count":len(plan.rooms),
            "cleaning_plan_count":len(plan.plans),
            "unique_native_room_ids":len(by_id)==len(plan.rooms),
            "unique_cleaning_plan_ids":len(set(ids))==len(ids),
            "fixed_plan_1_count":len(found),
            "current_plan_is_1":plan.current_plan_id==1,
            "current_plan_is_zero":plan.current_plan_id==0,
            "current_plan_reference_exists":plan.current_plan_id in ids,
            "plan_1_details":None,
            "plan_1_branch_side_effects_verified":False}
    if len(found)==1:
        p=found[0]
        known=[r for r in p.rooms if r.field_4 in by_id]
        other=[r for r in known if r.name_bytes!=by_id[r.field_4].name_bytes]
        exact=[r for r in known if r==by_id[r.field_4]]
        result["plan_1_details"]={
            "room_reference_count":len(p.rooms),
            "unique_room_reference_count":len({r.field_4 for r in p.rooms}),
            "unknown_room_reference_count":len(p.rooms)-len(known),
            "same_name_count":len(known)-len(other),
            "different_name_count":len(other),
            "exact_native_room_record_count":len(exact),
            "all_rooms_in_catalogue_order":tuple(r.field_4 for r in p.rooms)==tuple(r.field_4 for r in plan.rooms),
            "complete_room_records_match":p.rooms==plan.rooms,
            "wall_record_count":len(p.walls)}
    return result


def _candidate(old,plan,room,name,mirror):
    # Pure hypothetical deltas, not predictions of stock firmware.
    def changed(r):
        return replace(r,name_bytes=name) if r.field_4==room.field_4 else r
    rooms=tuple(changed(r) for r in plan.rooms)
    plans=plan.plans
    if mirror:
        plans=tuple(replace(p,rooms=tuple(
            changed(r) if r.name_bytes==room.name_bytes else r for r in p.rooms))
            for p in plans)
    target=replace(plan,rooms=rooms,plans=plans)
    return replace(old,maps=tuple(target if p.map_id==plan.map_id else p for p in old.maps),
                   current=target if old.current.map_id==plan.map_id else old.current)


def analyze(files,mrpt):
    files=dict(catalogue.select(files))
    old=customers.verified_roundtrip(files[catalogue.NAME])
    before=dict(files)
    qualified=catalogue.decoded_catalogue(files,mrpt)
    all_qualified=all(x["status"]=="qualified_read_only" for x in qualified["maps"])
    identities={x["map_id"]:x["source_identity_sha256"] for x in qualified["maps"]}
    total=sum(len(p.rooms) for p in old.maps)
    need(total<=MAX_ROOM_TRIALS)
    counts=Counter()
    profiles=[]
    for p in old.maps:
        row=plan_profile(p)
        row["archive_active_map"]=p.map_id==old.current.map_id
        row["strict_name_only_trials"]=0
        row["strict_name_only_trials_passed"]=0
        row["synthetic_plan_selection_change_rejected"]=0
        row["synthetic_plan_selection_change_trials"]=0
        profiles.append(row)
        if not all_qualified or not identities.get(p.map_id):
            continue
        for r in p.rooms:
            name="Offline rename check"
            if r.name_bytes==name.encode():
                name="Offline rename check alternate"
            new_name=guard.name_bytes(name)
            for mirror in (False,True):
                row["strict_name_only_trials"]+=1
                counts["attempts"]+=1
                proposed=_candidate(old,p,r,new_name,mirror)
                candidate={**files,catalogue.NAME:customers.encode(proposed)}
                args=dict(target_map_id=p.map_id,room_id=r.field_4,
                          expected_source_identity=identities[p.map_id],requested_name=name)
                try:
                    v=guard.verify(files,candidate,mrpt,**args)
                    need(v["only_target_room_name_changed"] and
                         not v["firmware_map_write_authorized"])
                except ValueError:
                    counts["refused"]+=1
                    continue
                row["strict_name_only_trials_passed"]+=1
                counts["passed"]+=1
                # A changed plan-selection field must remain forbidden,
                # regardless of whether a real handler ever changes it.
                if mirror:
                    continue
                q=next(m for m in proposed.maps if m.map_id==p.map_id)
                wrong=replace(q,current_plan_id=0 if q.current_plan_id else 1)
                modified=replace(proposed,maps=tuple(wrong if m.map_id==p.map_id else m for m in proposed.maps),
                                 current=wrong if proposed.current.map_id==p.map_id else proposed.current)
                bad={**files,catalogue.NAME:customers.encode(modified)}
                row["synthetic_plan_selection_change_trials"]+=1
                try:
                    guard.verify(files,bad,mrpt,**args)
                except ValueError:
                    row["synthetic_plan_selection_change_rejected"]+=1
                    counts["plan_selection_rejected"]+=1
                else:
                    counts["unexpected_accepts"]+=1
    need(files==before and customers.verified_roundtrip(files[catalogue.NAME])==old)
    return {"format":"viomi-native-rename-archive-preflight-v1",
            "source_catalogue_roundtrip_exact":True,
            "all_native_maps_qualified_read_only":all_qualified,
            "archival_map_count":len(old.maps),"room_count":total,
            "map_profiles":profiles,
            "unqualified_issue_counts":dict(Counter(
                issue for m in qualified["maps"] for issue in m["issues"])),
            "hypothetical_name_only_trials":counts["attempts"],
            "hypothetical_name_only_trials_passed":counts["passed"],
            "hypothetical_name_only_trials_refused":counts["refused"],
            "synthetic_plan_selection_changes_rejected":counts["plan_selection_rejected"],
            "unexpected_plan_selection_accepts":counts["unexpected_accepts"],
            "source_files_unchanged":True,
            "vendor_behavior_emulated":False,"live_map_identity_verified":False,
            "rpc_acceptance_verified":False,"plan_side_effects_verified":False,
            "persistence_verified":False,"firmware_map_write_authorized":False,
            "navigation_authorized":False,"robot_commands":0,"filesystem_writes":0}

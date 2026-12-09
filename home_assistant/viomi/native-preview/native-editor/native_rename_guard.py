#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Strict offline readback verifier for a supplied room-name-only candidate.

This is NOT a native writer, or proof of the V8 rename_room contract.
Compare immutable before/after bytes. Permit exactly one room name field
in the selected saved map and its identical active mirror, plus optionally
exact copies of that same old name on the same ID in cleaning-plan rooms.
Other plans, coordinates, doors, restrictions, file bytes and room IDs
must remain unchanged. No I/O or device APIs.
"""
from __future__ import annotations

from dataclasses import replace
import re
import unicodedata
import customer_map_codec as customers
import native_map_catalogue as catalogue
import native_scheme_container as schemes
import native_room_binding as binding

SHA=re.compile(r"[0-9a-f]{64}\Z")


def need(ok):
    if not ok:
        raise ValueError("Unqualified native rename delta")


def name_bytes(name):
    need(type(name) is str and 0<len(name)<=60 and name==name.strip() and
         all(not unicodedata.category(c).startswith("C") and c not in "<>{}" for c in name))
    raw=name.encode("utf-8")
    need(0<len(raw)<=255)
    return raw


def verify(original,observed,mrpt,*,target_map_id,room_id,
           expected_source_identity,requested_name):
    new_name=name_bytes(requested_name)
    need(type(target_map_id) is int and 0<target_map_id<=0xffffffff and
         type(room_id) is int and 0<=room_id<=255 and
         type(expected_source_identity) is str and SHA.fullmatch(expected_source_identity))
    before=catalogue.select(original)
    after=catalogue.select(observed)
    need(set(before)==set(after) and
         {k for k in before if before[k]!=after[k]}=={catalogue.NAME})
    pre=catalogue.decoded_catalogue(before,mrpt)
    post=catalogue.decoded_catalogue(after,mrpt)
    need(all(row["status"]=="qualified_read_only" for r in (pre,post) for row in r["maps"]))
    targets=[r for r in pre["maps"] if r["map_id"]==target_map_id]
    need(len(targets)==1 and targets[0]["source_identity_sha256"]==expected_source_identity)
    old=customers.verified_roundtrip(before[catalogue.NAME])
    new=customers.verified_roundtrip(after[catalogue.NAME])
    maps=[p for p in old.maps if p.map_id==target_map_id]
    changed=[p for p in new.maps if p.map_id==target_map_id]
    need(len(maps)==len(changed)==1)
    p,q=maps[0],changed[0]
    selected=[r for r in p.rooms if r.field_4==room_id]
    need(len(selected)==1 and selected[0].name_bytes!=new_name)
    old_name=selected[0].name_bytes
    main_rooms=tuple(replace(r,name_bytes=new_name) if r.field_4==room_id else r for r in p.rooms)
    need(q.rooms==main_rooms and len(q.plans)==len(p.plans))
    references=updates=0
    for a,b in zip(p.plans,q.plans):
        need(replace(b,rooms=a.rooms)==a and len(a.rooms)==len(b.rooms))
        for old_room,new_room in zip(a.rooms,b.rooms):
            if old_room.field_4!=room_id:
                need(old_room==new_room)
                continue
            references+=1
            if new_room==old_room:
                continue
            # A different old plan-specific name must never be overwritten.
            need(old_room.name_bytes==old_name and
                 new_room==replace(old_room,name_bytes=new_name))
            updates+=1
    need(q==replace(p,rooms=main_rooms,plans=q.plans))
    expected=replace(old,maps=tuple(q if x.map_id==target_map_id else x for x in old.maps),
                     current=q if old.current.map_id==target_map_id else old.current)
    need(new==expected and customers.encode(expected)==after[catalogue.NAME])
    key="log/scheme_data.info"+str(target_map_id)
    need(key in before)
    scheme=schemes.verified_roundtrip(before[key],mrpt)
    for plan in (p,q):
        evidence=binding.match(plan,scheme,mrpt)
        need(evidence.cleaning_plan_rooms_reference_known_ids and
             any(record.room_id==room_id for record in evidence.records))
    return {"format":"viomi-native-room-rename-readback-v1",
            "only_target_room_name_changed":True,
            "native_catalogue_active_mirror_consistent":True,
            "all_non_catalogue_files_byte_identical":True,
            "all_other_rooms_and_maps_identical":True,
            "cleaning_plan_room_name_references":references,
            "exact_mirror_name_updates":updates,
            "native_room_area_binding_rechecked":True,
            "firmware_rename_semantics_verified":False,
            "cleaning_plan_name_propagation_verified":False,
            "persistence_verified":False,"firmware_map_write_authorized":False,
            "navigation_authorized":False,"robot_commands":0,"filesystem_writes":0}

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Inert native room-name preview against immutable stock V8 snapshot bytes.

NOT a firmware RPC, native-file installer or device edit. No I/O.
Never return a command, candidate archive, catalogue bytes or filesystem
path from the preview API. Only a privacy-safe aggregate report leaves
the function. The strict readback guard is used unchanged.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Mapping

import customer_map_codec as customers
import native_map_catalogue as catalogue
import native_rename_guard as guard


def need(ok):
    if not ok:
        raise ValueError("Unqualified native room-name preview")


def _evaluate(files:Mapping[str,bytes],mrpt,*,target_map_id:int,room_id:int,
              expected_source_identity:str,requested_name:str,
              update_exact_plan_name_mirrors:bool=False):
    """Build and independently verify a hypothetical name-only delta in RAM.

    The default preserves every cleaning-plan room verbatim. Explicitly
    selecting exact-name mirrors changes only those name bytes, never
    a plan-specific differing name or any other room field. No claim
    about how stock firmware propagates names or persists native files.
    """
    need(type(target_map_id) is int and 0<target_map_id<=0xffffffff and
         type(room_id) is int and 0<=room_id<=255 and
         type(expected_source_identity) is str and
         guard.SHA.fullmatch(expected_source_identity) and
         type(update_exact_plan_name_mirrors) is bool)
    new_name=guard.name_bytes(requested_name)
    original=dict(catalogue.select(files))
    qualified=catalogue.decoded_catalogue(original,mrpt)
    rows=qualified["maps"]
    need(bool(rows) and all(r["status"]=="qualified_read_only" for r in rows))
    matches=[r for r in rows if r["map_id"]==target_map_id]
    need(len(matches)==1 and matches[0]["source_identity_sha256"]==expected_source_identity)
    before=customers.verified_roundtrip(original[catalogue.NAME])
    targets=[p for p in before.maps if p.map_id==target_map_id]
    need(len(targets)==1)
    target=targets[0]
    rooms=[r for r in target.rooms if r.field_4==room_id]
    need(len(rooms)==1 and rooms[0].name_bytes!=new_name)
    old_name=rooms[0].name_bytes
    main_rooms=tuple(replace(r,name_bytes=new_name) if r.field_4==room_id
                     else r for r in target.rooms)
    exact_refs=custom_refs=0
    plans=[]
    for p in target.plans:
        plan_rooms=[]
        for r in p.rooms:
            if r.field_4==room_id:
                if r.name_bytes==old_name:
                    exact_refs+=1
                    if update_exact_plan_name_mirrors:
                        r=replace(r,name_bytes=new_name)
                else:
                    custom_refs+=1
            plan_rooms.append(r)
        plans.append(replace(p,rooms=tuple(plan_rooms)))
    modified=replace(target,rooms=main_rooms,plans=tuple(plans))
    proposal=replace(before,
        maps=tuple(modified if p.map_id==target_map_id else p for p in before.maps),
        current=modified if before.current.map_id==target_map_id else before.current)
    proposed={**original,catalogue.NAME:customers.encode(proposal)}
    verified=guard.verify(original,proposed,mrpt,target_map_id=target_map_id,
        room_id=room_id,expected_source_identity=expected_source_identity,
        requested_name=requested_name)
    need(verified["only_target_room_name_changed"] is True and
         verified["all_non_catalogue_files_byte_identical"] is True and
         verified["native_room_area_binding_rechecked"] is True and
         verified["native_catalogue_active_mirror_consistent"] is True and
         verified["firmware_map_write_authorized"] is False and
         verified["navigation_authorized"] is False and
         verified["exact_mirror_name_updates"]==
         (exact_refs if update_exact_plan_name_mirrors else 0) and
         verified["cleaning_plan_room_name_references"]==exact_refs+custom_refs and
         dict(files)==original)
    report={
        "format":"viomi-native-room-name-preview-v1",
        "preview_only":True,
        "only_target_room_name_changed":True,
        "catalogue_active_mirror_consistent":True,
        "native_room_area_binding_rechecked":True,
        "all_other_maps_and_rooms_preserved":True,
        "all_non_catalogue_files_preserved":True,
        "all_non_name_room_fields_preserved":True,
        "cleaning_plan_parameters_preserved":True,
        "cleaning_plan_room_count_and_order_preserved":True,
        "exact_plan_name_references":exact_refs,
        "exact_plan_name_mirrors_previewed":verified["exact_mirror_name_updates"],
        "different_plan_name_references_preserved":custom_refs,
        "mirror_policy":"exact_old_name_only" if update_exact_plan_name_mirrors else "preserve_all_plan_names",
        "selected_map_is_archive_active":target_map_id==before.current.map_id,
        "source_files_unchanged":True,
        "stock_rename_room_safe":False,
        "vendor_behavior_emulated":False,
        "live_map_identity_verified":False,
        "persistence_verified":False,
        "firmware_map_write_authorized":False,
        "navigation_authorized":False,
        "robot_commands":0,
        "filesystem_writes":0,
    }

    # Private offline transaction preparation only. The public preview
    # and the HA WebSocket service still return aggregate reports.
    return proposed[catalogue.NAME],report


def preview(files:Mapping[str,bytes],mrpt,*,target_map_id:int,room_id:int,
            expected_source_identity:str,requested_name:str,
            update_exact_plan_name_mirrors:bool=False):
    """Validate a hypothetical delta; expose no candidate bytes."""
    _,report=_evaluate(files,mrpt,target_map_id=target_map_id,room_id=room_id,
        expected_source_identity=expected_source_identity,requested_name=requested_name,
        update_exact_plan_name_mirrors=update_exact_plan_name_mirrors)
    return report

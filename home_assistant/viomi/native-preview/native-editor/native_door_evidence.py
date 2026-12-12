#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""READ-ONLY evidence on stock 0017 candidate doors and native room-ID fields.

The firmware's CCandidateDoor-v0 has seven booleans, five signed integers,
two raw bytes and two CRobotPose2D. We know the STRUCTURE but do not yet know
which values identify room adjacency or which commands allocate new rooms.

This module never treats a repeated door, integer equal to a room ID, or
an unoccupied room-ID byte as proof of semantics. It only returns counts,
bounded consistency flags and *hypotheses*. No real room IDs, coordinates,
door fingerprints, names, private hashes or geometry are emitted.

Only supplied already-verified snapshot bytes are accepted. NO IO.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import struct

import customer_map_codec as customers
import native_area_codec as areas
import native_room_binding as binding
import native_scheme_container as schemes

MAX_AREAS = 64
MAX_DOORS = 20000


class UnqualifiedDoorEvidence(ValueError):
    """Refuse incomplete or structurally unrecognized native doors."""


def need(ok,why):
    if not ok:
        raise UnqualifiedDoorEvidence(why)


@dataclass(frozen=True,slots=True)
class DoorObservation:
    owner_area_index:int|None
    # ALL fields below are private and may NEVER appear in reports:
    fingerprint:bytes
    endpoints:tuple[tuple[float,float],tuple[float,float]]
    flags:tuple[bool,...]
    ints:tuple[int,...]
    raw_bytes:tuple[int,int]


def _read_door(raw:bytes,mrpt,owner:int|None) -> DoorObservation:
    need(type(raw) is bytes and 32<=len(raw)<=2048,
         "Unknown bounded candidate door blob")
    r=mrpt.Reader(raw)
    parsed=mrpt.candidate_door(r)
    r.finish()
    need(type(parsed) is dict and len(parsed.get("flags",[]))==7
         and len(parsed.get("five_ints",[]))==5
         and len(parsed.get("two_bytes",[]))==2
         and len(parsed.get("poses",[]))==2,
         "Native candidate door layout mismatch")
    points=parsed["poses"]
    need(all(len(p)==3 and all(math.isfinite(x) for x in p) for p in points),
         "Door contains invalid pose")
    # Raw bytes retained to check exact repeats; no inferred link direction.
    a=tuple(float(v) for v in points[0][:2])
    b=tuple(float(v) for v in points[1][:2])
    return DoorObservation(owner,raw,(a,b),
                           tuple(parsed["flags"]),tuple(parsed["five_ints"]),
                           tuple(parsed["two_bytes"]))


def _geometry_key(item:DoorObservation,resolution:float):
    # Coarsely quantized endpoints are diagnostic, NOT exact adjacency proof.
    # Symmetric sorting tolerates reversed endpoint order.
    need(0<resolution<=100,"Invalid candidate-grid resolution")
    quantum=max(resolution/16,1e-8)
    return tuple(sorted((
        tuple(round(v/quantum) for v in point)
        for point in item.endpoints
    )))


def profile(plan:customers.MapPlan,scheme:schemes.Scheme,mrpt)->dict:
    need(type(plan) is customers.MapPlan and
         type(scheme) is schemes.Scheme and
         len(scheme.native_areas)<=MAX_AREAS,
         "Unknown native room/area schema")
    matched=binding.match(plan,scheme,mrpt)
    # Binding validates the native grid dimensions and floor-independent
    # association of each CCleanRoom with a CAreaGeneration area.
    _,_,bounds=binding._grid(scheme.grid_raw,mrpt)
    res=bounds[-1]
    observed=[]
    per_area=Counter()
    for area in scheme.native_areas:
        idx,rid=struct.unpack("<2I",area.two_fields_raw)
        for raw in area.doors:
            observed.append(_read_door(raw,mrpt,idx))
            per_area[idx]+=1
    for raw in scheme.native_doors:
        observed.append(_read_door(raw,mrpt,None))
    need(len(observed)<=MAX_DOORS,"Too many candidate doors")
    area_doors=[item for item in observed if item.owner_area_index is not None]
    global_doors=[item for item in observed if item.owner_area_index is None]

    by_bytes=defaultdict(set)
    by_geometry=defaultdict(set)
    for item in area_doors:
        by_bytes[item.fingerprint].add(item.owner_area_index)
        by_geometry[_geometry_key(item,res)].add(item.owner_area_index)
    # These are counted as repeated EXACT BYTES and geometry groups,
    # NOT "shared doors", "connections" or "adjacent rooms".
    exact_repeat_groups=sum(len(ids)>=2 for ids in by_bytes.values())
    geometry_repeat_groups=sum(len(ids)>=2 for ids in by_geometry.values())
    group_max=max((len(ids) for ids in by_geometry.values()),default=0)

    raw_candidate_values=Counter(x for item in area_doors for x in item.ints)
    byte_ids=set(r.field_4 for r in plan.rooms)
    # Correlation is NOT necessarily room-ID semantics: five signed ints may
    # contain map coordinates, flags, indices, room IDs or unrelated values.
    possible_numeric_overlap=sum(raw_candidate_values[rid] for rid in byte_ids)
    unreferenced_plan_ids=sum(
        rm.field_4 not in byte_ids for cp in plan.plans for rm in cp.rooms)
    # No room-ID is automatically free just because it is not seen here.
    sample={
        "format":"viomi-native-candidate-door-evidence-v1",
        "room_count":len(plan.rooms),
        "area_count":len(scheme.native_areas),
        "area_candidate_door_records":len(area_doors),
        "scheme_candidate_door_records":len(global_doors),
        "areas_with_candidate_doors":len(per_area),
        "areas_without_candidate_doors":len(scheme.native_areas)-len(per_area),
        "distinct_area_door_byte_patterns":len(by_bytes),
        "exact_door_pattern_repeats_between_areas":exact_repeat_groups,
        "endpoint_geometry_repeat_groups_between_areas":geometry_repeat_groups,
        "max_area_owners_per_endpoint_signature":group_max,
        "candidate_integer_fields_matching_existing_room_id_count":possible_numeric_overlap,
        "all_cleaning_plan_room_refs_known":unreferenced_plan_ids==0,
        "observed_room_ids_unique":len(byte_ids)==len(plan.rooms),
        "verified_room_area_correspondence":matched.anchor_verified_count==len(plan.rooms),
        "native_id_allocation_known":False,
        "candidate_door_adjacency_semantics_known":False,
        "native_room_creation_supported":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "filesystem_writes":0,
        "safety_note":"Door and ID statistics are correlational, not native mutating API evidence.",
    }
    need(sample["areas_without_candidate_doors"]>=0,
         "Invalid candidate door summary")
    return sample

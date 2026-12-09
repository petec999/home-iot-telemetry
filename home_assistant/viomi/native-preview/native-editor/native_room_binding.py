#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Correlate stock Viomi V8 0017 native CCleanRoom with CAreaGeneration.

This is an OFFLINE, read-only corroboration gate for arbitrary supported
native maps; never a source of firmware room-write authorization.

Known reference: native_room_overlay.analyze_areas (portable, pinned public
toolkit) observes CAreaGeneration.two_uints == (area_index, room.field_4).
It also checks CAreaGeneration.pose XY against CCleanRoom.two_floats and
corroborates CAreaGeneration.pose_lists[0] against 5-byte packed boundary
records in the scheme grid. This module reproduces those checks independently
on our new byte-exact native codecs, for ANY map/room count.

The meaning of the OTHER room fields, the remaining area collections,
door adjacency, new ID allocation and firmware save semantics are UNKNOWN.
Correlating existing rooms is NOT permission to create/merge/split them.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct

import customer_map_codec as customers
import native_area_codec as native_areas
import native_scheme_container as native_schemes

MAX_ROOMS = 64
MAX_PACKED = 200000
MAX_POINTS = 50000
MAX_GRID = 2_000_000


class UnqualifiedBinding(ValueError):
    """No authoritative native room↔area binding may be inferred."""


def need(ok,why):
    if not ok:
        raise UnqualifiedBinding(why)


@dataclass(frozen=True,slots=True)
class BoundRoom:
    room_id:int
    area_index:int
    # Native IDs and indices are private, never put them in the report.
    # This structure is INTERNAL and has NO device-write methods.


@dataclass(frozen=True,slots=True)
class Binding:
    records:tuple[BoundRoom,...]
    native_room_count:int
    native_area_count:int
    anchor_verified_count:int
    corroborated_boundary_point_count:int
    packed_boundary_record_count:int
    candidate_door_count:int
    cleaning_plan_count:int
    cleaning_plan_rooms_reference_known_ids:bool
    native_edit_supported:bool=False


def _pose(raw,mrpt):
    need(type(raw) is bytes and 0<len(raw)<=256,"Invalid native pose")
    r=mrpt.Reader(raw)
    values=mrpt.pose(r)
    r.finish()
    need(type(values) is list and len(values)==3 and
         all(type(x) in (float,int) and math.isfinite(x) for x in values),
         "Unknown native pose fields")
    return values


def _grid(blob,mrpt):
    need(type(blob) is bytes and 0<len(blob)<=native_schemes.MAX_SCHEME,
         "Unknown native grid bytes")
    r=mrpt.Reader(blob)
    item=mrpt.grid(r)
    r.finish()
    need(item.get("complete_grid_object_validated") is True,
         "Full native occupancy grid not recognized")
    width=item["width"]
    height=item["height"]
    bounds=item["bounds_and_resolution_raw"]
    need(type(width) is int and type(height) is int and
         0<width*height<=MAX_GRID and
         type(bounds) is list and len(bounds)==5 and
         all(type(v) in (int,float) and math.isfinite(v) and abs(v)<=100000
             for v in bounds),
         "Invalid occupancy-grid frame")
    xmin,xmax,ymin,ymax,res=bounds
    need(0<res<=100 and xmin<xmax and ymin<ymax and
         math.isclose(xmax-xmin,width*res,rel_tol=1e-5,abs_tol=res*.05) and
         math.isclose(ymax-ymin,height*res,rel_tol=1e-5,abs_tol=res*.05),
         "Native grid is not a calibrated reference frame")
    return width,height,bounds


def _grid_pixel(coords,w,h,bounds):
    xmin,xmax,ymin,ymax,res=bounds
    x,y=coords[:2]
    need(math.isfinite(x) and math.isfinite(y) and
         xmin<=x<xmax and ymin<=y<ymax,
         "Native point is outside its own occupancy grid")
    col=math.floor((x-xmin)/res)
    lower=math.floor((y-ymin)/res)
    need(0<=col<w and 0<=lower<h,"Native point is outside grid cells")
    # We keep grid-native storage y (bottom-up) for packed 5-byte cells.
    center_x=xmin+(col+.5)*res
    center_y=ymin+(lower+.5)*res
    need(abs(center_x-x)<=res*.1 and abs(center_y-y)<=res*.1,
         "Native area boundary point does not corroborate a grid cell center")
    return col,lower


def match(plan:customers.MapPlan,scheme:native_schemes.Scheme,mrpt) -> Binding:
    """Fail closed if ANY existing area cannot be paired with exactly one room.

    No assumptions about ordering: native area index and room ID must match
    explicitly, even when area objects arrive permuted.
    """
    need(type(plan) is customers.MapPlan and
         type(scheme) is native_schemes.Scheme,"Unexpected native map data")
    rooms=plan.rooms
    native=scheme.native_areas
    need(0<len(rooms)==len(native)<=MAX_ROOMS,
         "Native room/area counts differ or exceed bound")
    width,height,bounds=_grid(scheme.grid_raw,mrpt)
    resolution=bounds[-1]
    by_id={}
    for room in rooms:
        rid=room.field_4
        need(type(rid) is int and 0<=rid<=255 and rid not in by_id,
             "Duplicate or invalid native room ID candidate")
        need(type(room.center_bits) is bytes and len(room.center_bits)==8,
             "Missing CCleanRoom reference center")
        coords=struct.unpack("<2f",room.center_bits)
        need(all(math.isfinite(v) for v in coords),
             "Invalid CCleanRoom reference center")
        by_id[rid]=coords

    seen_ids=set()
    seen_indices=set()
    paired=[]
    points_total=0
    packed_total=0
    doors=0
    for area in native:
        need(type(area) is native_areas.Area and
             type(area.two_fields_raw) is bytes and
             len(area.two_fields_raw)==8,
             "Unknown CAreaGeneration identity field")
        index,room_id=struct.unpack("<2I",area.two_fields_raw)
        need(index<len(native) and index not in seen_indices,
             "Repeated or invalid native area index")
        need(room_id in by_id and room_id not in seen_ids,
             "Native area has no unique matching CCleanRoom")
        seen_indices.add(index)
        seen_ids.add(room_id)
        anchor=by_id[room_id]
        center=_pose(area.anchor_pose,mrpt)
        need(math.dist(anchor,center[:2])<=resolution*.1,
             "Native area anchor differs from CCleanRoom reference center")

        raw=area.packed_cells
        need(type(raw) is bytes and len(raw)%5==0 and len(raw)>0,
             "Native area lacks packed boundary cells")
        packed_total+=len(raw)//5
        need(packed_total<=MAX_PACKED,"Excessive native area packed cells")
        positions=set()
        for x,y,_ in struct.iter_unpack("<hhb",raw):
            need(0<=x<width and 0<=y<height,
                 "Area packed boundary cell falls outside grid")
            positions.add((x,y))
        need(type(area.pose_groups) is tuple and len(area.pose_groups)==3,
             "Unknown native area pose collections")
        boundary=area.pose_groups[0]
        need(len(boundary)>0,"Native boundary pose collection is empty")
        points_total+=len(boundary)
        need(points_total<=MAX_POINTS,"Excessive native boundary point records")
        for raw_pose in boundary:
            p=_pose(raw_pose,mrpt)
            grid_cell=_grid_pixel(p,width,height,bounds)
            need(grid_cell in positions,
                 "Native candidate boundary has no packed-cell corroboration")
        doors+=len(area.doors)
        need(doors<=MAX_POINTS,"Excessive candidate door records")
        paired.append(BoundRoom(room_id,index))
    need(seen_ids==set(by_id) and seen_indices==set(range(len(native))),
         "Native room/area matching was incomplete")
    # Cleaning plans may include subsets of rooms, but MUST NOT create
    # references to unknown native room IDs. This is diagnostic only:
    # full plan semantics have not yet been reverse-engineered.
    known=set(by_id)
    plan_rooms_ok=all(room.field_4 in known
                      for item in plan.plans for room in item.rooms)
    return Binding(
        records=tuple(sorted(paired,key=lambda p:p.area_index)),
        native_room_count=len(rooms),
        native_area_count=len(native),
        anchor_verified_count=len(rooms),
        corroborated_boundary_point_count=points_total,
        packed_boundary_record_count=packed_total,
        candidate_door_count=doors,
        cleaning_plan_count=len(plan.plans),
        cleaning_plan_rooms_reference_known_ids=plan_rooms_ok,
        native_edit_supported=False,
    )


def privacy_summary(binding:Binding) -> dict:
    need(type(binding) is Binding and not binding.native_edit_supported,
         "Unexpected binding qualification")
    return {
        "format":"viomi-native-room-area-correspondence-v1",
        "room_area_relation":"area_index_plus_catalogue_room_id_correlated",
        "native_room_count":binding.native_room_count,
        "native_area_count":binding.native_area_count,
        "unique_room_matches":binding.anchor_verified_count,
        "all_reference_anchors_corroborated":True,
        "boundary_point_count":binding.corroborated_boundary_point_count,
        "packed_boundary_record_count":binding.packed_boundary_record_count,
        "candidate_door_count":binding.candidate_door_count,
        "cleaning_plan_count":binding.cleaning_plan_count,
        "cleaning_plan_rooms_reference_known_ids":
            binding.cleaning_plan_rooms_reference_known_ids,
        "native_room_ids_write_semantics_verified":False,
        "doors_and_adjacency_semantics_verified":False,
        "new_native_room_semantics_verified":False,
        "firmware_native_room_edit_supported":False,
        "no_device_commands":True,
    }

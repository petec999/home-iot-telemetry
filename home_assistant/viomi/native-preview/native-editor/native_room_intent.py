#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""PRIVATE inert rendered-cut -> native Viomi candidate-room intent.

This is the offline bridge between a line drawn on ANY verified rendered
map and the actual stock V8 native CCleanRoom/CAreaGeneration boundary.

Prerequisites:
- a complete, verified native customer-map catalogue and CSchemeData;
- a SHA-bound independent native↔rendered calibration with >=4 witnesses;
- a unique native room/area binding from immutable source files;
- BOTH rendered cut endpoints individually corroborated (within 0.45
  native occupancy-grid cells) by distinct boundary pose candidates
  belonging to the exact selected native room.

Only then create an inert private V8 static-key sample arrange_room payload
through native_split_rpc_preview. It is not proof of two connected resulting
rooms, actual firmware pointArr frame, split/merge enum, new room IDs or
write/readback. It CANNOT send commands, write files, or change HA/robot.
No house-specific room names, K11, parter or fixed dimensions.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
from typing import Mapping

import customer_map_codec as customers
import native_frame_registration as frames
import native_map_catalogue as catalogue
import native_room_binding as binding
import native_scheme_container as schemes
import native_split_rpc_preview as rpc

MAX_BOUNDARY_POINTS=50000
MAX_SNAP_DISTANCE=0.45
MIN_DISTANCE_GAP=0.10


class UnqualifiedNativeIntent(ValueError):
    """The drawn cut does not correspond to a unique real native room."""


def need(ok,why):
    if not ok:
        raise UnqualifiedNativeIntent(why)


@dataclass(frozen=True,slots=True)
class PrivateIntent:
    source_map_identity:str
    native_room_id:int
    native_boundary_indices:tuple[int,int]
    native_grid_endpoints:tuple[tuple[float,float],tuple[float,float]]
    private_rpc_preview:rpc.PrivatePreview
    native_frame_registration_verified:bool=True
    actual_native_cut_geometry_verified:bool=False
    vendor_point_arr_transform_verified:bool=False
    firmware_map_write_authorized:bool=False


def _unique_snap(endpoint,positions):
    # A user-drawn endpoint must lie unambiguously on THIS native room
    # candidate boundary, not a nearby different room or inferred HA label.
    need(type(endpoint) is tuple and len(endpoint)==2 and
         type(positions) is tuple and 0<len(positions)<=MAX_BOUNDARY_POINTS,
         "Unknown bounded native room boundary")
    ranked=sorted((math.dist(endpoint,xy),index)
                  for index,xy in enumerate(positions))
    nearest,index=ranked[0]
    need(nearest<=MAX_SNAP_DISTANCE,
         "Rendered split endpoint is not on a native boundary")
    if len(ranked)>1:
        need(ranked[1][0]-nearest>=MIN_DISTANCE_GAP,
             "Ambiguous native boundary correspondence")
    return index


def preview(files:Mapping[str,bytes],
            mrpt,
            registration:frames.Registration,
            native_map_id:int,
            native_room_id:int,
            rendered_a:tuple[float,float],
            rendered_b:tuple[float,float],
            expected_map_identity:str)->PrivateIntent:
    need(type(registration) is frames.Registration and
         registration.native_grid_registration_verified and
         not registration.vendor_point_arr_registration_verified and
         not registration.firmware_map_write_authorized and
         registration.witness_count>=frames.MIN_LANDMARKS and
         registration.held_out_count>=2 and
         registration.max_error_cells<=frames.MAX_RESIDUAL_CELLS and
         registration.identity==expected_map_identity,
         "Unqualified rendered-to-native map registration")
    source=catalogue.select(files)
    status=catalogue.decoded_catalogue(source,mrpt)
    matches=[m for m in status["maps"] if m["map_id"]==native_map_id]
    need(len(matches)==1 and
         matches[0]["status"]=="qualified_read_only" and
         matches[0]["source_identity_sha256"]==expected_map_identity,
         "Selected native map identity is stale or unsupported")
    customer=customers.verified_roundtrip(source[catalogue.NAME])
    matched=[p for p in customer.maps if p.map_id==native_map_id]
    need(len(matched)==1,"Ambiguous selected native customer plan")
    scheme=schemes.verified_roundtrip(
        source["log/scheme_data.info"+str(native_map_id)],mrpt)
    native_binding=binding.match(matched[0],scheme,mrpt)
    need(any(x.room_id==native_room_id for x in native_binding.records),
         "Selected native room does not match an area")
    width,height,bounds=binding._grid(scheme.grid_raw,mrpt)
    frame=registration.frame
    need(frame.width==width and frame.height==height and
         len(frame.bounds)==len(bounds) and
         all(math.isclose(a,b,abs_tol=1e-9,rel_tol=1e-9)
             for a,b in zip(frame.bounds,bounds)) and
         frame.source_identity_sha256==expected_map_identity,
         "Rendered calibration uses a different native grid frame")
    cut=frames.cut_preview(registration,rendered_a,rendered_b,
                           expected_map_identity=expected_map_identity)
    left,right=cut["native_grid_endpoints"]

    native_areas=[a for a in scheme.native_areas
                  if struct.unpack("<2I",a.two_fields_raw)[1]==native_room_id]
    need(len(native_areas)==1,"Selected native area is not unique")
    poses=native_areas[0].pose_groups[0]
    need(2<=len(poses)<=MAX_BOUNDARY_POINTS,
         "No distinct native boundary endpoints")
    # Convert verified native POSE grid cells into cell-center coordinates.
    # This is NOT a Viomi vendor coordinate transform.
    points=[]
    for raw in poses:
        p=binding._pose(raw,mrpt)
        col,row=binding._grid_pixel(p,width,height,bounds)
        points.append((col+0.5,row+0.5))
    indices=(_unique_snap(left,tuple(points)),
             _unique_snap(right,tuple(points)))
    need(indices[0]!=indices[1],"Cut snaps to the same native boundary pose")
    private=rpc.preview(source,native_map_id,native_room_id,
                        indices[0],indices[1],
                        expected_map_identity,mrpt,
                        wire_profile=rpc.WIRE_V8_STATIC)
    need(not private.firmware_write_authorized and
         private.no_device_commands and
         private.reference_identity==expected_map_identity,
         "Unexpected hardware permission in an inert split proposal")
    return PrivateIntent(
        expected_map_identity,native_room_id,indices,(left,right),private)


def privacy_summary(intent:PrivateIntent):
    need(type(intent) is PrivateIntent and
         not intent.firmware_map_write_authorized,
         "Unexpected native intent authority")
    return {
        "format":"viomi-native-room-cut-readonly-intent-v1",
        "rendered_to_native_grid_registered":True,
        "both_endpoint_snaps_correspond_to_native_room_boundary":True,
        "source_native_room_id_correlated":True,
        "source_native_map_identity_correlated":True,
        "same_native_boundary_point_used_twice":False,
        "native_room_split_geometry_verified":False,
        "vendor_coordinate_transform_verified":False,
        "firmware_map_write_authorized":False,
        "private_room_ids_and_coordinates_omitted":True,
        "robot_commands":0,
        "filesystem_writes":0,
    }

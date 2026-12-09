#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Inert vendor-native Viomi split-room RPC preview for a verified native map.

Based on:
* captured viomi-v7 arrange_room from Valetudo #570 (2020);
* current Valetudo ViomiMapSegmentEditCapability arrange_room implementation.
On the owner's Viomi V8 3.5.3_0017, static RobotApp ARM disassembly
CONFIRMS the parser reads mapID, roomID, type, lang, pointArr and roomArr,
with dispatch following the map_plan comparison pattern. However runtime
accept/reload, vendor map ID equivalence, split semantics and coordinate
conversion are NOT YET hardware-qualified.

This module accepts no raw PNG coordinates and no physical floor labels.
Caller identifies ANY map by native ID + immutable SHA and ANY existing
native room by CCleanRoom.field_4, then selects TWO existing boundary poses.
The exact room↔area anchor and native-grid reference frame are verified.

The proposed sample shape contains PRIVATE native map ID, room ID and MRPT
metric line coordinates; NEVER log/commit it or expose in public /config/www.
Its coordinates are NOT qualified for the vendor pointArr frame. The actual
3iRobotix/Valetudo transform is deliberately handled in an independent
source-bound offline module and MUST NOT be inferred from native MRPT poses.
No robot, network, HA, shell, file, MQTT or write API exists in this module.
A resulting payload MUST NEVER be interpreted as permission to send it.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
import sys
from typing import Mapping

import customer_map_codec as customers
import native_room_binding as binding
import native_scheme_container as schemes
import native_map_catalogue as catalogue

WIRE_V8_STATIC="viomi_v8_0017_native_parser_keys_statically_correlated_only"
WIRE_V7="viomi_v7_capture_2020_unverified_on_v8"
WIRE_VALETUDO="valetudo_viomi_source_unverified_on_v8"
WIRES=(WIRE_V8_STATIC,WIRE_V7,WIRE_VALETUDO)
LANGS=frozenset(("en","de","pl"))
CUT_POINTS_REQUIRED=2


class UnsafeNativePreview(ValueError):
    """The proposed native operation is unqualified even as a preview."""


def need(ok,why):
    if not ok:
        raise UnsafeNativePreview(why)


def _js_round_2(value:float):
    # Parity with Valetudo's Math.round((number + EPSILON)*100)/100.
    # None of this establishes native map/image frame registration.
    need(type(value) in (float,int) and math.isfinite(value) and
         abs(value)<=100000,"Invalid native metric coordinate")
    converted=math.floor((value+sys.float_info.epsilon)*100+0.5)/100
    return 0.0 if converted==0 else converted


def _wire_coord(point):
    need(type(point) is tuple and len(point)==2,
         "Unknown native metric point")
    return "_".join(format(_js_round_2(value),".2f").rstrip("0").rstrip(".")
                    for value in point)


@dataclass(frozen=True,slots=True)
class PrivatePreview:
    map_id:int
    source_room_id:int
    reference_identity:str
    endpoint_pose_indices:tuple[int,int]
    metric_cut:tuple[tuple[float,float],tuple[float,float]]
    reference_grid_resolution:float
    # Private, not to be logged or sent without a separate implementation:
    sample_wire_method:str
    sample_wire_payload:dict
    sample_wire_profile:str
    # These are inert REFERENCE-only values, not verified vendor pointArr.
    wire_coordinate_source_is_mrpt_metric_unverified:bool=True
    sample_map_id_is_native_customer_id_only:bool=True
    stock_v8_point_arr_frame_verified:bool=False
    has_proven_v8_rpc_support:bool=False
    has_proven_vendor_map_id_equivalence:bool=False
    has_proven_cut_to_true_room_geometry:bool=False
    firmware_write_authorized:bool=False
    no_device_commands:bool=True


def preview(files:Mapping[str,bytes],native_map_id:int,room_id:int,
            boundary_index_a:int,boundary_index_b:int,
            expected_map_identity:str,mrpt,*,wire_profile:str=WIRE_V8_STATIC,
            language:str="en")->PrivatePreview:
    """Construct **ONLY** the proposed wire shape using native boundary poses.

    Does not accept arbitrary map dimensions, HA image pixel positions,
    arbitrary native IDs, or a stale map identity.
    """
    need(type(native_map_id) is int and 0<native_map_id<=0xffffffff and
         type(room_id) is int and 0<=room_id<=255,
         "Invalid native map/room selection")
    need(type(expected_map_identity) is str and
         len(expected_map_identity)==64 and
         all(c in "0123456789abcdef" for c in expected_map_identity),
         "Missing immutable native source map identity")
    need(wire_profile in WIRES and language in LANGS,
         "Unqualified vendor RPC profile/language")
    for value in (boundary_index_a,boundary_index_b):
        need(type(value) is int and 0<=value<=50000,
             "Unexpected boundary point index")
    need(boundary_index_a!=boundary_index_b,"Cut endpoints must differ")
    sources=catalogue.select(files)
    catalog=catalogue.decoded_catalogue(sources,mrpt)
    match=[m for m in catalog["maps"] if m["map_id"]==native_map_id]
    need(len(match)==1 and match[0]["status"]=="qualified_read_only" and
         match[0]["source_identity_sha256"]==expected_map_identity,
         "Native map identity has changed or native grammar is unsupported")
    records=customers.verified_roundtrip(sources[catalogue.NAME])
    plans=[p for p in records.maps if p.map_id==native_map_id]
    need(len(plans)==1,"Ambiguous selected native customer map")
    blob=sources["log/scheme_data.info"+str(native_map_id)]
    scheme=schemes.verified_roundtrip(blob,mrpt)
    checked=binding.match(plans[0],scheme,mrpt)
    need(any(x.room_id==room_id for x in checked.records),
         "Source room has no verified native area binding")
    indexed=[a for a in scheme.native_areas
             if struct.unpack("<2I",a.two_fields_raw)[1]==room_id]
    need(len(indexed)==1,"Ambiguous native source area for room")
    candidates=indexed[0].pose_groups[0]
    need(0<=boundary_index_a<len(candidates) and
         0<=boundary_index_b<len(candidates),
         "Native boundary point index out of source range")
    grid_w,grid_h,bounds=binding._grid(scheme.grid_raw,mrpt)
    metric=[]
    for index in (boundary_index_a,boundary_index_b):
        px=binding._pose(candidates[index],mrpt)
        binding._grid_pixel(px,grid_w,grid_h,bounds)
        metric.append((px[0],px[1]))
    span=math.dist(metric[0],metric[1])
    resolution=bounds[-1]
    need(span>=max(2*resolution,0.2),
         "Native boundary points too close for a useful preview line")
    # Independent geometry proofs are still missing: one boundary edge to
    # another does not guarantee a legal cut into two coherent regions.
    joined=[1,_wire_coord(metric[0]),_wire_coord(metric[1])]
    if wire_profile in (WIRE_V8_STATIC,WIRE_V7):
        payload={
            "lang":language,
            "mapID":native_map_id,
            "pointArr":[joined],
            "roomID":room_id,
            "type":1,
        }
    else:
        payload={
            "lang":language,
            "mapId":native_map_id,
            "pointArr":[joined],
            "roomId":room_id,
            "type":1,
        }
    # WARNING: These are structurally analogous, NON-SENDABLE sample objects.
    # Their coordinates come from MRPT POSE and their map ID comes from the
    # native customer map. Those sources are NOT verified to equal the 3i
    # uploaded-map frame / vendorMapId used by Valetudo or the stock V8 RPC.
    # No send()/execute()/write() capability exists in this module.
    return PrivatePreview(
        map_id=native_map_id,
        source_room_id=room_id,
        reference_identity=expected_map_identity,
        endpoint_pose_indices=(boundary_index_a,boundary_index_b),
        metric_cut=(metric[0],metric[1]),
        reference_grid_resolution=resolution,
        sample_wire_method="arrange_room",
        sample_wire_payload=payload,
        sample_wire_profile=wire_profile,
    )


def public_report(value:PrivatePreview)->dict:
    need(type(value) is PrivatePreview and
         value.firmware_write_authorized is False and
         value.no_device_commands is True and
         value.wire_coordinate_source_is_mrpt_metric_unverified is True and
         value.sample_map_id_is_native_customer_id_only is True and
         value.stock_v8_point_arr_frame_verified is False,
         "Unexpected preview authority or frame equivalence")
    return {
        "format":"viomi-native-rpc-candidate-preview-v1",
        "source_native_map_identity_matched":True,
        "source_native_room_area_binding_matched":True,
        "selected_endpoints_from_existing_native_boundary":True,
        "private_rpc_payload_omitted":True,
        "vendor_command_family_observed_on_other_viomi_versions":True,
        "v8_parser_field_names_statically_correlated":(
            value.sample_wire_profile==WIRE_V8_STATIC),
        "rpc_confirmed_on_v8":False,
        "vendor_map_id_correspondence_confirmed":False,
        "sample_metric_coordinates_are_not_proven_vendor_point_arr":True,
        "sample_native_customer_map_id_is_not_proven_vendor_map_id":True,
        "stock_v8_point_arr_frame_verified":False,
        "preview_png_to_native_coordinate_registration_confirmed":False,
        "true_room_split_geometry_confirmed":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "filesystem_writes":0,
    }

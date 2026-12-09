#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Inert, source-bound Viomi V8/3iRobotix room-edit research readiness.

Accepts already materialized PRIVATE native MRPT and 3i uploaded-map
snapshots, each identified by its own expected SHA-256, and the pinned
read-only MRPT decoder. It combines qualified *structural* evidence:
  native CCleanRoom <-> CAreaGeneration,
  3i upload block/index + segment-name table,
  numerical (not physical) 3i-vs-native segment ID overlap,
  3i display mask topology,
  and optionally a conservative source-image cut simulation.

A successful result still has ALL hardware/identity gates FALSE:
authentic 3i capture provenance, physical same-map identity, cross-frame
registration, actual V8 pointArr and type meanings, persistence/rollback.
Never feed the diagnostic into any robot-command or native-map writer.

No file, network, shell, Home Assistant or robot API is present.
The complete private report must never be logged to public services.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import native_3i_segment_correspondence as correspondence
import threeirobotix_upload_inventory as threei_inventory
import threeirobotix_segment_topology as topology
import threeirobotix_cut_geometry as cut


class UnqualifiedReadiness(ValueError):
    """The sources are incomplete, or a proposed diagnostic is unsafe."""


def need(ok,message):
    if not ok:
        raise UnqualifiedReadiness(message)


@dataclass(frozen=True,slots=True)
class PrivateReadiness:
    native_and_3i_ids:correspondence.PrivateCorrespondence
    upload_index:threei_inventory.PrivateInventory
    source_topology:topology.PrivateTopology
    optional_cut:cut.PrivateCutSimulation|None
    read_only_structure_audit_completed:bool=True
    independent_3i_capture_origin_verified:bool=False
    same_physical_map_identity_verified:bool=False
    native_customer_vendor_map_id_equivalence_verified:bool=False
    native_mrpt_to_3i_frame_verified:bool=False
    v8_type_and_point_arr_semantics_verified:bool=False
    native_edit_persistence_and_rollback_verified:bool=False
    firmware_map_write_authorized:bool=False


def assess(native_files:Mapping[str,bytes],
           mrpt,
           native_map_id:int,
           expected_native_identity_sha256:str,
           inflated_3i:bytes,
           expected_inflated_3i_sha256:str,
           compressed_3i_sha256:str,
           *,
           candidate_segment_id:int|None=None,
           candidate_line_start:tuple[int,int]|None=None,
           candidate_line_end:tuple[int,int]|None=None)->PrivateReadiness:
    # All optional cut inputs must be supplied together, or none.
    requested=(candidate_segment_id,candidate_line_start,candidate_line_end)
    need(all(x is None for x in requested) or
         all(x is not None for x in requested),
         "Incomplete private display-cut selection")
    index=threei_inventory.inventory(
        inflated_3i,
        expected_inflated_sha256=expected_inflated_3i_sha256,
        compressed_source_sha256=compressed_3i_sha256)
    threei_inventory.public_summary(index)
    rooms=correspondence.compare(
        native_files,mrpt,native_map_id,expected_native_identity_sha256,
        inflated_3i,index)
    correspondence.public_summary(rooms)
    topo=topology.inspect(inflated_3i,index)
    topology.public_summary(topo)
    need(rooms.upload_inflated_sha256==index.inflated_source_sha256==
             topo.source_inflated_sha256 and
         topo.source_image_block_sha256==index.prefix.image_block_sha256 and
         rooms.native_map_identity_sha256==expected_native_identity_sha256 and
         rooms.native_map_id==native_map_id,
         "Native/3i source evidence has drifted")
    candidate=None
    if all(x is not None for x in requested):
        candidate=cut.simulate(
            inflated_3i,index,candidate_segment_id,
            candidate_line_start,candidate_line_end)
        cut.public_summary(candidate)
        need(candidate.topology_source.source_inflated_sha256==
                 topo.source_inflated_sha256 and
             candidate.topology_source.source_image_block_sha256==
                 topo.source_image_block_sha256,
             "Cut no longer belongs to the source 3i upload")
    return PrivateReadiness(rooms,index,topo,candidate)


def public_summary(value:PrivateReadiness)->dict:
    need(type(value) is PrivateReadiness and
         value.read_only_structure_audit_completed is True and
         value.independent_3i_capture_origin_verified is False and
         value.same_physical_map_identity_verified is False and
         value.native_customer_vendor_map_id_equivalence_verified is False and
         value.native_mrpt_to_3i_frame_verified is False and
         value.v8_type_and_point_arr_semantics_verified is False and
         value.native_edit_persistence_and_rollback_verified is False and
         value.firmware_map_write_authorized is False and
         type(value.native_and_3i_ids) is correspondence.PrivateCorrespondence and
         type(value.upload_index) is threei_inventory.PrivateInventory and
         type(value.source_topology) is topology.PrivateTopology and
         (value.optional_cut is None or
          type(value.optional_cut) is cut.PrivateCutSimulation),
         "Unexpected hardware qualification or malformed readiness evidence")
    ids=correspondence.public_summary(value.native_and_3i_ids)
    threei_inventory.public_summary(value.upload_index)
    topology.public_summary(value.source_topology)
    need(value.native_and_3i_ids.upload_inflated_sha256==
             value.upload_index.inflated_source_sha256==
             value.source_topology.source_inflated_sha256 and
         value.source_topology.source_image_block_sha256==
             value.upload_index.prefix.image_block_sha256,
         "Readiness sources no longer refer to one original 3i upload")
    if value.optional_cut is not None:
        cut.public_summary(value.optional_cut)
        need(value.optional_cut.topology_source.source_image_block_sha256==
                 value.source_topology.source_image_block_sha256 and
             value.optional_cut.topology_source.source_inflated_sha256==
                 value.source_topology.source_inflated_sha256,
             "Cut is not tied to same candidate source")
    return {
        "format":"viomi-stock-v8-native-3i-readiness-read-only-v1",
        "source_structures_decoded_without_device_operations":True,
        "native_room_area_source_bound":True,
        "threei_index_and_segment_table_source_bound":True,
        "threei_display_topology_source_bound":True,
        "native_and_threei_numeric_room_id_overlap_count":
            ids["equal_numeric_id_count"],
        "optional_private_display_cut_candidate_passed":
            value.optional_cut is not None,
        "authentic_threei_capture_origin_verified":False,
        "same_physical_map_verified":False,
        "native_vendor_map_id_equivalence_verified":False,
        "native_mrpt_to_threei_coordinate_registration_verified":False,
        "stock_v8_type_point_arr_semantics_verified":False,
        "native_edit_persistence_and_rollback_verified":False,
        "native_room_edit_authorized":False,
        "private_source_ids_room_ids_geometry_and_hashes_omitted":True,
        "robot_commands":0,
        "filesystem_writes":0,
    }

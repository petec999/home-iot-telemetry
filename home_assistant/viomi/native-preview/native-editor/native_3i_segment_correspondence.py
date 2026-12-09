#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""PRIVATE inert numerical-ID comparison: 3i segments vs native V8 rooms.

Two different map representations are independently decoded and source-bound:
* stock native customer_map_list_path.plan and CSchemeData (MRPT), including
  verified CCleanRoom <-> CAreaGeneration anchors and boundary cell records;
* previously saved 3iRobotix uploaded-map bytes with an independently checked
  repeated-ID block index and segment-name table.

This routine compares ONLY the numeric room identifiers observed in the two
formats. Even perfect equality is NOT proof that the uploaded map is the
selected native map, or that those numbers refer to the same physical rooms.
The upload uniqueMapId, image-header mapId, native customer-map ID and SHA-256
source identities are deliberately kept separate.

Private ID lists, map IDs, geometry and source checksums are NEVER placed in
public reports. This module has NO I/O and cannot authorize arrange_room,
floor restoration, robot commands, map writes, or navigation.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import customer_map_codec as customers
import native_map_catalogue as catalogue
import native_room_binding as binding
import native_scheme_container as schemes
import threeirobotix_upload_inventory as threei_inventory
import threeirobotix_segment_evidence as threei_segments

MAX_CANDIDATE_ROOMS=255


class UnqualifiedCorrespondence(ValueError):
    """The two independent source records are stale or inconsistent."""


def need(ok,message):
    if not ok:
        raise UnqualifiedCorrespondence(message)


@dataclass(frozen=True,slots=True)
class PrivateCorrespondence:
    native_map_id:int
    native_map_identity_sha256:str
    upload_inflated_sha256:str
    upload_unique_map_id:int
    image_header_map_id:int
    native_room_ids:tuple[int,...]
    uploaded_segment_ids:tuple[int,...]
    numeric_overlap_ids:tuple[int,...]
    native_only_ids:tuple[int,...]
    uploaded_only_ids:tuple[int,...]
    native_binding_anchor_count:int
    native_room_area_correspondence_verified:bool=True
    # Deliberately FALSE, regardless of overlapping IDs or map-ID equality.
    independent_upload_provenance_verified:bool=False
    vendor_and_native_map_identity_equivalence_verified:bool=False
    native_and_3i_segment_identity_verified:bool=False
    native_and_3i_coordinate_registration_verified:bool=False
    stock_v8_arrange_room_verified:bool=False
    firmware_map_write_authorized:bool=False


def compare(native_files:Mapping[str,bytes],mrpt,native_map_id:int,
            expected_native_identity_sha256:str,
            inflated_3i:bytes,
            threei_index:threei_inventory.PrivateInventory)->PrivateCorrespondence:
    need(type(native_map_id) is int and
         0<native_map_id<=0xffffffff and
         type(expected_native_identity_sha256) is str and
         len(expected_native_identity_sha256)==64 and
         all(c in "0123456789abcdef"
             for c in expected_native_identity_sha256),
         "Unknown immutable native map selection")
    sources=catalogue.select(native_files)
    listing=catalogue.decoded_catalogue(sources,mrpt)
    matches=[m for m in listing["maps"] if m["map_id"]==native_map_id]
    need(len(matches)==1 and
         matches[0]["status"]=="qualified_read_only" and
         matches[0]["source_identity_sha256"]==
             expected_native_identity_sha256,
         "Native map snapshot is stale or unqualified")
    customer=customers.verified_roundtrip(sources[catalogue.NAME])
    plans=[p for p in customer.maps if p.map_id==native_map_id]
    need(len(plans)==1,"Ambiguous source native customer-map plan")
    scheme_name="log/scheme_data.info"+str(native_map_id)
    need(scheme_name in sources,"Missing selected native source scheme")
    scheme=schemes.verified_roundtrip(sources[scheme_name],mrpt)
    matched=binding.match(plans[0],scheme,mrpt)
    need(matched.native_edit_supported is False and
         matched.anchor_verified_count==len(matched.records) and
         len(matched.records)==len(plans[0].rooms),
         "Unqualified native CCleanRoom to CAreaGeneration anchors")

    # Revalidate the exact 3i source and ID table before comparison.
    threei_inventory.public_summary(threei_index)
    segment=threei_segments.inspect(inflated_3i,threei_index)
    threei_segments.public_summary(segment)
    need(segment.actual_native_room_id_correspondence_verified is False and
         segment.actual_native_map_identity_verified is False and
         segment.stock_v8_arrange_room_verified is False and
         segment.firmware_map_write_authorized is False and
         threei_index.prefix.actual_native_map_identity_verified is False,
         "Unexpected cross-format qualification in a source-only diagnostic")
    native_ids=tuple(sorted(record.room_id for record in matched.records))
    upload_ids=tuple(sorted(segment.candidate_segment_ids))
    need(0<len(native_ids)<=binding.MAX_ROOMS and
         len(upload_ids)<=MAX_CANDIDATE_ROOMS and
         len(native_ids)==len(set(native_ids)) and
         len(upload_ids)==len(set(upload_ids)),
         "Duplicate or excessive candidate room identities")
    common=set(native_ids)&set(upload_ids)
    return PrivateCorrespondence(
        native_map_id,expected_native_identity_sha256,
        threei_index.inflated_source_sha256,
        threei_index.prefix.uploaded_unique_map_id,
        threei_index.prefix.image_header_map_id,
        native_ids,upload_ids,tuple(sorted(common)),
        tuple(sorted(set(native_ids)-common)),
        tuple(sorted(set(upload_ids)-common)),
        matched.anchor_verified_count)


def public_summary(value:PrivateCorrespondence)->dict:
    need(type(value) is PrivateCorrespondence and
         value.native_room_area_correspondence_verified is True and
         value.independent_upload_provenance_verified is False and
         value.vendor_and_native_map_identity_equivalence_verified is False and
         value.native_and_3i_segment_identity_verified is False and
         value.native_and_3i_coordinate_registration_verified is False and
         value.stock_v8_arrange_room_verified is False and
         value.firmware_map_write_authorized is False and
         type(value.native_map_id) is int and
         0<value.native_map_id<=0xffffffff and
         type(value.upload_unique_map_id) is int and
         0<value.upload_unique_map_id<=0xffffffff and
         type(value.image_header_map_id) is int and
         0<value.image_header_map_id<=0xffffffff and
         type(value.native_map_identity_sha256) is str and
         type(value.upload_inflated_sha256) is str and
         all(len(x)==64 and all(c in "0123456789abcdef" for c in x)
             for x in (value.native_map_identity_sha256,
                       value.upload_inflated_sha256)) and
         type(value.native_room_ids) is tuple and
         type(value.uploaded_segment_ids) is tuple and
         type(value.numeric_overlap_ids) is tuple and
         type(value.native_only_ids) is tuple and
         type(value.uploaded_only_ids) is tuple and
         all(type(x) is int and 0<=x<=255
             for items in (value.native_room_ids,
                           value.uploaded_segment_ids,
                           value.numeric_overlap_ids,
                           value.native_only_ids,
                           value.uploaded_only_ids)
             for x in items) and
         0<len(value.native_room_ids)<=binding.MAX_ROOMS and
         len(value.uploaded_segment_ids)<=MAX_CANDIDATE_ROOMS and
         all(tuple(sorted(set(items)))==items
             for items in (value.native_room_ids,
                           value.uploaded_segment_ids,
                           value.numeric_overlap_ids,
                           value.native_only_ids,
                           value.uploaded_only_ids)) and
         set(value.numeric_overlap_ids)==
             set(value.native_room_ids)&set(value.uploaded_segment_ids) and
         set(value.native_only_ids)==
             set(value.native_room_ids)-set(value.uploaded_segment_ids) and
         set(value.uploaded_only_ids)==
             set(value.uploaded_segment_ids)-set(value.native_room_ids) and
         type(value.native_binding_anchor_count) is int and
         value.native_binding_anchor_count==len(value.native_room_ids),
         "Inconsistent source-bound correlation or forged write permission")
    return {
        "format":"viomi-native-3i-room-id-overlap-diagnostic-v1",
        "native_ccleanroom_to_area_binding_qualified":True,
        "native_room_count":len(value.native_room_ids),
        "threei_segment_count":len(value.uploaded_segment_ids),
        "equal_numeric_id_count":len(value.numeric_overlap_ids),
        "native_only_numeric_id_count":len(value.native_only_ids),
        "threei_only_numeric_id_count":len(value.uploaded_only_ids),
        "native_and_3i_room_counts_equal":
            len(value.native_room_ids)==len(value.uploaded_segment_ids),
        "native_map_id_equals_threei_upload_unique_id_observed":
            value.native_map_id==value.upload_unique_map_id,
        "threei_image_header_map_id_equals_upload_unique_id_observed":
            value.image_header_map_id==value.upload_unique_map_id,
        "matching_numbers_do_not_prove_same_room":True,
        "upload_provenance_verified":False,
        "native_to_threei_map_identity_verified":False,
        "native_to_threei_room_identity_verified":False,
        "native_to_threei_geometry_verified":False,
        "stock_v8_arrange_room_verified":False,
        "private_room_ids_map_ids_and_hashes_omitted":True,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

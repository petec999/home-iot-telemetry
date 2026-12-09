#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""PRIVATE inert segment raster statistics for a captured 3iRobotix image.

Mirrors the pinned public Valetudo ThreeIRobotixMapParser's observed
PARSE_IMAGE_BLOCK pixel classification:
  0=not floor, 1=unsegmented floor, 255=wall; other values are candidate
  segment IDs, with a value >=60 treated as 'active' and offset by -50.
This source heuristic is NOT proof of a stock V8 room-ID or edit contract.

The source is a byte-exact, SHA-checked 3i uploaded-map image block from
a conservative block inventory. Independently validate the SEGMENT_NAMES
table before comparing its candidate IDs with raster labels. Raster names,
pixels, spatial extents, IDs and private hashes never leave the private
result. Public reports expose only aggregate counts, never geometry.

This does not prove that labels, names, native MRPT CCleanRoom IDs, or the
physical floor correspond. No network, file I/O, HA, robot or RPC actions.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib

import threeirobotix_upload_inventory as upload_index
import threeirobotix_segment_evidence as named

MAX_RASTER_PIXELS=4_000_000


class UnqualifiedRaster(ValueError):
    """Private 3i image raster or source identity cannot be qualified."""


def need(ok,message):
    if not ok:
        raise UnqualifiedRaster(message)


@dataclass(frozen=True,slots=True)
class PrivateSegmentRaster:
    segment_id:int
    pixel_count:int
    active_pixel_count:int
    # Public Valetudo y is inverted relative to 3i row-major pixel storage.
    # Inclusive bounds, image pixel indices only; NOT MRPT/native coordinates.
    image_bbox:tuple[int,int,int,int]
    present_in_name_table:bool


@dataclass(frozen=True,slots=True)
class PrivateRasterEvidence:
    source_inflated_sha256:str
    source_image_block_sha256:str
    segment_records:tuple[PrivateSegmentRaster,...]
    name_table_segment_ids:tuple[int,...]
    width_pixels:int
    height_pixels:int
    not_floor_count:int
    unsegmented_floor_count:int
    wall_count:int
    public_valetudo_pixel_rule_only:bool=True
    true_native_3i_room_correspondence_verified:bool=False
    actual_stock_v8_raster_semantics_verified:bool=False
    native_map_identity_verified:bool=False
    stock_v8_arrange_room_verified:bool=False
    firmware_map_write_authorized:bool=False


def inspect(inflated:bytes,
            block_index:upload_index.PrivateInventory)->PrivateRasterEvidence:
    upload_index.public_summary(block_index)
    need(type(inflated) is bytes and
         len(inflated)==block_index.prefix.decoded_length and
         hashlib.sha256(inflated).hexdigest()==
             block_index.inflated_source_sha256,
         "Stale or unknown captured 3i image source")
    names=named.inspect(inflated,block_index)
    named.public_summary(names)
    blocks=[b for b in block_index.candidate_blocks
            if b.block_type=="MAP_IMAGE"]
    need(len(blocks)==1,"No unique uploaded 3i image block")
    image=blocks[0]
    width=block_index.prefix.image_frame.width_pixels
    height=block_index.prefix.image_frame.height_pixels
    count=width*height
    need(0<count<=MAX_RASTER_PIXELS and
         image.length==40+count and
         image.offset+image.length<=len(inflated),
         "Image raster is missing or exceeds bounded analysis")
    blob=inflated[image.offset:image.offset+image.length]
    need(hashlib.sha256(blob).hexdigest()==image.sha256 and
         image.sha256==block_index.prefix.image_block_sha256,
         "Image bytes disagree with the independent 3i source index")
    raw=blob[40:]
    accum={}
    not_floor=unsegmented=walls=0
    known=frozenset(names.candidate_segment_ids)
    for position,pixel in enumerate(raw):
        if pixel==0:
            not_floor+=1
            continue
        if pixel==1:
            unsegmented+=1
            continue
        if pixel==255:
            walls+=1
            continue
        segment_id=pixel-50 if pixel>=60 else pixel
        active=1 if pixel>=60 else 0
        column=position%width
        row=height-1-position//width
        current=accum.get(segment_id)
        if current is None:
            accum[segment_id]=[
                1,active,column,row,column,row,
            ]
        else:
            current[0]+=1
            current[1]+=active
            current[2]=min(current[2],column)
            current[3]=min(current[3],row)
            current[4]=max(current[4],column)
            current[5]=max(current[5],row)
    result=tuple(
        PrivateSegmentRaster(seg,v[0],v[1],tuple(v[2:]),seg in known)
        for seg,v in sorted(accum.items())
    )
    need(sum(record.pixel_count for record in result)+
         not_floor+unsegmented+walls==count,
         "3i image pixel accounting is incomplete")
    return PrivateRasterEvidence(
        block_index.inflated_source_sha256,image.sha256,result,
        tuple(sorted(known)),width,height,not_floor,unsegmented,walls)


def public_summary(value:PrivateRasterEvidence)->dict:
    need(type(value) is PrivateRasterEvidence and
         value.public_valetudo_pixel_rule_only is True and
         value.true_native_3i_room_correspondence_verified is False and
         value.actual_stock_v8_raster_semantics_verified is False and
         value.native_map_identity_verified is False and
         value.stock_v8_arrange_room_verified is False and
         value.firmware_map_write_authorized is False and
         type(value.source_inflated_sha256) is str and
         type(value.source_image_block_sha256) is str and
         all(upload_index.upload.image.SHA256.fullmatch(x) is not None
             for x in (value.source_inflated_sha256,
                       value.source_image_block_sha256)) and
         type(value.segment_records) is tuple and
         type(value.name_table_segment_ids) is tuple and
         0<len(value.name_table_segment_ids)<=255 and
         tuple(sorted(set(value.name_table_segment_ids)))==
             value.name_table_segment_ids and
         all(type(x) is int and 0<=x<=255
             for x in value.name_table_segment_ids) and
         type(value.width_pixels) is int and
         type(value.height_pixels) is int and
         2<=value.width_pixels<=16384 and
         2<=value.height_pixels<=16384 and
         0<value.width_pixels*value.height_pixels<=MAX_RASTER_PIXELS and
         all(type(x) is int and x>=0
             for x in (value.not_floor_count,
                       value.unsegmented_floor_count,value.wall_count)) and
         all(type(record) is PrivateSegmentRaster and
             type(record.segment_id) is int and
             2<=record.segment_id<=204 and
             type(record.pixel_count) is int and
             record.pixel_count>0 and
             type(record.active_pixel_count) is int and
             0<=record.active_pixel_count<=record.pixel_count and
             type(record.image_bbox) is tuple and
             len(record.image_bbox)==4 and
             all(type(coord) is int for coord in record.image_bbox) and
             0<=record.image_bbox[0]<=record.image_bbox[2]<
                 value.width_pixels and
             0<=record.image_bbox[1]<=record.image_bbox[3]<
                 value.height_pixels and
             type(record.present_in_name_table) is bool and
             record.present_in_name_table==
                 (record.segment_id in value.name_table_segment_ids)
             for record in value.segment_records) and
         tuple(sorted({r.segment_id for r in value.segment_records}))==
             tuple(r.segment_id for r in value.segment_records) and
         sum(record.pixel_count for record in value.segment_records)+
             value.not_floor_count+value.unsegmented_floor_count+
             value.wall_count==value.width_pixels*value.height_pixels,
         "Malformed restored 3i raster evidence or unauthorized map state")
    named_raster_ids={r.segment_id for r in value.segment_records}
    name_ids=set(value.name_table_segment_ids)
    return {
        "format":"viomi-3irobotix-segment-raster-reference-v1",
        "pixel_count":value.width_pixels*value.height_pixels,
        "raster_segment_count":len(value.segment_records),
        "segment_name_table_count":len(name_ids),
        "raster_segments_with_name_record_count":
            len(named_raster_ids & name_ids),
        "raster_segments_without_name_record_count":
            len(named_raster_ids-name_ids),
        "name_records_without_raster_pixels_count":
            len(name_ids-named_raster_ids),
        "active_flagged_segment_pixel_count":
            sum(r.active_pixel_count for r in value.segment_records),
        "source_valetudo_pixel_interpretation_only":True,
        "stock_v8_room_raster_semantics_verified":False,
        "native_mrpt_room_identity_verified":False,
        "stock_v8_arrange_room_verified":False,
        "private_source_ids_pixels_and_bboxes_omitted":True,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

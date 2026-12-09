#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Inert reference transform for the *Valetudo* Viomi/3iRobotix map frame.

The pinned public Valetudo ThreeIRobotixMapParser converts points in its
OWN map's rendered coordinate units to vendor-style metric pairs using:
  x = screen_x / 100 - ((map_width / 2) * pixel_size) / 100
  y = (map_height * pixel_size - screen_y) / 100
      - ((map_width / 2) * pixel_size) / 100

Notice: the VERTICAL expression also subtracts the HORIZONTAL half-width.
Do not 'correct' it to half-height; it is part of the observed source.
This is ONLY an independently testable reference implementation, NOT a
Viomi V8 3.5.3_0017 or MRPT coordinate contract. The 3i uploaded-map
uniqueMapId has not been proven equal to native customer map ID.

Inputs are a complete snapshot-bound 3i frame and coordinates already in
Valetudo's map coordinate system, NOT screenshot pixels / MRPT grid cells.
No command serialization, firmware execution, filesystem or network access.
Return values are PRIVATE geometry and must not enter public logs or web UI.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import re
import struct

SHA256=re.compile(r"[0-9a-f]{64}\Z")
SCALE=100.0
MAX_DIMENSION=16384
MAX_PIXEL_SIZE=10000
MAX_BLOCK_BYTES=32*1024*1024


class UnqualifiedThreeIRobotixFrame(ValueError):
    """Unverified 3i image shape or stale source snapshot."""


def need(condition,message):
    if not condition:
        raise UnqualifiedThreeIRobotixFrame(message)


@dataclass(frozen=True,slots=True)
class ImageFrame:
    width_pixels:int
    height_pixels:int
    pixel_size:int
    source_image_sha256:str
    observed_vendor_map_id:int


@dataclass(frozen=True,slots=True)
class PrivateReferenceLine:
    # Private 3i image-space and output metric coordinates.
    image_source_sha256:str
    image_points:tuple[tuple[float,float],tuple[float,float]]
    reference_metric_points:tuple[tuple[float,float],tuple[float,float]]
    reference_vendor_id:int
    reference_source_only:bool=True
    native_customer_map_id_equivalence_verified:bool=False
    native_mrpt_to_3i_alignment_verified:bool=False
    stock_v8_point_arr_frame_verified:bool=False
    stock_v8_room_split_verified:bool=False
    firmware_map_write_authorized:bool=False


def _frame(frame,expected_image_sha256):
    need(type(frame) is ImageFrame and
         type(expected_image_sha256) is str and
         SHA256.fullmatch(expected_image_sha256) is not None and
         type(frame.source_image_sha256) is str and
         frame.source_image_sha256==expected_image_sha256 and
         type(frame.width_pixels) is int and
         type(frame.height_pixels) is int and
         type(frame.pixel_size) is int and
         2<=frame.width_pixels<=MAX_DIMENSION and
         2<=frame.height_pixels<=MAX_DIMENSION and
         1<=frame.pixel_size<=MAX_PIXEL_SIZE and
         type(frame.observed_vendor_map_id) is int and
         0<frame.observed_vendor_map_id<=0xffffffff,
         "Unknown complete 3i image frame / vendor ID / source SHA")
    # Keep conversions in a safely bounded finite numeric range.
    need(frame.width_pixels*frame.pixel_size<=10**7 and
         frame.height_pixels*frame.pixel_size<=10**7,
         "Implausible image dimensions or pixel size")
    return frame


def frame_from_image_block(block:bytes,*,
                           expected_block_sha256:str)->ImageFrame:
    """Read an isolated *3i image block*, NOT an uploaded/deflated map.

    This is based on the public Valetudo PARSE_IMAGE_BLOCK_HEADER layout:
    bytes 4/8/12/16 are mapId, valid, width, height; floats at 20..36
    are minX, minY, maxX, maxY, resolution; pixels follow 40-byte header.
    The `valid` integer's semantics are unproven and do not authorize any
    room edit. The image block's mapId is not proven the whole map
    uniqueMapId or native MRPT customer-map ID.
    """
    need(type(block) is bytes and
         40<=len(block)<=MAX_BLOCK_BYTES and
         type(expected_block_sha256) is str and
         SHA256.fullmatch(expected_block_sha256) is not None and
         hashlib.sha256(block).hexdigest()==expected_block_sha256,
         "Unknown/stale private 3i image block")
    _unknown,mid,valid,width,height,minx,miny,maxx,maxy,res=(
        struct.unpack_from("<5I5f",block,0))
    need(0<mid<=0xffffffff and
         2<=width<=MAX_DIMENSION and 2<=height<=MAX_DIMENSION and
         width*height<=MAX_BLOCK_BYTES-40 and
         len(block)==40+width*height and
         all(math.isfinite(x) for x in
             (minx,miny,maxx,maxy,res)) and
         minx<=maxx and miny<=maxy and
         res>0,
         "Unsupported 3i image block dimensions/header")
    # Match the public JS Math.round(positive resolution * 100).
    pixel_size=math.floor(res*SCALE+0.5)
    result=ImageFrame(width,height,pixel_size,expected_block_sha256,mid)
    _frame(result,expected_block_sha256)
    return result


def _image_point(frame,point):
    need(type(point) is tuple and len(point)==2 and
         all(type(x) in (float,int) and math.isfinite(x) for x in point),
         "Unknown 3i-image position")
    x,y=float(point[0]),float(point[1])
    need(0<=x<frame.width_pixels*frame.pixel_size and
         0<=y<frame.height_pixels*frame.pixel_size,
         "3i image point outside its own verified frame")
    return x,y


def reference_metric(frame:ImageFrame,
                     point:tuple[float,float],*,
                     expected_image_sha256:str)->tuple[float,float]:
    """Valetudo reference math only; NOT verified stock V8 pointArr."""
    _frame(frame,expected_image_sha256)
    x,y=_image_point(frame,point)
    horizontal_center=(frame.width_pixels/2)*frame.pixel_size
    vertical_height=frame.height_pixels*frame.pixel_size
    return ((x-horizontal_center)/SCALE,
            (vertical_height-y-horizontal_center)/SCALE)


def reference_image(frame:ImageFrame,
                    reference_pair:tuple[float,float],*,
                    expected_image_sha256:str)->tuple[float,float]:
    """Inverse of the public reference transform, for consistency tests."""
    _frame(frame,expected_image_sha256)
    need(type(reference_pair) is tuple and len(reference_pair)==2 and
         all(type(x) in (float,int) and math.isfinite(x) for x in reference_pair),
         "Unknown 3i metric reference point")
    x,y=reference_pair
    horizontal_center=(frame.width_pixels/2)*frame.pixel_size
    image=(x*SCALE+horizontal_center,
           frame.height_pixels*frame.pixel_size-y*SCALE-horizontal_center)
    _image_point(frame,image)
    return (float(image[0]),float(image[1]))


def private_line(frame:ImageFrame,first:tuple[float,float],
                 second:tuple[float,float],*,
                 expected_image_sha256:str)->PrivateReferenceLine:
    _frame(frame,expected_image_sha256)
    a=_image_point(frame,first)
    b=_image_point(frame,second)
    need(math.dist(a,b)>=2*frame.pixel_size,
         "Reference line too short")
    metric=(reference_metric(frame,a,
                             expected_image_sha256=expected_image_sha256),
            reference_metric(frame,b,
                             expected_image_sha256=expected_image_sha256))
    return PrivateReferenceLine(
        expected_image_sha256,(a,b),metric,frame.observed_vendor_map_id)


def public_summary(line:PrivateReferenceLine)->dict:
    need(type(line) is PrivateReferenceLine and
         line.firmware_map_write_authorized is False and
         line.reference_source_only is True and
         line.native_customer_map_id_equivalence_verified is False and
         line.native_mrpt_to_3i_alignment_verified is False and
         line.stock_v8_point_arr_frame_verified is False and
         line.stock_v8_room_split_verified is False,
         "Unexpected authority in a source-only 3i reference line")
    return {
        "format":"viomi-3irobotix-valetudo-frame-reference-v1",
        "reference_transform_derived_from_public_valetudo":True,
        "original_3i_snapshot_bound":True,
        "reference_vendor_map_id_equivalence_verified":False,
        "mrpt_to_uploaded_3i_alignment_verified":False,
        "stock_v8_point_arr_frame_verified":False,
        "stock_v8_room_split_verified":False,
        "private_source_id_and_geometry_omitted":True,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

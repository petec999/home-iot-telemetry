#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""PRIVATE inert cut simulation on a source-verified 3i raster segment.

A proposed line is expressed ONLY in integer cells of the *same* captured
3i uploaded-map image. This is not a HA screen/crop, MRPT cell/POSE,
Valetudo metric pointArr value, or stock V8 robot command.

Use the independently SHA-checked 3i block index, segment-name table
and candidate 4-connected raster topology. An input segment must have
one original component and a name-table entry under the public Valetudo
pixel classification; both cut endpoints must be outside its occupied
mask. A Bresenham cut must cross at least 5 occupied source cells and
leave exactly two sufficiently large components under BOTH 4-neighbor
and 8-neighbor connectivity with matching retained component sizes.

This only establishes a conservative DISPLAY-SPACE simulation: true V8
room geometry, map/frame ID equivalence, actual room boundary, firmware
split/merge behavior and persistence remain UNVERIFIED.

No files, network, Home Assistant, robot, shell or RPC calls are possible.
All line coordinates, IDs, shapes, pixels, hashes are kept PRIVATE.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import math

import threeirobotix_segment_topology as topology
import threeirobotix_upload_inventory as inventory

MIN_CUT_PIXELS=5
MIN_REGION_PIXELS=8
MIN_RETAINED_RATIO=0.10
MAX_CUT_STEPS=32768
MAX_PIECES=3


class UnqualifiedCut(ValueError):
    """The candidate 3i display-space cut does not form two safe regions."""


def need(ok,message):
    if not ok:
        raise UnqualifiedCut(message)


def _pixel_point(point,width,height):
    need(type(point) is tuple and len(point)==2 and
         all(type(x) is int for x in point) and
         0<=point[0]<width and 0<=point[1]<height,
         "Cut endpoint is not an image-cell coordinate")
    return point


def _line(a,b):
    """Integer Bresenham pixels, row/column coordinates (x,y)."""
    x,y=a
    x2,y2=b
    dx=abs(x2-x)
    dy=-abs(y2-y)
    sx=1 if x<x2 else -1
    sy=1 if y<y2 else -1
    error=dx+dy
    result=[]
    while True:
        need(len(result)<MAX_CUT_STEPS,
             "Rasterized display cut would be too long")
        result.append((x,y))
        if x==x2 and y==y2:
            return tuple(result)
        doubled=2*error
        if doubled>=dy:
            error+=dy
            x+=sx
        if doubled<=dx:
            error+=dx
            y+=sy


def _pieces(mask:bytearray,width:int,height:int,*,eight:bool)->tuple[int,...]:
    """Flood-fill 4/8 candidate component sizes without exporting geometry."""
    remaining=bytearray(mask)
    sizes=[]
    for start,is_segment in enumerate(remaining):
        if not is_segment:
            continue
        need(len(sizes)<MAX_PIECES,
             "Candidate cut creates more than two region components")
        remaining[start]=0
        queue=deque((start,))
        size=0
        while queue:
            cell=queue.popleft()
            row,col=divmod(cell,width)
            size+=1
            for y in range(max(0,row-1),min(height-1,row+1)+1):
                for x in range(max(0,col-1),min(width-1,col+1)+1):
                    if (y==row and x==col) or (
                            not eight and abs(y-row)+abs(x-col)!=1):
                        continue
                    idx=y*width+x
                    if remaining[idx]:
                        remaining[idx]=0
                        queue.append(idx)
        sizes.append(size)
    return tuple(sorted(sizes))


@dataclass(frozen=True,slots=True)
class PrivateCutSimulation:
    topology_source:topology.PrivateTopology
    candidate_segment_id:int
    image_line_cells:tuple[tuple[int,int],...]
    original_candidate_cells:int
    removed_candidate_cells:int
    retained_four_neighbor_regions:tuple[int,int]
    retained_eight_neighbor_regions:tuple[int,int]
    original_single_component_qualified:bool=True
    endpoints_outside_candidate_mask:bool=True
    source_reference_only:bool=True
    stock_v8_native_room_split_verified:bool=False
    actual_vendor_point_arr_frame_verified:bool=False
    native_customer_vendor_map_identity_verified:bool=False
    firmware_map_write_authorized:bool=False


def simulate(inflated:bytes,
             source_index:inventory.PrivateInventory,
             candidate_segment_id:int,
             image_start:tuple[int,int],
             image_end:tuple[int,int])->PrivateCutSimulation:
    need(type(candidate_segment_id) is int and
         2<=candidate_segment_id<=204,
         "Unknown integer candidate 3i segment")
    status=topology.inspect(inflated,source_index)
    topology.public_summary(status)
    data=status.raster_evidence
    need(candidate_segment_id in data.name_table_segment_ids,
         "Unlisted 3i candidate room is not eligible even for simulation")
    matches=[c for c in status.components
             if c.candidate_segment_id==candidate_segment_id]
    need(len(matches)==1,"Input segment is already disconnected or absent")
    width,height=data.width_pixels,data.height_pixels
    a=_pixel_point(image_start,width,height)
    b=_pixel_point(image_end,width,height)
    need(a!=b,"Zero-length candidate cut")
    blocks=[block for block in source_index.candidate_blocks
            if block.block_type=="MAP_IMAGE"]
    need(len(blocks)==1,"Missing verified image source")
    block=blocks[0]
    image_bytes=inflated[block.offset:block.offset+block.length]
    need(hashlib.sha256(image_bytes).hexdigest()==
         status.source_image_block_sha256 and
         len(image_bytes)==40+width*height,
         "Image source changed before cut simulation")
    raw=image_bytes[40:]
    mask=bytearray(
        topology._segment(pixel)==candidate_segment_id for pixel in raw)
    original=sum(mask)
    need(original==matches[0].cell_count and
         original>=2*MIN_REGION_PIXELS+MIN_CUT_PIXELS,
         "Source segment too small for a reliable display-space cut")
    need(not mask[a[1]*width+a[0]] and
         not mask[b[1]*width+b[0]],
         "A diagnostic cut must start and finish outside the room")
    line=_line(a,b)
    cut=0
    for x,y in line:
        idx=y*width+x
        if mask[idx]:
            mask[idx]=0
            cut+=1
    need(cut>=MIN_CUT_PIXELS,
         "Cut does not cross enough candidate room pixels")
    four=_pieces(mask,width,height,eight=False)
    eight=_pieces(mask,width,height,eight=True)
    threshold=max(MIN_REGION_PIXELS,math.ceil(original*MIN_RETAINED_RATIO))
    need(len(four)==len(eight)==2 and
         four==eight and
         sum(four)+cut==original and
         min(four)>=threshold,
         "Cut does not yield two independent nontrivial source regions")
    return PrivateCutSimulation(
        status,candidate_segment_id,line,original,cut,four,eight)


def public_summary(value:PrivateCutSimulation)->dict:
    need(type(value) is PrivateCutSimulation and
         value.original_single_component_qualified is True and
         value.endpoints_outside_candidate_mask is True and
         value.source_reference_only is True and
         value.stock_v8_native_room_split_verified is False and
         value.actual_vendor_point_arr_frame_verified is False and
         value.native_customer_vendor_map_identity_verified is False and
         value.firmware_map_write_authorized is False and
         type(value.topology_source) is topology.PrivateTopology and
         type(value.candidate_segment_id) is int and
         type(value.image_line_cells) is tuple and
         MIN_CUT_PIXELS<=len(value.image_line_cells)<=MAX_CUT_STEPS and
         all(type(p) is tuple and len(p)==2 and
             all(type(n) is int for n in p)
             for p in value.image_line_cells) and
         type(value.original_candidate_cells) is int and
         type(value.removed_candidate_cells) is int and
         value.removed_candidate_cells>=MIN_CUT_PIXELS and
         type(value.retained_four_neighbor_regions) is tuple and
         type(value.retained_eight_neighbor_regions) is tuple and
         len(value.retained_four_neighbor_regions)==2 and
         value.retained_four_neighbor_regions==
             value.retained_eight_neighbor_regions and
         all(type(n) is int and n>0
             for n in value.retained_four_neighbor_regions) and
         sum(value.retained_four_neighbor_regions)+
             value.removed_candidate_cells==value.original_candidate_cells and
         min(value.retained_four_neighbor_regions)>=max(
             MIN_REGION_PIXELS,
             math.ceil(value.original_candidate_cells*MIN_RETAINED_RATIO)),
         "Malformed restored cut simulation or unauthorized device state")
    topology.public_summary(value.topology_source)
    source_counts={
        c.candidate_segment_id:c.cell_count
        for c in value.topology_source.components
        if c.candidate_segment_id==value.candidate_segment_id}
    need(value.candidate_segment_id in
             value.topology_source.raster_evidence.name_table_segment_ids and
         source_counts.get(value.candidate_segment_id)==
             value.original_candidate_cells and
         value.image_line_cells==_line(
             value.image_line_cells[0],value.image_line_cells[-1]) and
         all(0<=p[0]<value.topology_source.raster_evidence.width_pixels and
             0<=p[1]<value.topology_source.raster_evidence.height_pixels
             for p in value.image_line_cells),
         "Candidate line/source topology inconsistency")
    return {
        "format":"viomi-3irobotix-display-cut-connectivity-v1",
        "source_segment_was_four_connected":True,
        "cut_crosses_candidate_room_and_endpoints_outside":True,
        "two_retained_regions_under_four_and_eight_neighbors":True,
        "minimum_retained_region_check_passed":True,
        "actual_vendor_point_arr_frame_verified":False,
        "stock_v8_room_split_verified":False,
        "native_map_identity_verified":False,
        "private_room_line_pixels_and_map_identity_omitted":True,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

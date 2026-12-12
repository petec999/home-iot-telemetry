#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded OFFLINE 4-connected topology of a source-verified 3i raster.

Starts from the existing SHA-bound upload inventory and independently checked
segment-name/raster records, then counts connected pixel components under
the public Valetudo 3iRobotix label rule. Active and inactive render flags
for the SAME candidate segment ID belong to one candidate mask.

Only aggregate fragmentation diagnostics are public: no names, room IDs,
pixels, component bounding boxes, map dimensions or private hashes.
Connected islands are not evidence of physical wall/door connectivity, a
specific native MRPT CCleanRoom, a split cut, or authorized firmware edits.

This is completely inert and has no filesystem, network or robot API.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib

import threeirobotix_segment_raster as raster
import threeirobotix_upload_inventory as index

MAX_COMPONENTS=8192
MAX_QUEUE_CELLS=raster.MAX_RASTER_PIXELS


class UnqualifiedTopology(ValueError):
    """The candidate 3i segment raster topology cannot be established."""


def need(ok,message):
    if not ok:
        raise UnqualifiedTopology(message)


def _segment(pixel:int):
    # Exactly the same static public Valetudo convention as the raster audit.
    if pixel in (0,1,255):
        return None
    return pixel-50 if pixel>=60 else pixel


@dataclass(frozen=True,slots=True)
class PrivateComponent:
    candidate_segment_id:int
    cell_count:int
    # Inclusive, source-image pixel indices; PRIVATE, not a native frame.
    bbox:tuple[int,int,int,int]


@dataclass(frozen=True,slots=True)
class PrivateTopology:
    source_inflated_sha256:str
    source_image_block_sha256:str
    raster_evidence:raster.PrivateRasterEvidence
    components:tuple[PrivateComponent,...]
    four_neighbor_connectivity_only:bool=True
    actual_stock_v8_room_topology_verified:bool=False
    actual_native_mrpt_correspondence_verified:bool=False
    stock_v8_arrange_room_verified:bool=False
    firmware_map_write_authorized:bool=False


def inspect(inflated:bytes,
            block_index:index.PrivateInventory)->PrivateTopology:
    data=raster.inspect(inflated,block_index)
    raster.public_summary(data)
    blocks=[b for b in block_index.candidate_blocks
            if b.block_type=="MAP_IMAGE"]
    need(len(blocks)==1,"No unique qualified 3i image block")
    block=blocks[0]
    need(type(inflated) is bytes and
         hashlib.sha256(inflated).hexdigest()==data.source_inflated_sha256 and
         hashlib.sha256(inflated[block.offset:block.offset+block.length]
                        ).hexdigest()==data.source_image_block_sha256,
         "Stale image bytes in raster topology")
    width,height=data.width_pixels,data.height_pixels
    raw=inflated[block.offset+40:block.offset+block.length]
    count=width*height
    need(len(raw)==count and 0<count<=raster.MAX_RASTER_PIXELS,
         "Unsupported image shape")
    seen=bytearray(count)
    components=[]
    for start,pixel in enumerate(raw):
        kind=_segment(pixel)
        if kind is None or seen[start]:
            continue
        need(len(components)<MAX_COMPONENTS,
             "Excessive isolated candidate raster islands")
        seen[start]=1
        pending=deque((start,))
        size=0
        min_x=width
        min_y=height
        max_x=max_y=0
        while pending:
            need(len(pending)<=MAX_QUEUE_CELLS,
                 "Excessive pending raster topology cells")
            cell=pending.popleft()
            row,column=divmod(cell,width)
            size+=1
            min_x=min(min_x,column)
            max_x=max(max_x,column)
            min_y=min(min_y,row)
            max_y=max(max_y,row)
            # True 4-neighbors; never wrap across row boundaries.
            neighbors=()
            if column>0:
                neighbors+=(cell-1,)
            if column+1<width:
                neighbors+=(cell+1,)
            if row>0:
                neighbors+=(cell-width,)
            if row+1<height:
                neighbors+=(cell+width,)
            for adjacent in neighbors:
                if not seen[adjacent] and _segment(raw[adjacent])==kind:
                    seen[adjacent]=1
                    pending.append(adjacent)
        components.append(
            PrivateComponent(kind,size,(min_x,min_y,max_x,max_y)))
    return PrivateTopology(
        data.source_inflated_sha256,data.source_image_block_sha256,
        data,tuple(components))


def public_summary(value:PrivateTopology)->dict:
    need(type(value) is PrivateTopology and
         value.four_neighbor_connectivity_only is True and
         value.actual_stock_v8_room_topology_verified is False and
         value.actual_native_mrpt_correspondence_verified is False and
         value.stock_v8_arrange_room_verified is False and
         value.firmware_map_write_authorized is False and
         type(value.raster_evidence) is raster.PrivateRasterEvidence and
         type(value.components) is tuple and
         len(value.components)<=MAX_COMPONENTS and
         type(value.source_inflated_sha256) is str and
         type(value.source_image_block_sha256) is str and
         value.source_inflated_sha256==
             value.raster_evidence.source_inflated_sha256 and
         value.source_image_block_sha256==
             value.raster_evidence.source_image_block_sha256,
         "Untrusted topology source or forged hardware authority")
    raster.public_summary(value.raster_evidence)
    width=value.raster_evidence.width_pixels
    height=value.raster_evidence.height_pixels
    observed={}
    counts={}
    for component in value.components:
        need(type(component) is PrivateComponent and
             type(component.candidate_segment_id) is int and
             2<=component.candidate_segment_id<=204 and
             type(component.cell_count) is int and
             component.cell_count>0 and
             type(component.bbox) is tuple and len(component.bbox)==4 and
             all(type(coord) is int for coord in component.bbox) and
             0<=component.bbox[0]<=component.bbox[2]<width and
             0<=component.bbox[1]<=component.bbox[3]<height and
             component.cell_count<=(
                 component.bbox[2]-component.bbox[0]+1)*
                 (component.bbox[3]-component.bbox[1]+1),
             "Malformed candidate component geometry")
        ident=component.candidate_segment_id
        observed[ident]=observed.get(ident,0)+component.cell_count
        counts[ident]=counts.get(ident,0)+1
    expected={r.segment_id:r.pixel_count
              for r in value.raster_evidence.segment_records}
    need(observed==expected,
         "Fragment components do not account for original segment pixels")
    return {
        "format":"viomi-3irobotix-four-neighbor-topology-v1",
        "candidate_segment_count":len(expected),
        "fragmented_candidate_segment_count":
            sum(n>1 for n in counts.values()),
        "candidate_connected_component_count":len(value.components),
        "isolated_single_pixel_component_count":
            sum(c.cell_count==1 for c in value.components),
        "all_candidate_segment_pixels_accounted_for":True,
        "public_valetudo_pixel_rule_only":True,
        "native_mrpt_room_identity_verified":False,
        "stock_v8_room_topology_verified":False,
        "stock_v8_arrange_room_verified":False,
        "private_source_ids_and_component_geometry_omitted":True,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

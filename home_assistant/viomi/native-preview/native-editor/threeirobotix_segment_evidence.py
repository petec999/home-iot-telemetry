#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Private OFFLINE 3iRobotix segment-name block structural evidence.

The pinned public Valetudo ThreeIRobotixMapParser's segment-name reader
skips a byte-length map name, four unknown bytes, then reads a U32 room
count and room records. A second published Viomi parser (PiotrMachowski)
recognizes a chain of length-prefixed map names with U32 arguments
ending at an argument <= 1, plus exactly six opaque trailing bytes.
The two exact-consumption profiles are tested independently; ambiguous
or unmatched structures are refused, not repaired or truncated.
Each record contains segmentId U8, nameLength U8,
private name bytes, one unknown byte, and eight unknown label-position
bytes. This implementation deliberately DOES NOT decode or store names
or coordinates. It only records candidate segment IDs in private memory.

A matching segment ID is not a verified native MRPT CCleanRoom ID.
Uploaded-map ID, source authenticity, current floor, and V8 RPC semantics
must be independently established before any map edit can be considered.

Inputs are a previously captured, SHA-bound, already inflated 3i stream
and a vetted candidate index. No robot, network, files, shell, HA or
side effects exist; no public report includes household names or IDs.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct

import threeirobotix_upload_inventory as inventory

MAX_SEGMENTS=255
MAX_SEGMENT_BLOCK_BYTES=256*1024
MAX_MAP_NAMES=32
PROFILE_SINGLE="valetudo_single_name_exact"
PROFILE_CHAIN="viomi_name_chain_six_byte_trailer"


class UnqualifiedSegments(ValueError):
    """Segment-name block is absent or not structurally qualified."""


def need(ok,message):
    if not ok:
        raise UnqualifiedSegments(message)


@dataclass(frozen=True,slots=True)
class PrivateSegmentEvidence:
    source_inflated_sha256:str
    source_segment_block_sha256:str
    candidate_segment_ids:tuple[int,...]
    name_bytes_discarded:bool=True
    actual_native_room_id_correspondence_verified:bool=False
    actual_native_map_identity_verified:bool=False
    stock_v8_arrange_room_verified:bool=False
    firmware_map_write_authorized:bool=False
    layout_profile:str=PROFILE_SINGLE
    map_name_record_count:int=1


def _parse_block(block:bytes,*,chain:bool)->tuple[tuple[int,...],int]:
    position=4
    name_count=0
    while True:
        need(position<len(block),"Truncated map name record")
        size=block[position]
        position+=1+size
        need(position+4<=len(block),"Truncated map name argument")
        argument=struct.unpack_from("<I",block,position)[0]
        position+=4
        name_count+=1
        if not chain or argument<=1:
            break
        need(name_count<MAX_MAP_NAMES,"Excessive map name records")
    need(position+4<=len(block),"Truncated segment count")
    count=struct.unpack_from("<I",block,position)[0]
    position+=4
    trailer=6 if chain else 0
    end=len(block)-trailer
    need(count<=MAX_SEGMENTS and position+count*11<=end,
         "Unsupported or truncated segment records")
    ids=[]
    for _ in range(count):
        need(position+2<=end,"Truncated segment record header")
        room_id=block[position]
        size=block[position+1]
        position+=2+size+9
        need(position<=end,"Truncated segment record payload")
        ids.append(room_id)
    need(position==end and len(ids)==len(set(ids)),
         "Unexpected segment trailers or duplicate candidate room IDs")
    return tuple(ids),name_count


def inspect(decoded:bytes,index:inventory.PrivateInventory
            )->PrivateSegmentEvidence:
    inventory.public_summary(index)
    need(type(decoded) is bytes and
         len(decoded)==index.prefix.decoded_length and
         hashlib.sha256(decoded).hexdigest()==index.inflated_source_sha256,
         "Stale or unknown source for 3i room-name evidence")
    matches=[b for b in index.candidate_blocks
             if b.block_type=="SEGMENT_NAMES"]
    need(len(matches)==1,"No unique uploaded 3i segment-name block")
    record=matches[0]
    need(13<=record.length<=MAX_SEGMENT_BLOCK_BYTES and
         record.offset+record.length<=len(decoded),
         "Unsupported 3i segment-name block size")
    block=decoded[record.offset:record.offset+record.length]
    need(hashlib.sha256(block).hexdigest()==record.sha256 and
         block[:4]==struct.pack("<I",index.prefix.uploaded_unique_map_id),
         "Mismatch between 3i indexed segment block and upload")
    candidates=[]
    for profile,chain in ((PROFILE_SINGLE,False),(PROFILE_CHAIN,True)):
        try:
            ids,name_count=_parse_block(block,chain=chain)
        except UnqualifiedSegments:
            continue
        candidates.append((profile,ids,name_count))
    need(len(candidates)==1,"No unique exact-consumption segment layout")
    profile,ids,name_count=candidates[0]
    return PrivateSegmentEvidence(
        index.inflated_source_sha256,record.sha256,ids,
        layout_profile=profile,map_name_record_count=name_count)



def public_summary(value:PrivateSegmentEvidence)->dict:
    need(type(value) is PrivateSegmentEvidence and
         value.name_bytes_discarded is True and
         value.actual_native_room_id_correspondence_verified is False and
         value.actual_native_map_identity_verified is False and
         value.stock_v8_arrange_room_verified is False and
         value.firmware_map_write_authorized is False and
         type(value.layout_profile) is str and
         value.layout_profile in (PROFILE_SINGLE,PROFILE_CHAIN) and
         type(value.map_name_record_count) is int and
         1<=value.map_name_record_count<=MAX_MAP_NAMES and
         (value.layout_profile!=PROFILE_SINGLE or
          value.map_name_record_count==1) and
         type(value.source_inflated_sha256) is str and
         inventory.upload.image.SHA256.fullmatch(
             value.source_inflated_sha256) is not None and
         type(value.source_segment_block_sha256) is str and
         inventory.upload.image.SHA256.fullmatch(
             value.source_segment_block_sha256) is not None and
         type(value.candidate_segment_ids) is tuple and
         len(value.candidate_segment_ids)<=MAX_SEGMENTS and
         all(type(x) is int and 0<=x<=255
             for x in value.candidate_segment_ids) and
         len(set(value.candidate_segment_ids))==
             len(value.candidate_segment_ids),
         "Malformed restored segment evidence or forged device authority")
    return {
        "format":"viomi-3irobotix-segment-name-structure-v1",
        "candidate_segment_count":len(value.candidate_segment_ids),
        "layout_profile":value.layout_profile,
        "map_name_record_count":value.map_name_record_count,
        "private_room_names_and_ids_omitted":True,
        "native_mrpt_room_id_correspondence_verified":False,
        "native_map_identity_verified":False,
        "stock_v8_arrange_room_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

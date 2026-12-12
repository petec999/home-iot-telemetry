#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded OFFLINE structural inventory of a SAVED 3iRobotix upload.

The pinned public Valetudo 3iRobotix BUILD_BLOCK_INDEX() locates all
occurrences of the map's 4-byte uniqueMapId, assigning detected blocks in
ascending flag order. This analysis reconstructs only that candidate block
index and checks it against the separately validated status/image prefix.

If uniqueMapId appears accidentally inside a block, the index is ambiguous
and the scan REFUSES. For PATH blocks we also verify the published
12+9*pathLength size. All other block contents remain uninterpreted.

The 16-bit flags, repeated IDs and verified lengths provide structural
evidence ONLY, never native-map ID equality, room geometry, coordinate
registration or a valid stock V8 arrange_room command.

No network, files, shell, Home Assistant or robot operations are possible.
All hashes and exact block offsets remain private and must not be logged.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct

import threeirobotix_upload_probe as upload

MAX_BLOCKS=16
# Corresponds to public 3iRobotix TYPE_FLAGS in the 16-bit PARSE_FLAGS().
TYPES={
    0x0001:"ROBOT_STATUS", 0x0002:"MAP_IMAGE", 0x0004:"PATH",
    0x0008:"CHARGER_LOCATION", 0x0010:"VIRTUAL_RESTRICTIONS",
    0x0020:"ACTIVE_ZONES", 0x0040:"GO_TO_TARGET",
    0x0080:"ROBOT_POSITION", 0x0100:"UNKNOWN_1",
    0x0200:"UNKNOWN_2", 0x0400:"UNKNOWN_3",
    0x0800:"UNKNOWN_4", 0x1000:"SEGMENT_NAMES",
    0x2000:"TBD_CLEANING_ROOM", 0x4000:"TBD_ROOM_CHAIN",
    0x8000:"TBD_PATROL_LOCATION",
}


class UnqualifiedIndex(ValueError):
    """The repeated-ID block index is malformed or ambiguous."""


def need(ok,message):
    if not ok:
        raise UnqualifiedIndex(message)


@dataclass(frozen=True,slots=True)
class PrivateBlock:
    block_type:str
    offset:int
    length:int
    sha256:str
    interpreted_header:bool=False


@dataclass(frozen=True,slots=True)
class PrivateInventory:
    prefix:upload.PrivateUpload
    candidate_blocks:tuple[PrivateBlock,...]
    inflated_source_sha256:str
    type_flags_consistent:bool=True
    exact_repeated_id_delimiters:bool=True
    known_path_size_consistent:bool=True
    full_uploaded_map_qualified:bool=False
    actual_native_map_identity_verified:bool=False
    stock_v8_rpc_frame_verified:bool=False
    firmware_map_write_authorized:bool=False


def inventory(decoded:bytes,*,expected_inflated_sha256:str,
              compressed_source_sha256:str)->PrivateInventory:
    prefix=upload.inspect_decompressed(
        decoded,expected_inflated_sha256=expected_inflated_sha256,
        compressed_source_sha256=compressed_source_sha256)
    declared=tuple(label for flag,label in TYPES.items()
                   if prefix.map_flags & flag)
    need(2<=len(declared)<=MAX_BLOCKS and
         declared[:2]==("ROBOT_STATUS","MAP_IMAGE"),
         "Unsupported 3i flag/block sequence")
    marker=struct.pack("<I",prefix.uploaded_unique_map_id)
    offsets=[]
    pos=4
    while True:
        site=decoded.find(marker,pos)
        if site<0:
            break
        offsets.append(site)
        need(len(offsets)<=MAX_BLOCKS,
             "Unexpected repeated 3i ID inside a block")
        pos=site+4
    need(len(offsets)==len(declared) and offsets[0]==4 and
         offsets[1]==4+prefix.status_block_span_bytes,
         "Ambiguous repeated 3i ID delimiters or block flags")
    stops=offsets[1:]+[len(decoded)]
    need(offsets[1]-offsets[0]==prefix.status_block_span_bytes and
         stops[1]-offsets[1]==prefix.image_block_length,
         "First image block conflicts with flag-order index")
    blocks=[]
    for kind,start,stop in zip(declared,offsets,stops):
        length=stop-start
        need(length>=4 and start+4<=len(decoded) and
             decoded[start:start+4]==marker,
             "Invalid or empty 3i indexed block")
        inspected=kind in ("ROBOT_STATUS","MAP_IMAGE")
        if kind=="PATH":
            need(length>=12,"Truncated 3i path header")
            count=struct.unpack_from("<I",decoded,start+8)[0]
            need(count<=upload.MAX_DECOMPRESSED_BYTES//9 and
                 length==12+9*count,
                 "3i path block conflicts with advertised record count")
            inspected=True
        blocks.append(PrivateBlock(
            kind,start,length,hashlib.sha256(decoded[start:stop]).hexdigest(),
            inspected))
    need(blocks[1].sha256==prefix.image_block_sha256,
         "Indexed image SHA mismatches isolated image block")
    return PrivateInventory(
        prefix,tuple(blocks),expected_inflated_sha256)


def public_summary(value:PrivateInventory)->dict:
    need(type(value) is PrivateInventory and
         value.type_flags_consistent is True and
         value.exact_repeated_id_delimiters is True and
         value.known_path_size_consistent is True and
         value.full_uploaded_map_qualified is False and
         value.actual_native_map_identity_verified is False and
         value.stock_v8_rpc_frame_verified is False and
         value.firmware_map_write_authorized is False and
         type(value.prefix) is upload.PrivateUpload and
         type(value.candidate_blocks) is tuple and
         2<=len(value.candidate_blocks)<=MAX_BLOCKS and
         all(type(b) is PrivateBlock for b in value.candidate_blocks) and
         tuple(b.block_type for b in value.candidate_blocks)==
             tuple(name for flag,name in TYPES.items()
                   if value.prefix.map_flags & flag) and
         all(b.block_type in TYPES.values() and
             type(b.offset) is int and b.offset>=4 and
             type(b.length) is int and b.length>=4 and
             type(b.sha256) is str and
             upload.image.SHA256.fullmatch(b.sha256) is not None
             for b in value.candidate_blocks) and
         value.candidate_blocks[0].offset==4 and
         value.candidate_blocks[0].length==value.prefix.status_block_span_bytes and
         value.candidate_blocks[1].offset==
             4+value.prefix.status_block_span_bytes and
         value.candidate_blocks[1].length==value.prefix.image_block_length and
         all(a.offset+a.length==b.offset for a,b in
             zip(value.candidate_blocks,value.candidate_blocks[1:])) and
         value.candidate_blocks[-1].offset+
             value.candidate_blocks[-1].length==value.prefix.decoded_length and
         type(value.inflated_source_sha256) is str and
         value.inflated_source_sha256==value.prefix.inflated_source_sha256 and
         value.candidate_blocks[1].sha256==value.prefix.image_block_sha256 and
         len(value.candidate_blocks)==value.prefix.map_flags.bit_count(),
         "Invalid restored 3i inventory or unqualified write authority")
    upload.public_summary(value.prefix)
    return {
        "format":"viomi-3irobotix-candidate-block-inventory-v1",
        "declared_block_count":len(value.candidate_blocks),
        "repeated_ids_correspond_to_declared_flags":True,
        "image_block_sha_matches_prefix":True,
        "path_header_length_checked_if_present":True,
        "other_blocks_remain_uninterpreted":True,
        "no_full_map_or_room_grammar_proof":True,
        "actual_native_map_identity_verified":False,
        "stock_v8_rpc_frame_verified":False,
        "private_map_ids_sha_and_geometry_omitted":True,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

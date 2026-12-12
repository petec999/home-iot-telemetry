#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Byte-exact OFFLINE CAreaGeneration v1 container codec for stock Viomi 0017.

This native section is structurally important to room definitions:
fields, anchor, three pose collections, candidate doors, two integer arrays,
and packed 5-byte cell records. It is parsed with an independently SHA-pinned
MRPT reader; all nested item bytes are preserved and re-framed exactly.

This tool does not know the vendor's semantic meaning of the packed flags,
internal room IDs or adjacency. It is NOT a native room writer/robot uploader.
Never publish private areas, poses or grid coordinates in public CI logs.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct

MAX_GROUP_ITEMS=10000
MAX_INTEGER_ITEMS=2_000_000
MAX_PACKED_ITEMS=200_000
MAX_SECTION=8*1024*1024


class InvalidArea(ValueError):
    pass


def need(ok,why):
    if not ok:
        raise InvalidArea(why)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True,slots=True)
class Area:
    # Field semantics are unknown; preserve all 32-bit words bit-for-bit.
    two_fields_raw: bytes
    anchor_pose: bytes
    pose_groups: tuple[tuple[bytes,...],tuple[bytes,...],tuple[bytes,...]]
    doors: tuple[bytes,...]
    integer_blocks: tuple[bytes,bytes]
    packed_cells: bytes
    # Deliberately no editable "room_id" or "split" property: not qualified.


def _array(r, function, max_count):
    n=r.u32()
    need(0<=n<=max_count and n<=len(r.data)-r.pos,
         "Excessive native area item count")
    items=[]
    for _ in range(n):
        start=r.pos
        function(r)
        items.append(r.data[start:r.pos])
    return tuple(items)


def _raw_array(r,item_size,max_count):
    n=r.u32()
    need(0<=n<=max_count and n*item_size<=len(r.data)-r.pos,
         "Excessive native area raw count")
    return r.take(n*item_size)


def read_from_reader(r,mrpt):
    """Read one bounded native area from upstream's currently positioned Reader."""
    start=r.pos
    r.header("CAreaGeneration",(1,))
    raw=r.take(8)
    anchor_start=r.pos
    mrpt.pose(r)
    anchor=r.data[anchor_start:r.pos]
    groups=tuple(_array(r,mrpt.pose,MAX_GROUP_ITEMS) for _ in range(3))
    doors=_array(r,mrpt.candidate_door,MAX_GROUP_ITEMS)
    ints=(_raw_array(r,4,MAX_INTEGER_ITEMS),_raw_array(r,4,MAX_INTEGER_ITEMS))
    packed=_raw_array(r,5,MAX_PACKED_ITEMS)
    r.end()
    need(r.pos-start<=MAX_SECTION,"Native area exceeds size limit")
    need(len(groups)==3 and type(packed) is bytes,"Unrecognized native area shape")
    return Area(raw,anchor,groups,doors,ints,packed)


def decode(raw: bytes,mrpt):
    need(type(raw) is bytes and 0<len(raw)<=MAX_SECTION,
         "Unrecognized native area bytes")
    r=mrpt.Reader(raw)
    area=read_from_reader(r,mrpt)
    r.finish()
    # Independently validate the original complete object using the existing
    # upstream reference decoder. No invented vendor semantics.
    reference=mrpt.Reader(raw)
    parsed=mrpt.area(reference,include_cells=True)
    reference.finish()
    need(parsed["packed_cells"]["sha256"]==sha(area.packed_cells) and
         parsed["packed_cells"]["count"]==len(area.packed_cells)//5 and
         len(parsed["doors"])==len(area.doors) and
         [len(v) for v in parsed["pose_lists"]]==[len(v) for v in area.pose_groups],
         "Native area decoders disagreed")
    return area


def _header(class_name: str, version: int, payload: bytes):
    b=class_name.encode("ascii")
    need(0<len(b)<128 and type(version) is int and 0<=version<=255,
         "Invalid native MRPT object header")
    return bytes([0x80+len(b)])+b+bytes([version])+payload+b"\x88"


def _counted(values,limit):
    need(type(values) is tuple and len(values)<=limit and
         all(type(x) is bytes and len(x)<=MAX_SECTION for x in values),
         "Unknown native area child collection")
    return struct.pack("<I",len(values))+b"".join(values)


def _block(raw,item_size,limit):
    need(type(raw) is bytes and len(raw)%item_size==0 and
         len(raw)//item_size<=limit,"Unrecognized native packed array")
    return struct.pack("<I",len(raw)//item_size)+raw


def encode(area: Area):
    need(type(area) is Area and
         type(area.two_fields_raw) is bytes and len(area.two_fields_raw)==8 and
         type(area.anchor_pose) is bytes and 0<len(area.anchor_pose)<=200 and
         type(area.pose_groups) is tuple and len(area.pose_groups)==3 and
         type(area.doors) is tuple and
         type(area.integer_blocks) is tuple and len(area.integer_blocks)==2,
         "Unsupported area record representation")
    payload=area.two_fields_raw+area.anchor_pose
    payload+=b"".join(_counted(group,MAX_GROUP_ITEMS) for group in area.pose_groups)
    payload+=_counted(area.doors,MAX_GROUP_ITEMS)
    payload+=_block(area.integer_blocks[0],4,MAX_INTEGER_ITEMS)
    payload+=_block(area.integer_blocks[1],4,MAX_INTEGER_ITEMS)
    payload+=_block(area.packed_cells,5,MAX_PACKED_ITEMS)
    value=_header("CAreaGeneration",1,payload)
    need(len(value)<=MAX_SECTION,"Encoded area exceeds bound")
    return value


def verified_roundtrip(raw: bytes,mrpt):
    area=decode(raw,mrpt)
    candidate=encode(area)
    need(candidate==raw,"Native area is not losslessly serializable")
    need(decode(candidate,mrpt)==area,"Re-decoded native area differs")
    return area


def diagnostic_summary(raw:bytes,mrpt):
    a=verified_roundtrip(raw,mrpt)
    return {
        "format":"viomi-native-area-structural-v1",
        "source_sha256":sha(raw),
        "area_codec_byte_exact":True,
        "anchor_encoded":bool(a.anchor_pose),
        "pose_group_counts":[len(g) for g in a.pose_groups],
        "candidate_door_count":len(a.doors),
        "integer_list_counts":[len(b)//4 for b in a.integer_blocks],
        "packed_cell_record_count":len(a.packed_cells)//5,
        "internal_area_identifiers_verified":False,
        "door_adjacency_semantics_verified":False,
        "firmware_native_room_edit_supported":False,
        "device_writes_authorized":False,
        "robot_commands":0,
    }

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Viomi V8 3.5.3_0017 CCustomerMapList v0 *offline* exact binary codec.

Research milestone only: parse -> independently reserialize -> identical bytes
of the native customer_map_list_path.plan file, for ANY map/room/plan count
supported by this known stock firmware schema. Unknown layouts FAIL CLOSED.

This is NOT a native room editor, and can never grant device/map writes:
the firmware also stores CAreaGeneration, doors, anchors, plans and grid in
separate CSchemeData files; their safe writer has not been qualified.
No filesystem, network, HA or robot APIs are present in this module.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import struct
from typing import TypeAlias

LIMIT = 8 * 1024 * 1024
MAX_OBJECTS = 50000
MAX_MAPS = 128
MAX_ROOMS = 1024
MAX_PLANS = 255
MAX_WALLS = 2048
MAX_POINTS = 10000
MAX_TOTAL_FLOATS = 200000


class InvalidMap(ValueError):
    """No qualification for unrecognized/truncated/malformed native bytes."""


def need(ok: bool, why: str) -> None:
    if not ok:
        raise InvalidMap(why)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def validate_name(raw: bytes) -> bytes:
    need(type(raw) is bytes and len(raw) <= 255, "Invalid native byte-string")
    return raw


def validate_float(raw: bytes, fmt: str) -> bytes:
    need(type(raw) is bytes and len(raw) == struct.calcsize("<"+fmt),
         "Invalid native float field length")
    need(all(math.isfinite(v) for v in struct.unpack("<"+fmt,raw)),
         "Nonfinite native floating point value")
    return raw


@dataclass(frozen=True, slots=True)
class Pose:
    version: int
    # Raw bit patterns MUST survive, including signed zeros and subnormals.
    coordinates_bits: bytes


@dataclass(frozen=True, slots=True)
class Wall:
    field_4: int
    field_8: int
    points: tuple[Pose, ...]


@dataclass(frozen=True, slots=True)
class Room:
    field_4: int
    field_5: int
    name_bytes: bytes
    field_20: int
    center_bits: bytes


@dataclass(frozen=True, slots=True)
class CleaningPlan:
    plan_id: int
    name_bytes: bytes
    field_24: int
    walls: tuple[Wall, ...]
    rooms: tuple[Room, ...]


@dataclass(frozen=True, slots=True)
class MapPlan:
    field_4: int
    map_id: int
    name_bytes: bytes
    field_28: int
    field_30: int
    current_plan_id: int
    rooms: tuple[Room, ...]
    plans: tuple[CleaningPlan, ...]


@dataclass(frozen=True, slots=True)
class MapList:
    flag_4: int
    current: MapPlan
    maps: tuple[MapPlan, ...]


class Reader:
    def __init__(self, source: bytes):
        need(type(source) is bytes and 0 < len(source) <= LIMIT,
             "Unexpected native map list bytes")
        self.raw=source
        self.pos=0
        self.objects=0
        self.float_count=0

    def take(self, n: int) -> bytes:
        need(type(n) is int and 0 <= n <= len(self.raw)-self.pos,
             "Truncated native record")
        start=self.pos
        self.pos+=n
        return self.raw[start:self.pos]

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return struct.unpack("<H",self.take(2))[0]

    def u32(self):
        return struct.unpack("<I",self.take(4))[0]

    def count(self, *, short: bool=False, limit: int):
        n=self.u8() if short else self.u32()
        need(n<=limit and n<=len(self.raw)-self.pos,
             "Excessive native array count")
        return n

    def name(self):
        return validate_name(self.take(self.u8()))

    def begin(self, typename: str, version: int):
        self.objects+=1
        need(self.objects<=MAX_OBJECTS,"Excessive nested MRPT objects")
        type_bytes=typename.encode("ascii")
        n=self.u8()
        need(n==0x80+len(type_bytes) and self.take(len(type_bytes))==type_bytes and
             self.u8()==version,"Unexpected native class/version "+typename)

    def end(self):
        need(self.u8()==0x88,"Wrong MRPT end marker")

    def pose(self) -> Pose:
        self.objects+=1
        need(self.objects<=MAX_OBJECTS,"Excessive nested MRPT poses")
        self.begin("CRobotPose2D",0)
        type_name=b"CPose2D"
        need(self.u8()==0x80+len(type_name) and self.take(len(type_name))==type_name,
             "Unknown nested pose class")
        version=self.u8()
        need(version in (0,1),"Unknown CPose2D version")
        raw=validate_float(self.take(12 if version==0 else 24),
                           "3f" if version==0 else "3d")
        self.float_count+=3
        need(self.float_count<=MAX_TOTAL_FLOATS,"Excessive native pose numbers")
        self.end()
        self.end()
        return Pose(version,raw)

    def room(self) -> Room:
        self.begin("CCleanRoom",0)
        result=Room(self.u8(),self.u8(),self.name(),self.u8(),
                    validate_float(self.take(8),"2f"))
        self.float_count+=2
        need(self.float_count<=MAX_TOTAL_FLOATS,"Excessive room coordinates")
        self.end()
        return result

    def wall(self) -> Wall:
        self.begin("CCleanVirwall",0)
        a,b=self.u32(),self.u32()
        points=tuple(self.pose() for _ in range(self.count(limit=MAX_POINTS)))
        self.end()
        return Wall(a,b,points)

    def cleaning_plan(self) -> CleaningPlan:
        self.begin("CRoomCleanPlan",0)
        pid=self.u32()
        name=self.name()
        field=self.u32()
        walls=tuple(self.wall() for _ in range(self.count(limit=MAX_WALLS)))
        rooms=tuple(self.room() for _ in range(self.count(limit=MAX_ROOMS)))
        self.end()
        return CleaningPlan(pid,name,field,walls,rooms)

    def map_plan(self) -> MapPlan:
        self.begin("CCustomerPlan",0)
        field4=self.u8()
        mid=self.u32()
        name=self.name()
        field28=self.u16()
        field30=self.u8()
        current=self.u32()
        rooms=tuple(self.room() for _ in range(self.count(limit=MAX_ROOMS)))
        plans=tuple(self.cleaning_plan()
                    for _ in range(self.count(short=True,limit=MAX_PLANS)))
        self.end()
        return MapPlan(field4,mid,name,field28,field30,current,rooms,plans)

    def decode(self) -> MapList:
        self.begin("CCustomerMapList",0)
        flag=self.u8()
        current=self.map_plan()
        maps=tuple(self.map_plan() for _ in range(self.count(limit=MAX_MAPS)))
        self.end()
        need(self.pos==len(self.raw),"Trailing bytes after native map list")
        return MapList(flag,current,maps)


def _unsigned(value: int, nbytes: int) -> bytes:
    need(type(value) is int and 0 <= value < 1<<(8*nbytes),
         "Native unsigned value outside field range")
    return value.to_bytes(nbytes,"little")


def _header(typename: str, version: int, payload: bytes) -> bytes:
    type_bytes=typename.encode("ascii")
    need(0<len(type_bytes)<128 and type(version) is int and 0<=version<=255,
         "Invalid MRPT class header")
    return bytes((0x80+len(type_bytes),))+type_bytes+bytes((version,))+payload+b"\x88"


def _byte_name(value: bytes) -> bytes:
    return _unsigned(len(validate_name(value)),1)+value


def _count(value: int, *, short: bool=False, max_count: int) -> bytes:
    need(type(value) is int and 0<=value<=max_count,"Excessive native array")
    return _unsigned(value,1 if short else 4)


def write_pose(value: Pose) -> bytes:
    need(type(value) is Pose and value.version in (0,1),"Unknown pose type")
    raw=validate_float(value.coordinates_bits,
                       "3f" if value.version==0 else "3d")
    inner=_header("CPose2D",value.version,raw)
    return _header("CRobotPose2D",0,inner)


def write_room(value: Room) -> bytes:
    need(type(value) is Room,"Unknown room type")
    payload=(_unsigned(value.field_4,1)+_unsigned(value.field_5,1)+
             _byte_name(value.name_bytes)+_unsigned(value.field_20,1)+
             validate_float(value.center_bits,"2f"))
    return _header("CCleanRoom",0,payload)


def write_wall(value: Wall) -> bytes:
    need(type(value) is Wall and type(value.points) is tuple,
         "Unknown wall type")
    payload=(_unsigned(value.field_4,4)+_unsigned(value.field_8,4)+
             _count(len(value.points),max_count=MAX_POINTS)+
             b"".join(write_pose(p) for p in value.points))
    return _header("CCleanVirwall",0,payload)


def write_cleaning_plan(value: CleaningPlan) -> bytes:
    need(type(value) is CleaningPlan and type(value.walls) is tuple and
         type(value.rooms) is tuple,"Unknown cleaning plan type")
    payload=(_unsigned(value.plan_id,4)+_byte_name(value.name_bytes)+
             _unsigned(value.field_24,4)+
             _count(len(value.walls),max_count=MAX_WALLS)+
             b"".join(write_wall(x) for x in value.walls)+
             _count(len(value.rooms),max_count=MAX_ROOMS)+
             b"".join(write_room(x) for x in value.rooms))
    return _header("CRoomCleanPlan",0,payload)


def write_map_plan(value: MapPlan) -> bytes:
    need(type(value) is MapPlan and type(value.rooms) is tuple and
         type(value.plans) is tuple,"Unknown native map plan type")
    payload=(_unsigned(value.field_4,1)+_unsigned(value.map_id,4)+
             _byte_name(value.name_bytes)+_unsigned(value.field_28,2)+
             _unsigned(value.field_30,1)+_unsigned(value.current_plan_id,4)+
             _count(len(value.rooms),max_count=MAX_ROOMS)+
             b"".join(write_room(x) for x in value.rooms)+
             _count(len(value.plans),short=True,max_count=MAX_PLANS)+
             b"".join(write_cleaning_plan(x) for x in value.plans))
    return _header("CCustomerPlan",0,payload)


def encode(value: MapList) -> bytes:
    need(type(value) is MapList and type(value.maps) is tuple,
         "Unknown map catalogue type")
    payload=(_unsigned(value.flag_4,1)+write_map_plan(value.current)+
             _count(len(value.maps),max_count=MAX_MAPS)+
             b"".join(write_map_plan(x) for x in value.maps))
    encoded=_header("CCustomerMapList",0,payload)
    need(len(encoded)<=LIMIT,"Native map list too large")
    return encoded


def decode(raw: bytes) -> MapList:
    return Reader(raw).decode()


def verified_roundtrip(raw: bytes) -> MapList:
    """Full grammar parse and independent serializer must preserve all bytes."""
    obj=decode(raw)
    need(encode(obj)==raw,
         "Full native CCustomerMapList read/serialize is not byte identical")
    # Also compare the independently decoded exact representation.
    need(decode(encode(obj))==obj,
         "Native customer list changed after independent reparse")
    return obj


def catalogue(raw: bytes) -> dict:
    obj=verified_roundtrip(raw)
    ids=[x.map_id for x in obj.maps]
    flags=[]
    if len(set(ids))!=len(ids):
        flags.append("duplicate_map_id")
    if obj.current.map_id and obj.current.map_id not in ids:
        flags.append("current_missing_from_catalogue")
    for p in (obj.current,)+obj.maps:
        plan_ids=[x.plan_id for x in p.plans]
        if len(set(plan_ids))!=len(plan_ids):
            flags.append("duplicate_cleaning_plan_ids")
        if p.current_plan_id and p.current_plan_id not in plan_ids:
            flags.append("missing_current_cleaning_plan")
    return {
        "format":"viomi-native-customer-catalogue-v1",
        "codec":"CCustomerMapList-v0",
        "map_list_sha256":sha(raw),
        "roundtrip_byte_exact":True,
        "active_map_id":obj.current.map_id,
        "available_map_ids":ids,
        "maps":[{
            "map_id":p.map_id,
            "room_count":len(p.rooms),
            "cleaning_plan_count":len(p.plans),
            "rooms_in_plans":sum(len(x.rooms) for x in p.plans),
            "walls_in_plans":sum(len(x.walls) for x in p.plans),
            "native_room_ids_verified":False,
            "native_edit_qualified":False
        } for p in obj.maps],
        "integrity_flags":sorted(set(flags)),
        "robot_commands":0,
        "filesystem_writes":0,
        "native_room_mutation_allowed":False,
        "navigation_actions_allowed":False,
        "map_editor_compatible":not flags,
        "native_writer_qualified":False,
        "qualification_note":"no-op customer list codec only; scheme/area writer and firmware commit not qualified",
    }

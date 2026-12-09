#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline Viomi 0017 CSchemeData v1 *container* byte-identical codec.

Includes the separately parsed/encoded CAreaGeneration v1 area objects,
while the validated occupancy grid, poses, walls and doors are retained as
opaque byte-exact spans. This is a staged codec qualification, NOT an
on-device map writer or verified user-room insertion mechanism.

Requires a separately pinned copy of public native_mrpt.py, passed in as
the mrpt argument. Never connects to HA or a robot and never writes files.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct

import native_area_codec as areas

MAX_ITEMS=10000
MAX_SCHEME=8*1024*1024


def need(ok,why):
    if not ok:
        raise ValueError(why)


def sha(raw:bytes):
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True,slots=True)
class Scheme:
    fields_raw:bytes
    grid_raw:bytes
    first_pose:bytes
    second_pose:bytes
    path_poses:tuple[bytes,...]
    native_areas:tuple[areas.Area,...]
    native_walls:tuple[bytes,...]
    native_doors:tuple[bytes,...]
    extra_poses:tuple[bytes,...]


def _take_item(r,function):
    at=r.pos
    function(r)
    return r.data[at:r.pos]


def _take_group(r,function):
    n=r.u32()
    need(0<=n<=MAX_ITEMS and n<=len(r.data)-r.pos,
         "Invalid native scheme collection length")
    return tuple(_take_item(r,function) for _ in range(n))


def decode(raw:bytes,mrpt):
    need(type(raw) is bytes and 0<len(raw)<=MAX_SCHEME,
         "Unexpected native scheme size")
    r=mrpt.Reader(raw)
    r.header("CSchemeData",(1,))
    first=r.take(8)
    grid=_take_item(r,mrpt.grid)
    initial=(_take_item(r,mrpt.pose),_take_item(r,mrpt.pose))
    path=_take_group(r,mrpt.pose)
    count=r.u32()
    need(0<=count<=MAX_ITEMS and count<=len(r.data)-r.pos,
         "Invalid native scheme area count")
    items=tuple(areas.read_from_reader(r,mrpt) for _ in range(count))
    walls=_take_group(r,mrpt.native_wall)
    doors=_take_group(r,mrpt.candidate_door)
    extra=_take_group(r,mrpt.pose)
    r.end()
    r.finish()

    item=Scheme(first,grid,initial[0],initial[1],path,items,walls,doors,extra)
    # Independently apply the complete reconstructed stock decoder, comparing
    # every collection length and all area packed-data digests.
    verify=mrpt.scheme_file(raw,include_area_cells=True)
    need(verify.get("version")==1 and verify.get("all_bytes_consumed") is True
         and verify["grid"]["complete_grid_object_validated"] is True,
         "Reference decoder rejected complete native scheme")
    need(len(verify["pose_list"])==len(path) and
         len(verify["areas"])==len(items) and
         len(verify["walls"])==len(walls) and
         len(verify["doors"])==len(doors) and
         len(verify["extra_pose_list"])==len(extra),
         "Native scheme section counts disagree")
    for parsed,area in zip(verify["areas"],items):
        need(parsed["packed_cells"]["sha256"]==sha(area.packed_cells) and
             [len(g) for g in parsed["pose_lists"]]==[len(g) for g in area.pose_groups],
             "Native scheme area subrecord mismatch")
    return item


def _header(klass,version,payload):
    name=klass.encode("ascii")
    need(0<len(name)<128 and type(version) is int and version in (0,1),
         "Unsupported native container version")
    return bytes([0x80+len(name)])+name+bytes([version])+payload+b"\x88"


def _counted(values,encoder):
    need(type(values) is tuple and len(values)<=MAX_ITEMS,
         "Unexpected scheme collection representation")
    return struct.pack("<I",len(values))+b"".join(encoder(x) for x in values)


def _raw(item):
    need(type(item) is bytes and 0<len(item)<=MAX_SCHEME,
         "Invalid native raw object span")
    return item


def encode(value:Scheme):
    need(type(value) is Scheme and
         type(value.fields_raw) is bytes and len(value.fields_raw)==8,
         "Unexpected native scheme payload")
    result=value.fields_raw+_raw(value.grid_raw)
    result+=_raw(value.first_pose)+_raw(value.second_pose)
    result+=_counted(value.path_poses,_raw)
    result+=_counted(value.native_areas,areas.encode)
    result+=_counted(value.native_walls,_raw)
    result+=_counted(value.native_doors,_raw)
    result+=_counted(value.extra_poses,_raw)
    raw=_header("CSchemeData",1,result)
    need(len(raw)<=MAX_SCHEME,"Encoded native scheme too large")
    return raw


def verified_roundtrip(raw:bytes,mrpt):
    item=decode(raw,mrpt)
    copied=encode(item)
    need(copied==raw,"Scheme container no-op was not byte-identical")
    need(decode(copied,mrpt)==item,"Scheme container changed after reparse")
    return item


def diagnostic_summary(raw:bytes,mrpt):
    doc=verified_roundtrip(raw,mrpt)
    return {
        "format":"viomi-native-scheme-container-v1",
        "source_sha256":sha(raw),
        "scheme_container_byte_exact":True,
        "area_codec_byte_exact":True,
        "native_area_count":len(doc.native_areas),
        "native_wall_count":len(doc.native_walls),
        "native_door_count":len(doc.native_doors),
        "pose_trace_count":len(doc.path_poses),
        "container_writer_only":True,
        "grid_opaque_span_preserved":True,
        "wall_and_door_semantics_verified":False,
        "new_native_room_semantics_verified":False,
        "can_native_edit_device":False,
        "robot_commands":0,
        "filesystem_writes":0,
    }

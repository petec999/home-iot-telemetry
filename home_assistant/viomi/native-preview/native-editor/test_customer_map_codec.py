#!/usr/bin/env python3
"""Offline synthetic fixtures based on stock 0017 serialization writers.

Every record is built independently here from primitives; do not generate
the golden input using the codec being tested. No private device data.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
from pathlib import Path
import struct
import unittest

import customer_map_codec as native


def u(fmt,*items):
    return struct.pack("<"+fmt,*items)


def obj(name,version,inner):
    raw=name.encode("ascii")
    return bytes([0x80+len(raw)])+raw+bytes([version])+inner+b"\x88"


def name(raw):
    return bytes([len(raw)])+raw


def pose(version=1,coords=(1.25,2.5,.1)):
    payload=u("3f" if version==0 else "3d",*coords)
    return obj("CRobotPose2D",0,obj("CPose2D",version,payload))


def room(number,label,xy=(1.25,2.5),flags=(0,1,1)):
    a,b,c=flags
    return obj("CCleanRoom",0,u("2B",number,a)+name(label)+u("B2f",b,*xy))


def wall(version):
    return obj("CCleanVirwall",0,u("3I",7,8,2)+pose(version)+pose(1))


def cleaning_plan(pid,rooms,version):
    return obj("CRoomCleanPlan",0,u("I",pid)+name(b"\xff\x01\x00")+
               u("I",101)+u("I",1)+wall(version)+u("I",len(rooms))+
               b"".join(rooms))


def customer(mid,rooms,planid=9,version=1):
    plan=cleaning_plan(planid,rooms,version)
    return obj("CCustomerPlan",0,
               u("BI",1,mid)+name(b"Ground\xff")+u("HBI",5,0,planid)+
               u("I",len(rooms))+b"".join(rooms)+
               u("B",1)+plan)


def sample():
    room_a=room(10,b"Left",xy=(0.0,-0.0))
    room_b=room(11,b"\xfe\xff",xy=(-1.5,4.2))
    first=customer(12345,[room_a,room_b],9,0)
    second=customer(12346,[room(12,b"Upper")],21,1)
    return obj("CCustomerMapList",0,b"\x01"+first+u("I",2)+first+second)


class CustomerCodecTest(unittest.TestCase):
    def test_exact_native_roundtrip_for_multiple_maps(self):
        blob=sample()
        doc=native.verified_roundtrip(blob)
        self.assertEqual(native.encode(doc),blob)
        self.assertEqual(doc.flag_4,1)
        self.assertEqual(len(doc.maps),2)
        self.assertEqual([x.map_id for x in doc.maps],[12345,12346])
        self.assertEqual(doc.current.map_id,12345)
        self.assertEqual(doc.current.rooms[1].name_bytes,b"\xfe\xff")
        self.assertEqual(doc.maps[1].current_plan_id,21)
        self.assertEqual(doc.current.plans[0].walls[0].points[0].version,0)
        self.assertEqual(doc.maps[1].plans[0].walls[0].points[0].version,1)
        self.assertEqual(doc.current.rooms[0].center_bits,u("2f",0.0,-0.0))
        report=native.catalogue(blob)
        self.assertTrue(report["roundtrip_byte_exact"])
        self.assertEqual(report["available_map_ids"],[12345,12346])
        self.assertEqual(report["maps"][0]["room_count"],2)
        self.assertEqual(report["maps"][1]["room_count"],1)
        self.assertFalse(report["native_writer_qualified"])
        self.assertFalse(report["navigation_actions_allowed"])
        self.assertFalse(report["native_room_mutation_allowed"])
        # Reports must not leak the private room names or raw payload.
        self.assertNotIn("Ground",repr(report))
        self.assertNotIn("Left",repr(report))
        self.assertNotIn("Upper",repr(report))

    def test_opaque_names_floats_subnormals_and_signed_zero_preserved(self):
        strange=room(255,b"\xc3\x28",xy=(-0.0,1.401298464324817e-45))
        raw=obj("CCustomerMapList",0,b"\0"+
                customer(1,[strange],77)+u("I",1)+customer(1,[strange],77))
        doc=native.verified_roundtrip(raw)
        self.assertEqual(doc.current.rooms[0].field_4,255)
        self.assertEqual(native.encode(doc),raw)
        # Repeated no-op decode/encode must not change any unknown bytes.
        for _ in range(3):
            raw=native.encode(native.verified_roundtrip(raw))
        self.assertEqual(raw,native.encode(doc))

    def test_independent_decode_accepts_empty_room_map(self):
        empty=obj("CCustomerPlan",0,u("BI",0,3)+name(b"Empty")+
                  u("HBI",0,0,0)+u("I",0)+u("B",0))
        raw=obj("CCustomerMapList",0,b"\0"+empty+u("I",1)+empty)
        doc=native.verified_roundtrip(raw)
        self.assertEqual(len(doc.current.rooms),0)
        self.assertEqual(len(doc.current.plans),0)
        self.assertEqual(doc.maps[0].map_id,3)
        self.assertFalse(native.catalogue(raw)["native_writer_qualified"])

    def test_mutation_is_only_in_memory_not_navigation_qualified(self):
        raw=sample()
        doc=native.decode(raw)
        # Demonstrates structure writer's integrity, not an authorized
        # on-device modification or correct semantic room-ID allocation.
        additional=native.Room(55,0,b"offline-only",0,u("2f",1.0,2.0))
        updated_plan=replace(doc.maps[1],rooms=doc.maps[1].rooms+(additional,))
        modified=replace(doc,maps=(doc.maps[0],updated_plan))
        candidate=native.encode(modified)
        self.assertNotEqual(candidate,raw)
        self.assertEqual(native.decode(candidate).maps[1].rooms[-1].name_bytes,
                         b"offline-only")
        self.assertFalse(native.catalogue(candidate)["native_writer_qualified"])

    def test_bad_version_corruption_trailing_bytes_all_fail_closed(self):
        raw=sample()
        candidates=[raw[:-1],raw+b"\0",b"\0"+raw[1:]]
        prefix=b"\x80"+bytes([len(b"CCustomerMapList")])
        # Corrupt version immediately after native class header.
        vpos=1+len(b"CCustomerMapList")
        broken=bytearray(raw);broken[vpos]=1
        candidates.append(bytes(broken))
        broken=bytearray(raw);broken[-1]=0
        candidates.append(bytes(broken))
        # Bad nested float (infinity) in any position must be refused.
        marker=u("2f",0.0,-0.0)
        self.assertIn(marker,raw)
        candidates.append(raw.replace(marker,u("2f",float("inf"),-0.0),1))
        for candidate in candidates:
            with self.subTest(candidate=hashlib.sha256(candidate).hexdigest()[:10]):
                with self.assertRaises((native.InvalidMap,ValueError,TypeError)):
                    native.verified_roundtrip(candidate)

    def test_duplicates_and_reference_warnings(self):
        raw=sample()
        doc=native.decode(raw)
        duplicate=replace(doc,maps=(doc.maps[0],doc.maps[0]))
        report=native.catalogue(native.encode(duplicate))
        self.assertIn("duplicate_map_id",report["integrity_flags"])
        self.assertFalse(report["map_editor_compatible"])
        missing=replace(doc,current=replace(doc.current,map_id=999999))
        report=native.catalogue(native.encode(missing))
        self.assertIn("current_missing_from_catalogue",report["integrity_flags"])
        self.assertFalse(report["map_editor_compatible"])

    def test_reject_oversized_names_counts_and_types_without_writing(self):
        with self.assertRaises(native.InvalidMap):
            native.write_room(native.Room(1,2,b"x"*256,3,u("2f",0,0)))
        with self.assertRaises(native.InvalidMap):
            native.write_room(native.Room(1,2,b"x",3,u("2f",float("nan"),0)))
        with self.assertRaises(native.InvalidMap):
            native.write_room(native.Room(-1,2,b"x",3,u("2f",0,0)))
        with self.assertRaises(native.InvalidMap):
            native.write_pose(native.Pose(7,u("3f",1,2,3)))
        with self.assertRaises(native.InvalidMap):
            native.verified_roundtrip(sample()+bytes(9*1024*1024))

    def test_no_external_state_side_effects(self):
        source=Path(native.__file__).read_text()
        for forbidden in ("subprocess", "import requests","import socket",
                          "urllib.request","paramiko","shell_command",
                          "vacuum.start","set_map(","open(", "os.replace("):
            self.assertNotIn(forbidden,source)


if __name__=="__main__":
    unittest.main()

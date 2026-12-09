#!/usr/bin/env python3
"""Independent synthetic CAreaGeneration fixtures, zero private map data."""
from __future__ import annotations

from dataclasses import replace
import importlib.util
import os
from pathlib import Path
import struct
import unittest

import native_area_codec as areas


def u(fmt,*vals):
    return struct.pack("<"+fmt,*vals)


def obj(name,version,payload):
    name=name.encode("ascii")
    return bytes([0x80+len(name)])+name+bytes([version])+payload+b"\x88"


def pose(version=1,vals=(1.25,2.5,-.05)):
    fmt="3f" if version==0 else "3d"
    return obj("CRobotPose2D",0,obj("CPose2D",version,u(fmt,*vals)))


def door():
    return obj("CCandidateDoor",0,
               u("7B5i2B",0,1,0,1,0,1,0,10,20,30,40,50,6,7)+
               pose(0)+pose(1))


def raw_area():
    packed=u("hhb",2,3,-4)+u("hhb",9,10,1)
    return obj("CAreaGeneration",1,
               u("2I",3,4)+pose(0)+
               u("I",2)+pose(0)+pose(1)+
               u("I",0)+
               u("I",1)+pose(1)+
               u("I",1)+door()+
               u("I2i",2,-123,456)+
               u("I",0)+
               u("I",2)+packed)


def load_pinned():
    name=os.environ.get("VIOMI_NATIVE_MRPT_PATH")
    if not name or not Path(name).is_file():
        raise RuntimeError("Pinned native_mrpt.py required for structural area tests")
    spec=importlib.util.spec_from_file_location("viomi_area_mrpt_pinned",name)
    if not spec or not spec.loader:
        raise RuntimeError("Cannot load pinned reference native decoder")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AreaCodecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def test_exact_area_noop_from_independent_fixture(self):
        blob=raw_area()
        decoded=areas.verified_roundtrip(blob,self.mrpt)
        self.assertEqual(decoded.two_fields_raw,u("2I",3,4))
        self.assertEqual(len(decoded.pose_groups),3)
        self.assertEqual(tuple(len(g) for g in decoded.pose_groups),(2,0,1))
        self.assertEqual(len(decoded.doors),1)
        self.assertEqual(len(decoded.integer_blocks[0]),8)
        self.assertEqual(len(decoded.integer_blocks[1]),0)
        self.assertEqual(len(decoded.packed_cells),10)
        self.assertEqual(areas.encode(decoded),blob)
        summary=areas.diagnostic_summary(blob,self.mrpt)
        self.assertTrue(summary["area_codec_byte_exact"])
        self.assertEqual(summary["packed_cell_record_count"],2)
        self.assertEqual(summary["candidate_door_count"],1)
        self.assertFalse(summary["firmware_native_room_edit_supported"])
        self.assertNotIn("1.25",str(summary))

    def test_all_supported_pose_variants_preserve_float_bytes(self):
        blob=raw_area()
        decoded=areas.decode(blob,self.mrpt)
        self.assertIn(u("3f",1.25,2.5,-.05),decoded.anchor_pose)
        self.assertIn(u("3d",1.25,2.5,-.05),decoded.pose_groups[0][1])
        self.assertEqual(areas.encode(decoded),blob)

    def test_offline_packed_bytes_change_is_structurally_decodable(self):
        original=areas.verified_roundtrip(raw_area(),self.mrpt)
        # This is NOT a native room operation: no room ID, door or anchor
        # semantics have been qualified. It only exercises the new codec.
        revised=replace(original,packed_cells=u("hhb",2,3,7)+
                        original.packed_cells[5:])
        candidate=areas.encode(revised)
        self.assertNotEqual(candidate,raw_area())
        parsed=areas.decode(candidate,self.mrpt)
        self.assertEqual(parsed.packed_cells[:5],u("hhb",2,3,7))
        self.assertEqual(areas.encode(parsed),candidate)

    def test_refuse_truncated_bad_version_nonfinite_and_bad_count(self):
        blob=raw_area()
        malformed=[blob[:-1],blob+b"\0",b"\0"+blob[1:]]
        changed=bytearray(blob)
        version_at=1+len(b"CAreaGeneration")
        changed[version_at]=2
        malformed.append(bytes(changed))
        bad=blob.replace(u("3f",1.25,2.5,-.05),
                         u("3f",float("inf"),2.5,-.05),1)
        self.assertNotEqual(bad,blob)
        malformed.append(bad)
        # Nonexisting huge count in first pose collection.
        counted=u("I",2)+pose(0)+pose(1)
        self.assertIn(counted,blob)
        malformed.append(blob.replace(counted,u("I",10001)+pose(0)+pose(1),1))
        for bad in malformed:
            with self.subTest(length=len(bad)):
                with self.assertRaises((ValueError,TypeError)):
                    areas.verified_roundtrip(bad,self.mrpt)

    def test_array_lengths_guards(self):
        source=areas.decode(raw_area(),self.mrpt)
        with self.assertRaises(areas.InvalidArea):
            areas.encode(replace(source,integer_blocks=(b"\x00",b"")))
        with self.assertRaises(areas.InvalidArea):
            areas.encode(replace(source,packed_cells=b"\x00"))
        with self.assertRaises(areas.InvalidArea):
            areas.encode(replace(source,pose_groups=((),())))
        with self.assertRaises(areas.InvalidArea):
            areas.encode(replace(source,doors=(None,)))

    def test_no_device_or_firmware_commands(self):
        source=Path(areas.__file__).read_text()
        for forbidden in ("subprocess","paramiko","urllib.request",
                          "import requests","import socket",
                          "shell_command","vacuum.start","set_map(",
                          "open(","os.replace("):
            self.assertNotIn(forbidden,source)


if __name__=="__main__":
    unittest.main()

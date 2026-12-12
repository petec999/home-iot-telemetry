#!/usr/bin/env python3
"""Synthetic byte-exact CSchemeData container/CAreaGeneration tests.

Uses the SHA-verified existing native_mrpt.py and synthetic fixtures only.
No robot connection or private geometry is used.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import unittest

import native_area_codec as areas
import native_scheme_container as schemes
from test_native_area_codec import raw_area, door, load_pinned
from test_native_map_catalogue import make_grid,pose,obj,u


def native_wall():
    return obj("CVirtualWall",0,u("B3I",1,1,2,2)+pose()+pose())


def full_scheme():
    return obj("CSchemeData",1,
               u("2I",0,0)+make_grid()+pose()+pose()+
               u("I",1)+pose()+
               u("I",1)+raw_area()+
               u("I",1)+native_wall()+
               u("I",1)+door()+
               u("I",1)+pose())


class SchemeCodecTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def test_exact_v1_container_roundtrip_includes_native_area_reencoding(self):
        blob=full_scheme()
        decoded=schemes.verified_roundtrip(blob,self.mrpt)
        self.assertEqual(decoded.fields_raw,u("2I",0,0))
        self.assertEqual(len(decoded.path_poses),1)
        self.assertEqual(len(decoded.native_areas),1)
        self.assertEqual(len(decoded.native_walls),1)
        self.assertEqual(len(decoded.native_doors),1)
        self.assertEqual(len(decoded.extra_poses),1)
        self.assertEqual(schemes.encode(decoded),blob)
        self.assertEqual(areas.encode(decoded.native_areas[0]),raw_area())
        result=schemes.diagnostic_summary(blob,self.mrpt)
        self.assertTrue(result["scheme_container_byte_exact"])
        self.assertTrue(result["area_codec_byte_exact"])
        self.assertTrue(result["grid_opaque_span_preserved"])
        self.assertFalse(result["can_native_edit_device"])
        self.assertFalse(result["new_native_room_semantics_verified"])
        self.assertEqual(result["native_area_count"],1)

    def test_many_synthetic_areas_no_hardcoded_room_count(self):
        a=raw_area()
        for n in (0,1,2,7):
            blob=obj("CSchemeData",1,
                     u("2I",0,0)+make_grid()+pose()+pose()+
                     u("I",0)+u("I",n)+a*n+
                     u("I",0)+u("I",0)+u("I",0))
            item=schemes.verified_roundtrip(blob,self.mrpt)
            self.assertEqual(len(item.native_areas),n)
            self.assertEqual(schemes.encode(item),blob)

    def test_structural_offline_patch_is_not_navigation_qualified(self):
        original=schemes.verified_roundtrip(full_scheme(),self.mrpt)
        source=original.native_areas[0]
        changed=replace(source,
                        packed_cells=source.packed_cells[:4]+bytes((11,))+
                                     source.packed_cells[5:])
        candidate=replace(original,native_areas=(changed,))
        encoded=schemes.encode(candidate)
        self.assertNotEqual(encoded,full_scheme())
        self.assertEqual(schemes.decode(encoded,self.mrpt),candidate)
        self.assertFalse(schemes.diagnostic_summary(encoded,self.mrpt)
                         ["can_native_edit_device"])

    def test_invalid_framing_is_rejected(self):
        original=full_scheme()
        malformed=[original[:-1],original+b"\0",b"\0"+original[1:]]
        i=1+len(b"CSchemeData")
        wrong=bytearray(original);wrong[i]=2
        malformed.append(bytes(wrong))
        malformed.append(original.replace(u("I",1)+raw_area(),
                                          u("I",10001)+raw_area(),1))
        for bad in malformed:
            with self.subTest(length=len(bad)):
                with self.assertRaises((ValueError,TypeError)):
                    schemes.verified_roundtrip(bad,self.mrpt)

    def test_independent_native_parser_matches_area_count(self):
        raw=full_scheme()
        external=self.mrpt.scheme_file(raw,include_area_cells=True)
        self.assertTrue(external["all_bytes_consumed"])
        item=schemes.decode(raw,self.mrpt)
        self.assertEqual(len(item.native_areas),len(external["areas"]))
        self.assertEqual(item.native_areas[0].packed_cells,
                         external["areas"][0]["packed_cells"]["raw"])

    def test_no_disk_device_or_ha_write_code(self):
        source=Path(schemes.__file__).read_text()
        for s in ("subprocess","socket","paramiko","urllib.request",
                  "import requests","shell_command","vacuum.start",
                  "os.replace(","open("):
            self.assertNotIn(s,source)


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Multi-map native discovery tests with real pinned reconstructed MRPT parser.

All fixtures are synthetic and generated independently of the new codecs.
This suite MUST be run with VIOMI_NATIVE_MRPT_PATH pointing to the pinned,
SHA-verified native_mrpt.py already downloaded by the GitHub workflow.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import struct
import unittest

import native_map_catalogue as catalogue


def u(fmt,*items):
    return struct.pack("<"+fmt,*items)


def obj(name,version,payload):
    name=name.encode("ascii")
    return bytes([0x80+len(name)])+name+bytes((version,))+payload+b"\x88"


def name(raw):
    return bytes((len(raw),))+raw


def pose():
    return obj("CRobotPose2D",0,obj("CPose2D",1,u("3d",.5,.75,.2)))


def room(idx):
    return obj("CCleanRoom",0,u("2B",idx,1)+name(b"private-synthetic")+u("B2f",0,1.2,3.4))


def plan(mid,room_count=1):
    return obj("CCustomerPlan",0,
               u("BI",1,mid)+name(b"Floor synthetic")+u("HBI",0,0,0)+
               u("I",room_count)+b"".join(room(10+i) for i in range(room_count))+
               u("B",0))


def list_maps(ids=(5,7),area_counts=None,*,current_id=None):
    if current_id is None:
        current_id=ids[0]
    return obj("CCustomerMapList",0,b"\x01"+plan(current_id)+
               u("I",len(ids))+b"".join(plan(i) for i in ids))


# Stock-vendor reconstructed v5 occupancy grid settings from upstream
# independent native_mrpt synthetic fixture; multiple maps differ by cells.
GRID_SUFFIX_BEFORE="fBffBHfi4fIfBfIfBifif"
GRID_SUFFIX_AFTER="BffB"


def make_grid(variant=0):
    cells=bytes([0,44,55,0,20,30,55,0,0,0,0,0,0,0,0,0])
    if variant:
        cells=cells[:-1]+bytes([variant])
    tail=(u(GRID_SUFFIX_BEFORE,.5,1,.1,.2,0,2,.3,1,.1,.2,.3,.4,
            3,.5,1,.6,4,.7,0,5,.8,6,.9)+
          u("I2f",2,.25,.5)+u(GRID_SUFFIX_AFTER,1,.3,.4,0))
    return obj("COccupancyGridMap2D",5,
               u("B2I5f",8,4,4,-2,2,-2,2,1)+cells+tail)


def make_area():
    # Entirely synthetic minimal CAreaGeneration v1, an empty area container.
    return obj("CAreaGeneration",1,
               u("2I",3,4)+pose()+
               u("I",0)+u("I",0)+u("I",0)+
               u("I",0)+u("I",0)+u("I",0)+u("I",0))


def make_scheme(variant=0,areas=1):
    return obj("CSchemeData",1,
               u("2I",0,0)+make_grid(variant)+pose()+pose()+
               u("I",0)+u("I",areas)+make_area()*areas+
               u("I",0)+u("I",0)+u("I",0))


class TestMultimapCatalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        filename=os.environ.get("VIOMI_NATIVE_MRPT_PATH")
        if not filename:
            raise RuntimeError("VIOMI_NATIVE_MRPT_PATH must contain the pinned native MRPT decoder")
        target=Path(filename)
        if not target.is_file():
            raise RuntimeError("Pinned native_mrpt.py is missing")
        spec=importlib.util.spec_from_file_location("viomi_native_mrpt_pinned",target)
        if spec is None or spec.loader is None:
            raise RuntimeError("Cannot load pinned reference decoder")
        cls.decoder=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.decoder)

    def sample(self):
        return {
            "log/customer_map_list_path.plan":list_maps(),
            "log/scheme_data.info5":make_scheme(),
            "log/scheme_data.info7":make_scheme(1),
            "log/carto_slam.data":make_grid(),
        }

    def test_discovers_two_independent_maps_and_room_counts(self):
        snapshot=self.sample()
        result=catalogue.decoded_catalogue(snapshot,self.decoder)
        self.assertEqual(result["native_map_count"],2)
        self.assertEqual([x["map_id"] for x in result["maps"]],[5,7])
        self.assertEqual([x["observed_native_room_records"] for x in result["maps"]],[1,1])
        self.assertEqual([x["status"] for x in result["maps"]],
                         ["qualified_read_only","qualified_read_only"])
        self.assertNotEqual(result["maps"][0]["source_identity_sha256"],
                            result["maps"][1]["source_identity_sha256"])
        self.assertEqual(result["maps"][0]["grid_width"],4)
        self.assertTrue(result["maps"][0]["source_is_active_catalogue_map"])
        self.assertFalse(result["maps"][1]["source_is_active_catalogue_map"])
        self.assertFalse(result["device_map_write_authorized"])
        self.assertFalse(result["editor_capabilities"]["split_native_room"])
        self.assertFalse(result["editor_capabilities"]["commit_native_map"])
        self.assertNotIn("private-synthetic",str(result))

    def test_new_supported_map_is_discovered_without_editing_code(self):
        sample=self.sample()
        sample["log/customer_map_list_path.plan"]=list_maps((5,7,9))
        sample["log/scheme_data.info9"]=make_scheme(2)
        result=catalogue.decoded_catalogue(sample,self.decoder)
        self.assertEqual(result["native_map_count"],3)
        self.assertEqual([x["map_id"] for x in result["maps"]],[5,7,9])
        self.assertTrue(all(x["status"]=="qualified_read_only" for x in result["maps"]))
        self.assertTrue(all(not x["native_edit_supported"] for x in result["maps"]))

    def test_editing_one_scheme_changes_only_that_map_identity(self):
        snapshot=self.sample()
        old=catalogue.decoded_catalogue(snapshot,self.decoder)
        # Entire catalogue hash is part of both per-map identities, so changes
        # to a scheme alone must affect only its own map's identity.
        snapshot["log/scheme_data.info7"]=make_scheme(3)
        new=catalogue.decoded_catalogue(snapshot,self.decoder)
        self.assertEqual(old["maps"][0]["source_identity_sha256"],
                         new["maps"][0]["source_identity_sha256"])
        self.assertNotEqual(old["maps"][1]["source_identity_sha256"],
                            new["maps"][1]["source_identity_sha256"])
        self.assertEqual(old["maps"][0]["scheme_sha256"],new["maps"][0]["scheme_sha256"])
        self.assertNotEqual(old["maps"][1]["scheme_sha256"],new["maps"][1]["scheme_sha256"])

    def test_missing_or_unrecognized_scheme_blocks_only_its_map(self):
        sample=self.sample()
        del sample["log/scheme_data.info7"]
        report=catalogue.decoded_catalogue(sample,self.decoder)
        self.assertEqual(report["maps"][0]["status"],"qualified_read_only")
        self.assertEqual(report["maps"][1]["status"],"unqualified_read_only")
        self.assertIn("missing_native_scheme",report["maps"][1]["issues"])

    def test_unqualified_schema_and_room_area_count_never_authorize_edit(self):
        sample=self.sample()
        sample["log/scheme_data.info7"]=make_scheme(1,2)
        report=catalogue.decoded_catalogue(sample,self.decoder)
        self.assertIn("scheme_area_room_count_mismatch",report["maps"][1]["issues"])
        sample["log/scheme_data.info7"]=make_scheme(1).replace(b"CSchemeData\x01",b"CSchemeData\x02",1)
        report=catalogue.decoded_catalogue(sample,self.decoder)
        self.assertIn("unsupported_native_scheme_grammar",report["maps"][1]["issues"])
        self.assertFalse(report["maps"][1]["native_edit_supported"])

    def test_active_grid_mismatch_blocks_active_map(self):
        sample=self.sample()
        sample["log/carto_slam.data"]=make_grid(4)
        report=catalogue.decoded_catalogue(sample,self.decoder)
        self.assertIn("active_scheme_slam_grid_mismatch",report["maps"][0]["issues"])
        self.assertEqual(report["maps"][1]["status"],"qualified_read_only")

    def test_unmatched_scheme_never_silently_adopted(self):
        sample=self.sample()
        sample["log/scheme_data.info333"]=make_scheme(9)
        report=catalogue.decoded_catalogue(sample,self.decoder)
        self.assertIn("orphan_native_scheme",report["maps"][0]["issues"])
        self.assertIn("orphan_native_scheme",report["maps"][1]["issues"])
        self.assertFalse(report["maps"][0]["native_edit_supported"])

    def test_snapshot_rejects_bad_names_and_identity_collision(self):
        sample=self.sample()
        sample["log/../scheme_data.info5"]=make_scheme()
        with self.assertRaises(ValueError):
            catalogue.decoded_catalogue(sample,self.decoder)
        sample=self.sample()
        sample["log/scheme_data.info05"]=sample["log/scheme_data.info5"]
        with self.assertRaises(ValueError):
            catalogue.decoded_catalogue(sample,self.decoder)

    def test_no_network_or_robot_calls(self):
        script=Path(catalogue.__file__).read_text()
        for token in ("import socket","import requests","urllib.request",
                      "subprocess","ssh","vacuum.start",
                      "os.replace(", "open("):
            self.assertNotIn(token,script)


if __name__=="__main__":
    unittest.main()

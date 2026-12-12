#!/usr/bin/env python3
"""Synthetic read-only native room↔area archive audit, no device/HA access."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import unittest

import audit_saved_room_binding as audit
import customer_map_codec as customers
import native_area_codec as native_areas
import native_scheme_container as schemes
from test_native_area_codec import load_pinned
from test_native_map_catalogue import make_grid
from test_native_room_binding import fixture


def private_files(multiple=False):
    first,scheme=fixture()
    blob=customers.encode(customers.MapList(0,first,(first,)))
    files={
        "log/customer_map_list_path.plan":blob,
        "log/scheme_data.info111":schemes.encode(scheme),
        "log/carto_slam.data":make_grid(),
    }
    if multiple:
        second=replace(first,map_id=222,name_bytes=b"Other private floor")
        other=replace(scheme,grid_raw=make_grid(2))
        files["log/customer_map_list_path.plan"]=customers.encode(
            customers.MapList(0,first,(first,second)))
        files["log/scheme_data.info222"]=schemes.encode(other)
    return files


class FakeBackend:
    def __init__(self):
        self.calls=[]
        self.broken=False

    def read_household_floor(self,slot):
        self.calls.append(slot)
        if slot=="pietro" and self.broken:
            raise OSError("Private coordinate and map id deliberately hidden")
        return {"archive":"private"},{"identity":"private"},private_files()


class BindingAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def test_real_native_codec_and_room_binding_on_synthetic_archive(self):
        report=audit.inspect_files(private_files(),self.mrpt)
        self.assertTrue(report["all_room_area_links_corroborated"])
        self.assertEqual(report["map_count"],1)
        self.assertEqual(report["maps"][0]["room_count"],2)
        self.assertEqual(report["maps"][0]["matched_count"],2)
        self.assertEqual(report["maps"][0]["boundary_point_count"],2)
        self.assertTrue(report["maps"][0]["all_anchors_corroborated"])
        self.assertTrue(report["maps"][0]["all_native_plan_references_known"])
        self.assertFalse(report["maps"][0]["native_edit_supported"])
        self.assertNotIn("private",repr(report))
        self.assertNotIn("111",repr(report))

    def test_map_agnostic_checks_on_a_second_new_scheme(self):
        result=audit.inspect_files(private_files(multiple=True),self.mrpt)
        self.assertTrue(result["all_room_area_links_corroborated"])
        self.assertEqual(result["map_count"],2)
        self.assertEqual([x["matched_count"] for x in result["maps"]],[2,2])
        self.assertNotIn("222",repr(result))

    def test_mismatch_refused_without_claiming_native_write(self):
        src=private_files()
        plan=customers.decode(src["log/customer_map_list_path.plan"])
        wrong=replace(plan.current,
                      rooms=(plan.current.rooms[0],
                             replace(plan.current.rooms[1],center_bits=b"\0"*8)))
        src["log/customer_map_list_path.plan"]=customers.encode(
            customers.MapList(plan.flag_4,wrong,(wrong,)))
        result=audit.inspect_files(src,self.mrpt)
        self.assertFalse(result["all_room_area_links_corroborated"])
        self.assertEqual(result["maps"][0]["status"],"binding_unqualified")
        self.assertEqual(result["maps"][0]["matched_count"],0)
        self.assertFalse(result["native_edit_supported"])

    def test_missing_source_scheme_refuses_binding(self):
        src=private_files()
        del src["log/scheme_data.info111"]
        result=audit.inspect_files(src,self.mrpt)
        self.assertFalse(result["all_room_area_links_corroborated"])
        self.assertEqual(result["maps"][0]["status"],"source_unqualified")
        self.assertFalse(result["native_edit_supported"])

    def test_aggregate_two_real_archives_and_redact_exceptions(self):
        backend=FakeBackend()
        report=audit.run(floor="both",backend=backend,decoder=self.mrpt)
        self.assertTrue(report["all_floor_links_corroborated"])
        self.assertEqual(backend.calls,["parter","pietro"])
        self.assertFalse(report["robot_accessed"])
        self.assertFalse(report["firmware_native_room_add_or_split_supported"])
        raw=json.dumps(report,ensure_ascii=False)
        self.assertNotIn("scheme_data.info",raw)
        self.assertNotIn("native_room_ids",raw)
        backend.broken=True
        failure=audit.run(floor="both",backend=backend,decoder=self.mrpt)
        self.assertFalse(failure["all_floor_links_corroborated"])
        self.assertEqual(failure["floors"][1]["status"],"unqualified_snapshot")
        self.assertNotIn("Private coordinate and map id deliberately hidden",json.dumps(failure))

    def test_unknown_floor_never_read(self):
        backend=FakeBackend()
        with self.assertRaises(ValueError):
            audit.run(floor="../floor",backend=backend,decoder=self.mrpt)
        self.assertEqual(backend.calls,[])

    def test_no_external_write_or_robot_commands(self):
        code=Path(audit.__file__).read_text()
        for bad in ("subprocess","paramiko","import socket",
                    "requests.get","set_map(","vacuum.start",
                    "os.replace(","shutil.copy","mkfs"):
            self.assertNotIn(bad,code)


if __name__=="__main__":
    unittest.main()

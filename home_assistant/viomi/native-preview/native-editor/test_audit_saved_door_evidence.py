#!/usr/bin/env python3
"""Synthetic, privacy-safe native door evidence archive tests, no robot."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import unittest

import audit_saved_door_evidence as audit
import customer_map_codec as customers
import native_area_codec as areas
import native_scheme_container as schemes
from test_native_area_codec import load_pinned
from test_native_map_catalogue import make_grid
from test_native_room_binding import fixture
from test_native_door_evidence import door


def samples(multiple=False,invalid=False):
    first,scheme=fixture()
    a,b=scheme.native_areas
    d=door()
    scheme=replace(scheme,native_areas=(replace(a,doors=(d,)),
                                        replace(b,doors=(d,))),
                   native_doors=(d,))
    if invalid:
        bad=bytearray(d)
        bad[1+len(b"CCandidateDoor")]=9
        scheme=replace(scheme,native_areas=(replace(a,doors=(bytes(bad),)),
                                            replace(b,doors=(d,))))
    result={
        "log/customer_map_list_path.plan":
            customers.encode(customers.MapList(0,first,(first,))),
        "log/scheme_data.info111":schemes.encode(scheme),
        "log/carto_slam.data":make_grid(),
    }
    if multiple:
        other=replace(first,map_id=222,name_bytes=b"second private")
        second=replace(scheme,grid_raw=make_grid(2))
        result["log/customer_map_list_path.plan"]=customers.encode(
            customers.MapList(0,first,(first,other)))
        result["log/scheme_data.info222"]=schemes.encode(second)
    return result


class FakeBackend:
    def __init__(self):
        self.fail=False
        self.calls=[]
    def read_household_floor(self,slot):
        self.calls.append(slot)
        if self.fail and slot=="pietro":
            raise ValueError("private map 123444 and coordinate (3.4,1.2)")
        return {},{"private":"not for output"},samples()


class DoorAuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def test_native_door_evidence_is_structural_only(self):
        report=audit.inspect_files(samples(),self.mrpt)
        self.assertTrue(report["all_door_structures_recognized"])
        self.assertEqual(report["map_count"],1)
        self.assertEqual(report["maps"][0]["area_candidate_doors"],2)
        self.assertEqual(report["maps"][0]["scheme_candidate_doors"],1)
        self.assertEqual(report["maps"][0]["exact_byte_repeat_groups_across_areas"],1)
        self.assertFalse(report["native_id_allocation_known"])
        self.assertFalse(report["firmware_native_room_edit_supported"])
        raw=json.dumps(report,ensure_ascii=False)
        self.assertNotIn("second private",raw)
        self.assertNotIn("native_room_id",raw)

    def test_new_map_needs_no_floor_or_k11_hardcode(self):
        report=audit.inspect_files(samples(multiple=True),self.mrpt)
        self.assertTrue(report["all_door_structures_recognized"])
        self.assertEqual(report["map_count"],2)
        self.assertEqual([x["area_candidate_doors"] for x in report["maps"]],[2,2])
        self.assertFalse(report["firmware_native_room_edit_supported"])

    def test_invalid_door_refuses_the_affected_map(self):
        # The stricter full scheme codec may reject a malformed candidate door
        # before the profile is even invoked; both outcomes fail closed.
        report=audit.inspect_files(samples(invalid=True),self.mrpt)
        self.assertFalse(report["all_door_structures_recognized"])
        self.assertIn(report["maps"][0]["status"],("source_unqualified","door_structure_unqualified"))
        self.assertFalse(report["maps"][0]["firmware_native_room_edit_supported"])

    def test_aggregate_read_only_both_floor_archives(self):
        backend=FakeBackend()
        report=audit.run(floor="both",backend=backend,decoder=self.mrpt)
        self.assertTrue(report["all_floors_door_structures_recognized"])
        self.assertEqual(backend.calls,["parter","pietro"])
        self.assertEqual(report["robot_commands"],0)
        self.assertFalse(report["existing_files_modified"])
        self.assertFalse(report["robot_accessed"])
        self.assertFalse(report["firmware_native_room_edit_supported"])
        backend.fail=True
        failure=audit.run(floor="both",backend=backend,decoder=self.mrpt)
        self.assertFalse(failure["all_floors_door_structures_recognized"])
        self.assertEqual(failure["floors"][1]["issue_type"],"ValueError")
        self.assertNotIn("private map 123444",json.dumps(failure))

    def test_unknown_floor_refused_without_any_read(self):
        backend=FakeBackend()
        with self.assertRaises(ValueError):
            audit.run(floor="parter/../pietro",backend=backend,decoder=self.mrpt)
        self.assertEqual(backend.calls,[])

    def test_scripts_have_no_device_write_or_shell_actions(self):
        code=Path(audit.__file__).read_text()
        for forbidden in ("subprocess","paramiko","import socket",
                          "requests.get","set_map(","vacuum.start",
                          "os.replace(","shutil.copy","mkfs"):
            self.assertNotIn(forbidden,code)


if __name__=="__main__":
    unittest.main()

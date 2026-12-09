#!/usr/bin/env python3
"""Synthetic candidate door observations (no private geometry / robot)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import unittest

import native_door_evidence as evidence
from test_native_area_codec import load_pinned
from test_native_room_binding import fixture,pose
from test_native_map_catalogue import obj,u


def door(a=(0.5,0.5),b=(0.5,1.5),values=(10,11,0,1,1)):
    return obj("CCandidateDoor",0,
               u("7B5i2B",0,1,0,1,0,1,0,*values,6,7)+
               pose(*a)+pose(*b))


class TestNativeDoors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def test_exact_native_door_repeated_on_distinct_room_areas(self):
        plan,scheme=fixture()
        same=door()
        a,b=scheme.native_areas
        scheme=replace(scheme,native_areas=(
            replace(a,doors=(same,)),
            replace(b,doors=(same,))),
            native_doors=(same,))
        report=evidence.profile(plan,scheme,self.mrpt)
        self.assertEqual(report["area_candidate_door_records"],2)
        self.assertEqual(report["scheme_candidate_door_records"],1)
        self.assertEqual(report["areas_with_candidate_doors"],2)
        self.assertEqual(report["exact_door_pattern_repeats_between_areas"],1)
        self.assertEqual(report["endpoint_geometry_repeat_groups_between_areas"],1)
        self.assertGreaterEqual(
            report["candidate_integer_fields_matching_existing_room_id_count"],2)
        self.assertTrue(report["observed_room_ids_unique"])
        self.assertTrue(report["verified_room_area_correspondence"])
        self.assertFalse(report["native_id_allocation_known"])
        self.assertFalse(report["candidate_door_adjacency_semantics_known"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertNotIn("0.5",str(report))
        self.assertNotIn("room_id:",str(report))

    def test_same_geometry_with_different_flags_is_only_hypothesis(self):
        plan,scheme=fixture()
        a,b=scheme.native_areas
        d1=door(values=(11,12,100,0,0))
        d2=door(values=(2,3,200,0,0))
        scheme=replace(scheme,native_areas=(
            replace(a,doors=(d1,)),
            replace(b,doors=(d2,))))
        summary=evidence.profile(plan,scheme,self.mrpt)
        self.assertEqual(summary["exact_door_pattern_repeats_between_areas"],0)
        self.assertEqual(summary["endpoint_geometry_repeat_groups_between_areas"],1)
        self.assertFalse(summary["native_room_creation_supported"])

    def test_reverse_endpoint_order_correlates_without_proving_adjacent(self):
        plan,scheme=fixture()
        a,b=scheme.native_areas
        d1=door(a=(.5,.5),b=(.5,1.5))
        d2=door(a=(.5,1.5),b=(.5,.5))
        scheme=replace(scheme,native_areas=(
            replace(a,doors=(d1,)),replace(b,doors=(d2,))))
        summary=evidence.profile(plan,scheme,self.mrpt)
        self.assertEqual(summary["endpoint_geometry_repeat_groups_between_areas"],1)
        self.assertEqual(summary["exact_door_pattern_repeats_between_areas"],0)

    def test_no_door_is_valid_but_no_allocation_permission(self):
        plan,scheme=fixture()
        summary=evidence.profile(plan,scheme,self.mrpt)
        self.assertEqual(summary["areas_without_candidate_doors"],2)
        self.assertEqual(summary["area_candidate_door_records"],0)
        self.assertEqual(summary["scheme_candidate_door_records"],0)
        self.assertFalse(summary["native_room_creation_supported"])

    def test_unknown_door_version_and_truncation_are_refused(self):
        plan,scheme=fixture()
        bad=bytearray(door())
        bad[1+len(b"CCandidateDoor")]=9
        a,b=scheme.native_areas
        for data in (bytes(bad),door()[:-1],door()+b"\0"):
            changed=replace(scheme,native_areas=(
                replace(a,doors=(data,)),b))
            with self.assertRaises((ValueError,TypeError)):
                evidence.profile(plan,changed,self.mrpt)

    def test_unknown_cleaning_plan_room_is_not_a_valid_supported_state(self):
        plan,scheme=fixture()
        cp=replace(plan.plans[0],rooms=(
            replace(plan.rooms[0],field_4=244),))
        plan=replace(plan,plans=(cp,))
        status=evidence.profile(plan,scheme,self.mrpt)
        self.assertFalse(status["all_cleaning_plan_room_refs_known"])
        self.assertFalse(status["native_id_allocation_known"])

    def test_no_io_or_robot_write_actions(self):
        script=Path(evidence.__file__).read_text()
        for forbidden in ("open(", "subprocess","import socket",
                          "paramiko","urllib.request","requests.get",
                          "vacuum.start","set_map(","os.replace("):
            self.assertNotIn(forbidden,script)


if __name__=="__main__":
    unittest.main()

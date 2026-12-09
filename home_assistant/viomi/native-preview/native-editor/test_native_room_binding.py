#!/usr/bin/env python3
"""Independent synthetic native room↔area evidence for arbitrary V8 maps.

No household ZIP/PNG, no device access, no firmware writes.
Uses SHA-pinned native_mrpt.py from the verified GitHub CI download.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import unittest

import customer_map_codec as customers
import native_area_codec as areas
import native_room_binding as binding
import native_scheme_container as schemes
from test_native_area_codec import load_pinned
from test_native_map_catalogue import make_grid,obj,u


def pose(x,y):
    # This independent fixture intentionally uses CPose2D v1 double, while
    # CCleanRoom center_bits use two float32 values.
    return obj("CRobotPose2D",0,obj("CPose2D",1,u("3d",x,y,0.2)))


def room(rid,x,y):
    return customers.Room(rid,1,b"private-fixture",0,u("2f",x,y))


def area(index,rid,cell_x,cell_y,x,y):
    p=pose(x,y)
    return areas.Area(
        two_fields_raw=u("2I",index,rid),
        anchor_pose=p,
        pose_groups=((p,),(),()),
        doors=(),integer_blocks=(b"",b""),
        packed_cells=u("hhb",cell_x,cell_y,1),
    )


def fixture():
    # 4x4 grid in [-2,+2]², resolution 1 metre.
    # Area list order intentionally differs from native room array order:
    # IDs must be mapped through (area index, room ID), not by position.
    first=room(10,-.5,-.5)
    second=room(11,.5,.5)
    clean=customers.CleaningPlan(9,b"Plan",0,(),(second,))
    plan=customers.MapPlan(1,111,b"Ground",0,0,9,
                           (first,second),(clean,))
    a0=area(0,10,1,1,-.5,-.5)
    a1=area(1,11,2,2,.5,.5)
    rawgrid=make_grid()
    opaque=pose(0,0)
    scheme=schemes.Scheme(u("2I",0,0),rawgrid,opaque,opaque,(),
                          (a1,a0),(),(),())
    return plan,scheme


class BindingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def test_invariant_room_ids_anchors_and_packed_boundaries(self):
        plan,scheme=fixture()
        matched=binding.match(plan,scheme,self.mrpt)
        self.assertEqual(len(matched.records),2)
        self.assertEqual([x.room_id for x in matched.records],[10,11])
        self.assertEqual([x.area_index for x in matched.records],[0,1])
        self.assertEqual(matched.anchor_verified_count,2)
        self.assertEqual(matched.corroborated_boundary_point_count,2)
        self.assertEqual(matched.packed_boundary_record_count,2)
        self.assertTrue(matched.cleaning_plan_rooms_reference_known_ids)
        summary=binding.privacy_summary(matched)
        self.assertFalse(summary["firmware_native_room_edit_supported"])
        self.assertFalse(summary["new_native_room_semantics_verified"])
        self.assertTrue(summary["all_reference_anchors_corroborated"])
        self.assertTrue(summary["no_device_commands"])
        self.assertNotIn("private-fixture",str(summary))

    def test_native_codec_roundtrip_and_rebinding(self):
        plan,scheme=fixture()
        raw_list=customers.encode(customers.MapList(0,plan,(plan,)))
        raw_scheme=schemes.encode(scheme)
        decoded_plan=customers.verified_roundtrip(raw_list).current
        decoded_scheme=schemes.verified_roundtrip(raw_scheme,self.mrpt)
        result=binding.match(decoded_plan,decoded_scheme,self.mrpt)
        self.assertEqual([x.room_id for x in result.records],[10,11])
        self.assertFalse(result.native_edit_supported)

    def test_more_rooms_supported_without_fixed_k11_identity(self):
        plan,scheme=fixture()
        third=room(77,1.5,-1.5)
        entry=area(2,77,3,0,1.5,-1.5)
        plan=replace(plan,rooms=plan.rooms+(third,))
        scheme=replace(scheme,native_areas=scheme.native_areas+(entry,))
        result=binding.match(plan,scheme,self.mrpt)
        self.assertEqual([x.room_id for x in result.records],[10,11,77])
        self.assertEqual(result.native_room_count,3)

    def test_unknown_room_id_anchor_grid_and_packed_record_refused(self):
        plan,scheme=fixture()
        original=scheme.native_areas[0]
        variations=[
            replace(original,two_fields_raw=u("2I",1,22)),
            replace(original,two_fields_raw=u("2I",0,11)),
            replace(original,anchor_pose=pose(.7,.5)),
            replace(original,pose_groups=((pose(.4,.4),),(),())),
            replace(original,packed_cells=u("hhb",3,3,1)),
            replace(original,packed_cells=b""),
        ]
        for changed in variations:
            with self.subTest(two_fields=changed.two_fields_raw.hex(),
                              packed_length=len(changed.packed_cells)):
                revised=replace(scheme,native_areas=(changed,scheme.native_areas[1]))
                with self.assertRaises((ValueError,TypeError)):
                    binding.match(plan,revised,self.mrpt)

    def test_duplicate_catalogue_room_id_and_incomplete_area_index_refused(self):
        plan,scheme=fixture()
        duplicate=replace(plan,rooms=(plan.rooms[0],plan.rooms[0]))
        with self.assertRaises(ValueError):
            binding.match(duplicate,scheme,self.mrpt)
        wrong=replace(scheme,native_areas=(scheme.native_areas[0],))
        with self.assertRaises(ValueError):
            binding.match(plan,wrong,self.mrpt)

    def test_unknown_cleaning_plan_room_is_diagnostic_not_write_permission(self):
        plan,scheme=fixture()
        unknown=replace(plan.plans[0],rooms=(room(90,1,1),))
        plan=replace(plan,plans=(unknown,))
        result=binding.match(plan,scheme,self.mrpt)
        self.assertFalse(result.cleaning_plan_rooms_reference_known_ids)
        self.assertFalse(result.native_edit_supported)

    def test_corrupted_grid_identity_fails_closed(self):
        plan,scheme=fixture()
        invalid=replace(scheme,grid_raw=scheme.grid_raw[:-1])
        with self.assertRaises((ValueError,TypeError)):
            binding.match(plan,invalid,self.mrpt)

    def test_module_has_no_external_io_or_robot_actions(self):
        source=Path(binding.__file__).read_text()
        for item in ("subprocess","paramiko","urllib.request","import socket",
                     "import requests","call_service(", "open(", "os.replace(",
                     "vacuum.start","set_map("):
            self.assertNotIn(item,source)


if __name__=="__main__":
    unittest.main()

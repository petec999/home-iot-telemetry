#!/usr/bin/env python3
"""Synthetic native one-map split diff guard; NO real archive or device writes.

Two synthetic native maps, arbitrary room IDs, no hardcoded floor names.
A candidate is already constructed in memory for test-only purposes;
the validator never generates a native split and NEVER authorizes writes.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import unittest

import customer_map_codec as customers
import native_area_codec as areas
import native_scheme_container as schemes
import native_delta_guard as guard
from test_native_area_codec import load_pinned
from test_native_map_catalogue import make_grid,u
from test_native_room_binding import fixture,room,pose,area


def id_of(area_record):
    return struct.unpack("<2I",area_record.two_fields_raw)[1]


def fixture_files(target=111):
    first,scheme=fixture()
    # Existing K10 room has TWO packed boundary cells, both fully
    # corroborated by the matching pose group.
    old=next(x for x in scheme.native_areas if id_of(x)==10)
    source=replace(old,
       pose_groups=((pose(-.5,-.5),pose(1.5,-1.5)),(),()),
       packed_cells=u("hhb",1,1,1)+u("hhb",3,0,1))
    original=replace(scheme,native_areas=tuple(
        source if id_of(x)==10 else x for x in scheme.native_areas))
    other=replace(first,map_id=222,name_bytes=b"Different native map")
    other_scheme=replace(original,grid_raw=make_grid(2))
    maplist=customers.MapList(0,first,(first,other))
    files={
       "log/customer_map_list_path.plan":customers.encode(maplist),
       "log/scheme_data.info111":schemes.encode(original),
       "log/scheme_data.info222":schemes.encode(other_scheme),
       "log/carto_slam.data":make_grid(),
    }
    candidate={k:v for k,v in files.items()}
    new_room=room(77,1.5,-1.5)
    new_area=area(2,77,3,0,1.5,-1.5)
    old_source=replace(source,
        pose_groups=((pose(-.5,-.5),),(),()),
        packed_cells=u("hhb",1,1,1))
    # Source area remains the original index/ID. New area is appended.
    target_source=original if target==111 else other_scheme
    after=replace(target_source,native_areas=tuple(
        old_source if id_of(x)==10 else x for x in target_source.native_areas)+(new_area,))
    modified=replace(first if target==111 else other,
                     rooms=(first if target==111 else other).rooms+(new_room,))
    candidate["log/scheme_data.info"+str(target)]=schemes.encode(after)
    if target==111:
        updated=customers.MapList(0,modified,(modified,other))
    else:
        updated=customers.MapList(0,first,(first,modified))
    candidate["log/customer_map_list_path.plan"]=customers.encode(updated)
    return files,candidate


class OfflineDeltaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def test_split_candidate_changes_only_active_native_map(self):
        src,candidate=fixture_files()
        report=guard.evaluate(src,candidate,111,10,self.mrpt)
        self.assertTrue(report["only_one_native_map_modified"])
        self.assertTrue(report["other_maps_bitwise_unchanged"])
        self.assertTrue(report["source_packed_boundary_records_conserved"])
        self.assertEqual(report["native_room_and_area_counts_incremented_by"],1)
        self.assertEqual(report["new_native_room_record_count"],3)
        self.assertTrue(report["native_binding_revalidated"])
        self.assertFalse(report["firmware_native_room_split_supported"])
        self.assertFalse(report["firmware_write_authorized"])
        self.assertFalse(report["navigation_actions_allowed"])
        self.assertNotIn("111",repr(report))
        self.assertNotIn("10",repr(report))

    def test_works_identically_on_other_inactive_map(self):
        src,candidate=fixture_files(target=222)
        result=guard.evaluate(src,candidate,222,10,self.mrpt)
        self.assertTrue(result["only_one_native_map_modified"])
        self.assertTrue(result["active_map_identity_preserved"])
        self.assertFalse(result["firmware_write_authorized"])
        self.assertEqual(src["log/scheme_data.info111"],candidate["log/scheme_data.info111"])

    def test_refuse_tampering_with_other_map_or_slam_grid(self):
        src,candidate=fixture_files()
        changed=dict(candidate)
        changed["log/scheme_data.info222"]=bytes(candidate["log/scheme_data.info222"])+b"0"
        with self.assertRaises((ValueError,TypeError)):
            guard.evaluate(src,changed,111,10,self.mrpt)
        changed=dict(candidate)
        changed["log/carto_slam.data"]=make_grid(5)
        with self.assertRaises((ValueError,TypeError)):
            guard.evaluate(src,changed,111,10,self.mrpt)

    def test_refuse_change_in_another_native_room(self):
        src,candidate=fixture_files()
        cm=customers.decode(candidate["log/customer_map_list_path.plan"])
        wrong=replace(cm.maps[0],rooms=(cm.maps[0].rooms[0],
              replace(cm.maps[0].rooms[1],name_bytes=b"tampered"),
              cm.maps[0].rooms[2]))
        changed=dict(candidate)
        changed["log/customer_map_list_path.plan"]=customers.encode(
            replace(cm,current=wrong,maps=(wrong,cm.maps[1])))
        with self.assertRaises((ValueError,TypeError)):
            guard.evaluate(src,changed,111,10,self.mrpt)

    def test_refuse_source_boundary_loss_even_when_area_bindings_pass(self):
        src,candidate=fixture_files()
        scheme=schemes.decode(candidate["log/scheme_data.info111"],self.mrpt)
        # Keep new area structurally valid but change one packed boundary flag.
        wrong=tuple(replace(x,packed_cells=u("hhb",3,0,2))
                    if id_of(x)==77 else x for x in scheme.native_areas)
        changed=dict(candidate)
        changed["log/scheme_data.info111"]=schemes.encode(replace(scheme,native_areas=wrong))
        with self.assertRaises((ValueError,TypeError)):
            guard.evaluate(src,changed,111,10,self.mrpt)

    def test_refuse_reusing_room_id_and_inconsistent_active_mirror(self):
        src,candidate=fixture_files()
        customer=customers.decode(candidate["log/customer_map_list_path.plan"])
        wrong=replace(customer.maps[0],rooms=customer.maps[0].rooms[:-1]+
                      (replace(customer.maps[0].rooms[-1],field_4=10),))
        changed=dict(candidate)
        changed["log/customer_map_list_path.plan"]=customers.encode(replace(
            customer,current=wrong,maps=(wrong,customer.maps[1])))
        with self.assertRaises((ValueError,TypeError)):
            guard.evaluate(src,changed,111,10,self.mrpt)
        changed=dict(candidate)
        changed["log/customer_map_list_path.plan"]=customers.encode(
            replace(customer,current=customers.decode(
                src["log/customer_map_list_path.plan"]).current))
        with self.assertRaises((ValueError,TypeError)):
            guard.evaluate(src,changed,111,10,self.mrpt)

    def test_refuse_unknown_or_wrong_source_selection(self):
        src,candidate=fixture_files()
        for map_id,room_id in ((0,10),(111,255),(333,10)):
            with self.subTest(mid=map_id,rid=room_id):
                with self.assertRaises((ValueError,TypeError)):
                    guard.evaluate(src,candidate,map_id,room_id,self.mrpt)

    def test_no_external_file_write_or_robot_command(self):
        source=Path(guard.__file__).read_text()
        for token in ("import subprocess","paramiko","urllib.request",
                      "import socket","requests.get","set_map(",
                      "vacuum.start","open(","os.replace("):
            self.assertNotIn(token,source)


if __name__=="__main__":
    unittest.main()

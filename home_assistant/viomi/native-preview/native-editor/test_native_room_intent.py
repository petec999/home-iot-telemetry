#!/usr/bin/env python3
"""Synthetic drawn-line -> native CCleanRoom boundary preview, not robot."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import unittest

import native_frame_registration as frames
import native_room_intent as intent
import native_map_catalogue as catalogue
import native_scheme_container as schemes
from test_native_area_codec import load_pinned
from test_native_split_rpc_preview import native_files


SCREEN=((5.0,5.0),(25.0,-5.0),(0.0,10.0),(10.0,20.0),(18.0,8.0))


class NativeRoomIntentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def fixture(self):
        files=native_files()
        identity=catalogue.decoded_catalogue(
            files,self.mrpt)["maps"][0]["source_identity_sha256"]
        frame=frames.NativeFrame(4,4,(-2,2,-2,2,1),identity)
        witnesses=tuple(frames.Witness(
            point,(point[0]/10+1,point[1]/10+1),identity)
            for point in SCREEN)
        return files,identity,frames.qualify(frame,witnesses,identity)

    def test_correct_native_room_snapping_for_any_map_identity(self):
        files,identity,registration=self.fixture()
        result=intent.preview(
            files,self.mrpt,registration,111,10,
            (5.0,5.0),(25.0,-5.0),identity)
        self.assertEqual(result.native_boundary_indices,(0,1))
        self.assertEqual(result.native_grid_endpoints,
                         ((1.5,1.5),(3.5,.5)))
        self.assertEqual(result.private_rpc_preview.sample_wire_payload,{
            "lang":"en","mapID":111,
            "pointArr":[[1,"-0.5_-0.5","1.5_-1.5"]],
            "roomID":10,"type":1,
        })
        report=intent.privacy_summary(result)
        self.assertTrue(report["rendered_to_native_grid_registered"])
        self.assertTrue(report["both_endpoint_snaps_correspond_to_native_room_boundary"])
        self.assertFalse(report["native_room_split_geometry_verified"])
        self.assertFalse(report["vendor_coordinate_transform_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertEqual(report["robot_commands"],0)
        self.assertNotIn(identity,repr(report))
        self.assertNotIn("-0.5",repr(report))
        self.assertNotIn("111",repr(report))

    def test_wrong_native_room_and_off_boundary_line_refused(self):
        files,identity,registration=self.fixture()
        for room_id,first,last in (
            (11,(5.0,5.0),(25.0,-5.0)),
            (10,(10.,10.),(25.,-5.)),
            (10,(5.,5.),(20.,20.)),
            (10,(5.,5.),(600.,600.)),
        ):
            with self.subTest(room_id=room_id,first=first):
                with self.assertRaises((ValueError,TypeError)):
                    intent.preview(files,self.mrpt,registration,111,room_id,
                                   first,last,identity)

    def test_stale_registration_snapshot_or_wrong_map_refused(self):
        files,identity,registration=self.fixture()
        for changed_identity,mid in (("0"*64,111),(identity,222)):
            with self.assertRaises((ValueError,TypeError)):
                intent.preview(files,self.mrpt,registration,mid,10,
                               (5.0,5.0),(25.0,-5.0),changed_identity)
        forged=replace(registration,firmware_map_write_authorized=True)
        with self.assertRaises((ValueError,TypeError)):
            intent.preview(files,self.mrpt,forged,111,10,
                           (5.0,5.0),(25.0,-5.0),identity)

    def test_inconsistent_calibration_metadata_refused_by_intent(self):
        files,identity,registration=self.fixture()
        for forged in (replace(registration,witness_count=3),
                       replace(registration,held_out_count=99),
                       replace(registration,max_error_cells=float("nan")),
                       replace(registration,scale_a=float("inf"))):
            with self.subTest(forged=forged):
                with self.assertRaises((ValueError,TypeError)):
                    intent.preview(files,self.mrpt,forged,111,10,
                                   (5.,5.),(25.,-5.),identity)

    def test_ambiguous_duplicate_native_boundary_pose_refused(self):
        files,identity,registration=self.fixture()
        blob=files["log/scheme_data.info111"]
        scheme=schemes.decode(blob,self.mrpt)
        changed=[]
        for area in scheme.native_areas:
            if struct.unpack("<2I",area.two_fields_raw)[1]==10:
                modified=replace(area,pose_groups=(
                    area.pose_groups[0]+(area.pose_groups[0][0],),(),()))
                changed.append(modified)
            else:
                changed.append(area)
        files["log/scheme_data.info111"]=schemes.encode(
            replace(scheme,native_areas=tuple(changed)))
        new_identity=catalogue.decoded_catalogue(
            files,self.mrpt)["maps"][0]["source_identity_sha256"]
        changed_registration=replace(
            registration,identity=new_identity,
            frame=replace(registration.frame,
                          source_identity_sha256=new_identity))
        with self.assertRaises((ValueError,TypeError)):
            intent.preview(files,self.mrpt,changed_registration,111,10,
                           (5.0,5.0),(25.0,-5.0),new_identity)

    def test_missing_full_native_grid_registration_refused(self):
        files,identity,registration=self.fixture()
        forged=replace(registration,frame=replace(
            registration.frame,bounds=(-2,2,-3,1,1)))
        with self.assertRaises((ValueError,TypeError)):
            intent.preview(files,self.mrpt,forged,111,10,
                           (5.0,5.0),(25.0,-5.0),identity)

    def test_no_external_action_or_write_code(self):
        source=Path(intent.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell"):
            self.assertNotIn(bad,source)


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Synthetic map-agnostic rendered/native grid registration tests, no robot."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import math
import unittest

import native_frame_registration as native

KEY="a"*64
FRAME=native.NativeFrame(100,80,(0,100,0,80,1),KEY)
SCREEN=((20,20),(70,20),(20,65),(75,72),(40,49))


def fixture(transform):
    return tuple(native.Witness(
        (float(x),float(y)),tuple(map(float,transform(x,y))),KEY)
        for x,y in SCREEN)


class FrameRegistrationTest(unittest.TestCase):
    def test_scale_translation_with_two_independent_validation_points(self):
        points=fixture(lambda x,y:(x*.5+8,y*.5+4))
        status=native.qualify(FRAME,points,KEY)
        self.assertFalse(status.mirrored)
        self.assertEqual(status.witness_count,5)
        self.assertEqual(status.held_out_count,3)
        self.assertLess(status.max_error_cells,1e-8)
        out=native.native_cell(status,(35.0,41.0),expected_map_identity=KEY)
        self.assertAlmostEqual(out[0],25.5)
        self.assertAlmostEqual(out[1],24.5)
        preview=native.cut_preview(status,(20.0,20.0),(70.0,65.0),
                                   expected_map_identity=KEY)
        self.assertFalse(preview["vendor_coordinate_transform_verified"])
        self.assertFalse(preview["native_room_geometry_split_verified"])
        self.assertFalse(preview["firmware_map_write_authorized"])
        self.assertEqual(preview["robot_commands"],0)
        public=native.privacy_summary(status)
        self.assertTrue(public["native_grid_alignment_qualified"])
        self.assertFalse(public["vendor_point_arr_registration_verified"])
        self.assertNotIn(KEY,str(public))
        self.assertNotIn("25.5",str(public))

    def test_reflected_vertical_axis_and_rotated_map(self):
        for transform,mirrored in (
                (lambda x,y:(x*.5+8,-y*.5+70),True),
                (lambda x,y:(-y*.25+80,x*.25+10),False),
                (lambda x,y:(y*.5+9,x*.5+12),True)):
            with self.subTest(mirror=mirrored):
                status=native.qualify(FRAME,fixture(transform),KEY)
                self.assertEqual(status.mirrored,mirrored)
                self.assertLess(status.max_error_cells,1e-8)
                out=native.native_cell(status,(35.0,41.0),
                                       expected_map_identity=KEY)
                expected=transform(35.0,41.0)
                self.assertAlmostEqual(out[0],expected[0],places=8)
                self.assertAlmostEqual(out[1],expected[1],places=8)

    def test_stale_map_id_or_wrong_native_grid_is_refused(self):
        points=fixture(lambda x,y:(x*.5+8,y*.5+4))
        with self.assertRaises((ValueError,TypeError)):
            native.qualify(FRAME,points,"b"*64)
        with self.assertRaises((ValueError,TypeError)):
            native.qualify(replace(FRAME,source_identity_sha256="b"*64),
                           points,KEY)
        with self.assertRaises((ValueError,TypeError)):
            native.qualify(replace(FRAME,width=110),points,KEY)
        old=native.qualify(FRAME,points,KEY)
        with self.assertRaises((ValueError,TypeError)):
            native.native_cell(old,(25,25),expected_map_identity="b"*64)
        with self.assertRaises((ValueError,TypeError)):
            native.qualify(FRAME,points+(replace(points[0],
                                    source_identity_sha256="b"*64),),KEY)

    def test_duplicate_landmarks_do_not_count_as_independent_witnesses(self):
        points=fixture(lambda x,y:(x*.5+8,y*.5+4))
        # Four entries with only three distinct landmarks previously passed.
        for repeated in (points[:3]+(points[2],),
                         points[:3]+(replace(points[2],rendered=points[1].rendered),),
                         points[:3]+(replace(points[2],native_cell=points[1].native_cell),)):
            with self.subTest(repeated=repeated):
                with self.assertRaises((ValueError,TypeError)):
                    native.qualify(FRAME,repeated,KEY)

    def test_outlier_missing_holdout_and_collinear_refused(self):
        points=fixture(lambda x,y:(x*.5+8,y*.5+4))
        with self.assertRaises((ValueError,TypeError)):
            native.qualify(FRAME,points[:3],KEY)
        outlier=points[:-1]+(
            native.Witness(points[-1].rendered,
                           (points[-1].native_cell[0]+2,
                            points[-1].native_cell[1]),KEY),)
        with self.assertRaises((ValueError,TypeError)):
            native.qualify(FRAME,outlier,KEY)
        line=tuple(native.Witness((float(i),float(i)),
                                  (float(i)*.5+8,float(i)*.5+4),KEY)
                   for i in (0,10,20,30,40))
        with self.assertRaises((ValueError,TypeError)):
            native.qualify(FRAME,line,KEY)

    def test_cut_endpoint_outside_grid_or_too_short_is_refused(self):
        status=native.qualify(FRAME,fixture(lambda x,y:(x*.5+8,y*.5+4)),KEY)
        with self.assertRaises((ValueError,TypeError)):
            native.native_cell(status,(-100,0),expected_map_identity=KEY)
        with self.assertRaises((ValueError,TypeError)):
            native.cut_preview(status,(20.,20.),(22.,20.),
                               expected_map_identity=KEY)
        with self.assertRaises((ValueError,TypeError)):
            native.cut_preview(status,(20.,20.),(600.,600.),
                               expected_map_identity=KEY)

    def test_even_good_rendered_registration_never_promotes_to_vendor_rpc(self):
        points=fixture(lambda x,y:(x*.5+8,y*.5+4))
        status=native.qualify(FRAME,points,KEY)
        self.assertFalse(status.vendor_point_arr_registration_verified)
        self.assertFalse(status.actual_room_split_verified)
        self.assertFalse(status.firmware_map_write_authorized)
        forged=replace(status,firmware_map_write_authorized=True)
        with self.assertRaises((ValueError,TypeError)):
            native.native_cell(forged,(35,41),expected_map_identity=KEY)

    def test_replayed_or_mutated_registration_is_revalidated(self):
        status=native.qualify(FRAME,fixture(lambda x,y:(x*.5+8,y*.5+4)),KEY)
        variants=(
            replace(status,witness_count=3),
            replace(status,held_out_count=1),
            replace(status,max_error_cells=float("nan")),
            replace(status,max_error_cells=-0.01),
            replace(status,scale_a=float("nan")),
            replace(status,offset_x=float("inf")),
            replace(status,actual_room_split_verified=True),
            replace(status,frame=replace(status.frame,width=999)),
        )
        for forged in variants:
            with self.subTest(forged=forged):
                with self.assertRaises((ValueError,TypeError)):
                    native.native_cell(forged,(35,41),expected_map_identity=KEY)
                with self.assertRaises((ValueError,TypeError)):
                    native.privacy_summary(forged)

    def test_no_io_or_robot_write_imports(self):
        source=Path(native.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell"):
            self.assertNotIn(bad,source)


if __name__=="__main__":
    unittest.main()

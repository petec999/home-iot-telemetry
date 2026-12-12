#!/usr/bin/env python3
"""Independent synthetic tests of the pinned public Valetudo 3i frame math.

No real coordinates, cloud map, native MRPT identity, robot or network.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import math
import unittest

import threeirobotix_frame_reference as ref

KEY="a"*64
FRAME=ref.ImageFrame(200,100,5,KEY,12345)


class ThreeIRobotixReferenceTests(unittest.TestCase):
    def test_rectangular_image_uses_horizontal_half_width_for_both_axes(self):
        # From Valetudo ThreeIRobotixMapParser's public conversion formula:
        # x=200/100-((200/2)*5)/100=-3
        # y=(100*5-150)/100-((200/2)*5)/100=-1.5
        self.assertEqual(ref.reference_metric(
            FRAME,(200.,150.),expected_image_sha256=KEY),(-3.,-1.5))
        self.assertEqual(ref.reference_metric(
            FRAME,(0.,0.),expected_image_sha256=KEY),(-5.,0.))
        # A tempting "corrected" half-height would yield +1.0 here.
        self.assertNotEqual(ref.reference_metric(
            FRAME,(200.,150.),expected_image_sha256=KEY)[1],1.0)

    def test_roundtrip_independent_reference_coordinates(self):
        for point in ((0.,0.),(200.,150.),(999.,499.),(10.,250.)):
            with self.subTest(point=point):
                metric=ref.reference_metric(
                    FRAME,point,expected_image_sha256=KEY)
                image=ref.reference_image(
                    FRAME,metric,expected_image_sha256=KEY)
                self.assertAlmostEqual(image[0],point[0])
                self.assertAlmostEqual(image[1],point[1])

    def test_reference_line_is_never_an_arrange_room_payload(self):
        candidate=ref.private_line(
            FRAME,(200.,150.),(400.,150.),expected_image_sha256=KEY)
        self.assertEqual(candidate.reference_metric_points,
                         ((-3.,-1.5),(-1.,-1.5)))
        self.assertFalse(candidate.native_mrpt_to_3i_alignment_verified)
        self.assertFalse(candidate.stock_v8_point_arr_frame_verified)
        self.assertFalse(candidate.firmware_map_write_authorized)
        report=ref.public_summary(candidate)
        self.assertFalse(report["reference_vendor_map_id_equivalence_verified"])
        self.assertFalse(report["stock_v8_room_split_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertNotIn(str(FRAME.observed_vendor_map_id),repr(report))
        self.assertNotIn(KEY,repr(report))
        self.assertNotIn("-1.5",repr(report))
        self.assertNotIn("pointArr",repr(report))

    def test_stale_or_untrusted_image_metadata_rejected(self):
        variants=(replace(FRAME,width_pixels=True),
                  replace(FRAME,height_pixels=0),
                  replace(FRAME,pixel_size=0),
                  replace(FRAME,width_pixels=20000),
                  replace(FRAME,pixel_size=10001),
                  replace(FRAME,observed_vendor_map_id=0),
                  replace(FRAME,observed_vendor_map_id=True),
                  replace(FRAME,source_image_sha256="b"*64))
        for bad in variants:
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError,TypeError)):
                    ref.reference_metric(
                        bad,(200.,150.),expected_image_sha256=KEY)
        with self.assertRaises((ValueError,TypeError)):
            ref.reference_metric(FRAME,(200.,150.),
                                 expected_image_sha256="b"*64)

    def test_out_of_bounds_nonfinite_and_non_image_positions_rejected(self):
        for point in ((-1,150),(1000,150),(100,500),
                      (float("inf"),5),(float("nan"),1),
                      (None,1),[200,150]):
            with self.subTest(point=point):
                with self.assertRaises((ValueError,TypeError)):
                    ref.reference_metric(
                        FRAME,point,expected_image_sha256=KEY)
        with self.assertRaises((ValueError,TypeError)):
            ref.reference_image(
                FRAME,(1e6,0),expected_image_sha256=KEY)

    def test_short_cut_and_forged_permission_are_refused(self):
        with self.assertRaises((ValueError,TypeError)):
            ref.private_line(FRAME,(200.,150.),(205.,150.),
                             expected_image_sha256=KEY)
        good=ref.private_line(FRAME,(200.,150.),(400.,150.),
                              expected_image_sha256=KEY)
        for forged in (replace(good,firmware_map_write_authorized=True),
                       replace(good,native_mrpt_to_3i_alignment_verified=True),
                       replace(good,stock_v8_point_arr_frame_verified=True),
                       replace(good,native_customer_map_id_equivalence_verified=True),
                       replace(good,stock_v8_room_split_verified=True),
                       replace(good,reference_source_only=False)):
            with self.subTest(forged=forged):
                with self.assertRaises((ValueError,TypeError)):
                    ref.public_summary(forged)

    def test_no_robot_network_file_io_or_serialized_rpc(self):
        source=Path(ref.__file__).read_text()
        for forbidden in ("import subprocess","paramiko","urllib.request",
                          "import socket","requests.get","raw_command(",
                          "sendCommand(","vacuum.start","os.replace(",
                          "shutil.copy","mkfs","adb shell","json.dumps("):
            self.assertNotIn(forbidden,source)


if __name__=="__main__":
    unittest.main()

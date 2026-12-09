#!/usr/bin/env python3
"""Synthetic geometry-only cross-frame parity and no-authorization tests."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import unittest

import native_3i_cross_frame as cross
import native_frame_registration as native
import threeirobotix_frame_reference as threei
import threeirobotix_cut_geometry as cut
import threeirobotix_upload_inventory as inventory
from test_threeirobotix_cut_geometry import source
from test_threeirobotix_upload_probe import sha

IMAGE_SHA="b"*64
NATIVE_SHA="a"*64
IMAGE=threei.ImageFrame(200,100,5,IMAGE_SHA,45678)
NATIVE=native.NativeFrame(1000,1000,(0,1000,0,1000,1),NATIVE_SHA)
IMAGE_POINTS=((100.,50.),(200.,350.),(600.,450.),(750.,100.),
              (900.,250.))


def anchors(*,mirrored=False):
    return tuple(cross.PairedLandmark(
        point,
        ((10+point[0]*.1),(70-point[1]*.1)) if mirrored else
        ((10+point[0]*.1),(20+point[1]*.1)),
        IMAGE_SHA,NATIVE_SHA) for point in IMAGE_POINTS)


def fit(*,mirrored=False):
    return cross.qualify_geometry(
        IMAGE,NATIVE,anchors(mirrored=mirrored),
        expected_image_sha256=IMAGE_SHA,
        expected_native_sha256=NATIVE_SHA)


class CrossFrameTests(unittest.TestCase):
    def test_raw_cell_center_inverts_row_and_uses_half_pixel(self):
        for cell,expected in (((0,0),(2.5,497.5)),
                              ((199,99),(997.5,2.5)),
                              ((12,3),(62.5,482.5))):
            self.assertEqual(cross.raw_cell_center(
                IMAGE,cell,expected_image_sha256=IMAGE_SHA),expected)
        for bad in ((-1,0),(200,0),(0,100),(True,0),(0,1.0)):
            with self.subTest(bad=bad), self.assertRaises((ValueError,TypeError)):
                cross.raw_cell_center(IMAGE,bad,expected_image_sha256=IMAGE_SHA)
        with self.assertRaises((ValueError,TypeError)):
            cross.raw_cell_center(IMAGE,(0,0),expected_image_sha256=NATIVE_SHA)

    def raw_projection_fixture(self):
        raw=source()
        idx=inventory.inventory(raw,expected_inflated_sha256=sha(raw),
                                compressed_source_sha256="b"*64)
        image=idx.prefix.image_frame
        # A non-square 20x10 raster, 5 units per cell. Use independent
        # synthetic corner witnesses with a known reflected Y direction.
        witnesses=tuple(cross.RawCellLandmark(
            p,(20+p[0]+0.5,30+p[1]+0.5),
            image.source_image_sha256,NATIVE_SHA)
            for p in ((0,0),(19,0),(0,9),(19,9),(7,3)))
        fitted=cross.qualify_raw_geometry(
            image,NATIVE,witnesses,
            expected_image_sha256=image.source_image_sha256,
            expected_native_sha256=NATIVE_SHA)
        simulation=cut.simulate(raw,idx,10,(9,0),(9,9))
        return raw,idx,fitted,simulation

    def test_source_verified_cut_projects_same_raw_cells_into_native_grid(self):
        raw,idx,fitted,simulation=self.raw_projection_fixture()
        self.assertTrue(fitted.native_registration.mirrored)
        report=cross.project_source_cut(raw,idx,simulation,fitted)
        for got,want in zip(report["native_grid_endpoints"],
                            ((29.5,30.5),(29.5,39.5))):
            for x,y in zip(got,want):
                self.assertAlmostEqual(x,y)
        self.assertFalse(report["physical_same_map_verified"])
        self.assertFalse(report["stock_v8_point_arr_verified"])
        self.assertFalse(report["native_room_split_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])

    def test_projection_refuses_stale_bytes_forged_cut_and_changed_fit(self):
        raw,idx,fitted,simulation=self.raw_projection_fixture()
        # This changed offset is finite and would pass shape-only validation.
        altered=replace(fitted,native_registration=replace(
            fitted.native_registration,
            offset_x=fitted.native_registration.offset_x+0.1))
        for args in ((raw+b"x",idx,simulation,fitted),
                     (raw,idx,simulation,altered),
                     (raw,idx,replace(simulation,
                         image_line_cells=cut._line((10,0),(10,9))),fitted),
                     (raw,idx,simulation,fit())):
            with self.subTest(case=args is not None):
                with self.assertRaises((ValueError,TypeError)):
                    cross.project_source_cut(*args)
        with self.assertRaises((ValueError,TypeError)):
            cross.public_summary(altered)

    def test_native_cell_inverse_to_3i_frame_reference(self):
        value=fit()
        self.assertFalse(value.independent_landmark_provenance_verified)
        self.assertFalse(value.native_customer_vendor_map_id_equivalence_verified)
        image=cross.native_cell_to_image(value,(30.,35.))
        self.assertAlmostEqual(image[0],200.)
        self.assertAlmostEqual(image[1],150.)
        metric=threei.reference_metric(
            IMAGE,image,expected_image_sha256=IMAGE_SHA)
        self.assertAlmostEqual(metric[0],-3.)
        self.assertAlmostEqual(metric[1],-1.5)
        self.assertFalse(value.stock_v8_point_arr_verified)

    def test_two_native_boundary_cells_produce_private_reference_only(self):
        value=fit()
        result=cross.reference_line_from_native(
            value,(30.,35.),(70.,55.))
        self.assertEqual(len(result.reference_metric_points),2)
        self.assertFalse(result.stock_v8_point_arr_frame_verified)
        self.assertFalse(result.firmware_map_write_authorized)
        report=cross.public_summary(value)
        self.assertEqual(report["distinct_landmarks_geometrically_fit"],5)
        self.assertEqual(report["held_out_reference_landmarks"],3)
        self.assertFalse(report["stock_v8_point_arr_frame_verified"])
        self.assertFalse(report["independent_landmark_source_provenance_verified"])
        self.assertNotIn(IMAGE_SHA,repr(report))
        self.assertNotIn(NATIVE_SHA,repr(report))
        self.assertNotIn(str(IMAGE.observed_vendor_map_id),repr(report))
        self.assertNotIn("pointArr",repr(report))

    def test_reflected_vertical_axis_has_valid_inverse_only_as_geometry(self):
        value=fit(mirrored=True)
        self.assertTrue(value.native_registration.mirrored)
        image=cross.native_cell_to_image(value,(30.,55.))
        self.assertAlmostEqual(image[0],200.)
        self.assertAlmostEqual(image[1],150.)
        self.assertFalse(value.independent_landmark_provenance_verified)

    def test_stale_independent_source_ids_refused(self):
        for changed in (
            replace(anchors()[0],image_source_sha256=NATIVE_SHA),
            replace(anchors()[0],native_source_sha256=IMAGE_SHA),
        ):
            with self.subTest(changed=changed):
                with self.assertRaises((ValueError,TypeError)):
                    cross.qualify_geometry(
                        IMAGE,NATIVE,(changed,)+anchors()[1:],
                        expected_image_sha256=IMAGE_SHA,
                        expected_native_sha256=NATIVE_SHA)
        with self.assertRaises((ValueError,TypeError)):
            cross.qualify_geometry(
                IMAGE,NATIVE,anchors(),expected_image_sha256=NATIVE_SHA,
                expected_native_sha256=NATIVE_SHA)
        with self.assertRaises((ValueError,TypeError)):
            cross.qualify_geometry(
                IMAGE,NATIVE,anchors()[:3],
                expected_image_sha256=IMAGE_SHA,
                expected_native_sha256=NATIVE_SHA)

    def test_duplicate_bad_geometry_or_outside_frame_refused(self):
        duplicated=anchors()[:4]+(anchors()[0],)
        with self.assertRaises((ValueError,TypeError)):
            cross.qualify_geometry(
                IMAGE,NATIVE,duplicated,
                expected_image_sha256=IMAGE_SHA,
                expected_native_sha256=NATIVE_SHA)
        tampered=anchors()[:4]+(replace(
            anchors()[4],
            native_cell=(999.,999.)),)
        with self.assertRaises((ValueError,TypeError)):
            cross.qualify_geometry(
                IMAGE,NATIVE,tampered,
                expected_image_sha256=IMAGE_SHA,
                expected_native_sha256=NATIVE_SHA)
        value=fit()
        for bad in ((-1,20),(2000,20),("NaN",2)):
            with self.assertRaises((ValueError,TypeError)):
                cross.native_cell_to_image(value,bad)

    def test_forged_evidence_never_permitted(self):
        value=fit()
        for forged in (
            replace(value,independent_landmark_provenance_verified=True),
            replace(value,native_customer_vendor_map_id_equivalence_verified=True),
            replace(value,stock_v8_point_arr_verified=True),
            replace(value,firmware_map_write_authorized=True),
            replace(value,image_source_sha256=NATIVE_SHA),
            replace(value,native_registration=replace(
                value.native_registration,max_error_cells=float("nan"))),
        ):
            with self.subTest(forged=forged):
                with self.assertRaises((ValueError,TypeError)):
                    cross.native_cell_to_image(forged,(30.,35.))
                with self.assertRaises((ValueError,TypeError)):
                    cross.public_summary(forged)

    def test_no_io_rpc_private_data_or_device_calls(self):
        source=Path(cross.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell","json.dumps("):
            self.assertNotIn(bad,source)


if __name__=="__main__":
    unittest.main()

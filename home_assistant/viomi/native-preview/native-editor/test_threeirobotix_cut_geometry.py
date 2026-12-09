#!/usr/bin/env python3
"""Synthetic offline source-space Viomi display cut only; NEVER a robot RPC."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import unittest

import threeirobotix_cut_geometry as cut
import threeirobotix_upload_inventory as index
from test_threeirobotix_segment_evidence import fixture
from test_threeirobotix_upload_probe import sha

WIDTH=20
HEIGHT=10
START=52+40
ID=10


def source(*,segment_id=ID,names=(ID,),shape="rectangle",active=False):
    data=bytearray(fixture(names=tuple(
        (rid,("private-room-%d"%rid).encode("ascii")) for rid in names)))
    pixels=[0]*(WIDTH*HEIGHT)
    if shape=="rectangle":
        for row in range(1,9):
            for col in range(2,18):
                pixels[row*WIDTH+col]=segment_id
    elif shape=="islands":
        for row in range(1,9):
            for col in tuple(range(2,5))+tuple(range(13,16)):
                pixels[row*WIDTH+col]=segment_id
    else:
        raise ValueError("Bad fixture shape")
    if active:
        pixels[2*WIDTH+4]=60  # Same segment 10 under public source rule.
    data[START:START+len(pixels)]=bytes(pixels)
    return bytes(data)


def simulate(raw=None,segment_id=ID,start=(9,0),end=(9,9)):
    raw=source() if raw is None else raw
    idx=index.inventory(raw,expected_inflated_sha256=sha(raw),
                        compressed_source_sha256="b"*64)
    return cut.simulate(raw,idx,segment_id,start,end)


class CutDisplayGeometryTests(unittest.TestCase):
    def test_vertical_line_creates_two_stable_nontrivial_regions(self):
        value=simulate()
        self.assertEqual(value.original_candidate_cells,128)
        self.assertEqual(value.removed_candidate_cells,8)
        self.assertEqual(value.retained_four_neighbor_regions,(56,64))
        self.assertEqual(value.retained_eight_neighbor_regions,(56,64))
        self.assertEqual(len(value.image_line_cells),10)
        report=cut.public_summary(value)
        self.assertTrue(report[
            "two_retained_regions_under_four_and_eight_neighbors"])
        self.assertFalse(report["stock_v8_room_split_verified"])
        self.assertFalse(report["actual_vendor_point_arr_frame_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertEqual(report["robot_commands"],0)
        self.assertNotIn("image_line_cells",report)
        self.assertNotIn("private-room",repr(report))
        self.assertNotIn(value.topology_source.source_inflated_sha256,repr(report))

    def test_horizontal_cut_and_active_label_satisfy_same_source_topology(self):
        value=simulate(source(active=True),start=(0,5),end=(19,5))
        self.assertEqual(value.original_candidate_cells,128)
        self.assertEqual(value.removed_candidate_cells,16)
        self.assertEqual(value.retained_four_neighbor_regions,(48,64))
        self.assertEqual(value.retained_eight_neighbor_regions,(48,64))
        self.assertFalse(cut.public_summary(value)[
            "native_map_identity_verified"])

    def test_interior_endpoints_and_non_crossing_lines_are_refused(self):
        for start,end in (((9,1),(9,8)),((0,0),(19,0)),
                          ((9,0),(9,0)),((0,4),(1,4)),
                          ((3,0),(3,9))):
            with self.subTest(start=start,end=end):
                with self.assertRaises((ValueError,TypeError)):
                    simulate(start=start,end=end)

    def test_wrong_3i_segment_source_or_disconnected_room_refused(self):
        for raw,room in (
            (source(names=(11,)),10),
            (source(shape="islands"),10),
            (source(),11),
        ):
            with self.subTest(room=room):
                with self.assertRaises((ValueError,TypeError)):
                    simulate(raw,room)

    def test_non_integer_or_outside_3i_pixel_points_are_refused(self):
        for first,last in (
            ((-1,0),(9,9)),((9,0),(20,9)),
            ((9.,0.),(9,9)),((True,0),(9,9)),
            ((9,0),[9,9]),((9,0),(9,float("nan"))),
        ):
            with self.subTest(first=first,last=last):
                with self.assertRaises((ValueError,TypeError)):
                    simulate(start=first,end=last)

    def test_stale_source_or_corrupted_index_refused(self):
        raw=source()
        inventory=index.inventory(raw,expected_inflated_sha256=sha(raw),
                                  compressed_source_sha256="b"*64)
        with self.assertRaises((ValueError,TypeError)):
            cut.simulate(raw+b"x",inventory,10,(9,0),(9,9))
        with self.assertRaises((ValueError,TypeError)):
            cut.simulate(raw,replace(
                inventory,inflated_source_sha256="0"*64),
                10,(9,0),(9,9))

    def test_restored_or_forged_authority_or_geometry_never_validates(self):
        good=simulate()
        trials=(
            replace(good,firmware_map_write_authorized=True),
            replace(good,stock_v8_native_room_split_verified=True),
            replace(good,actual_vendor_point_arr_frame_verified=True),
            replace(good,native_customer_vendor_map_identity_verified=True),
            replace(good,source_reference_only=False),
            replace(good,removed_candidate_cells=0),
            replace(good,original_candidate_cells=100),
            replace(good,retained_four_neighbor_regions=(1,119)),
            replace(good,retained_eight_neighbor_regions=(50,70)),
            replace(good,image_line_cells=((9,0),(9,9))),
            replace(good,candidate_segment_id=11),
            replace(good,topology_source=replace(
                good.topology_source,firmware_map_write_authorized=True)),
        )
        for trial in trials:
            with self.subTest(trial=trial):
                with self.assertRaises((ValueError,TypeError)):
                    cut.public_summary(trial)

    def test_source_has_no_robot_or_file_io(self):
        code=Path(cut.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell","json.dumps(",
                    "write_bytes(","write_text("):
            self.assertNotIn(bad,code)


if __name__=="__main__":
    unittest.main()

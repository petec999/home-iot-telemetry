#!/usr/bin/env python3
"""Synthetic 4-neighbor 3i segment raster topology and safety regressions."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

import threeirobotix_upload_inventory as index
import threeirobotix_segment_topology as topology
from test_threeirobotix_segment_evidence import fixture
from test_threeirobotix_upload_probe import sha

IMAGE_PIXELS_AT=52+40
PIXELS=20*10


def source(pixels=None,*,named_ids=(10,)):
    raw=bytearray(fixture(names=tuple(
        (i,("private-name-%d"%i).encode("ascii")) for i in named_ids)))
    if pixels is not None:
        assert len(pixels)==PIXELS
        raw[IMAGE_PIXELS_AT:IMAGE_PIXELS_AT+PIXELS]=bytes(pixels)
    return bytes(raw)


def examine(raw):
    listing=index.inventory(raw,expected_inflated_sha256=sha(raw),
                            compressed_source_sha256="b"*64)
    return topology.inspect(raw,listing)


class SegmentTopologyTests(unittest.TestCase):
    def test_existing_striped_reference_raster_has_five_components(self):
        value=examine(source())
        self.assertEqual(len(value.components),5)
        self.assertTrue(all(c.candidate_segment_id==10 for c in value.components))
        self.assertTrue(all(c.cell_count==10 for c in value.components))
        self.assertEqual(sum(c.cell_count for c in value.components),50)
        report=topology.public_summary(value)
        self.assertEqual(report["candidate_segment_count"],1)
        self.assertEqual(report["fragmented_candidate_segment_count"],1)
        self.assertEqual(report["candidate_connected_component_count"],5)
        self.assertFalse(report["stock_v8_room_topology_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertNotIn("private-name",repr(report))
        self.assertNotIn("image_bbox",repr(report))
        self.assertNotIn(value.source_inflated_sha256,repr(report))

    def test_wrap_at_end_of_one_row_is_not_four_connectivity(self):
        pixels=[0]*PIXELS
        pixels[19]=10
        pixels[20]=10
        value=examine(source(pixels))
        self.assertEqual(len(value.components),2)
        self.assertEqual(
            [c.bbox for c in value.components],
            [(19,0,19,0),(0,1,0,1)])
        report=topology.public_summary(value)
        self.assertEqual(report["isolated_single_pixel_component_count"],2)

    def test_active_and_inactive_label_join_as_one_source_candidate(self):
        pixels=[0]*PIXELS
        pixels[21]=10
        pixels[22]=60  # Valetudo active representation of segment 10
        value=examine(source(pixels))
        self.assertEqual(len(value.components),1)
        self.assertEqual(value.components[0].cell_count,2)
        self.assertEqual(value.components[0].bbox,(1,1,2,1))
        self.assertEqual(topology.public_summary(value)[
            "fragmented_candidate_segment_count"],0)

    def test_adjacent_different_labels_and_diagonal_are_distinct(self):
        pixels=[0]*PIXELS
        pixels[21]=10
        pixels[22]=11
        pixels[42]=10  # diagonal with (21): must stay disconnected
        value=examine(source(pixels,named_ids=(10,11)))
        self.assertEqual(len(value.components),3)
        self.assertEqual(sum(c.cell_count for c in value.components),3)
        self.assertEqual(topology.public_summary(value)[
            "fragmented_candidate_segment_count"],1)

    def test_empty_raster_or_empty_name_table_stays_inert(self):
        value=examine(source([0]*PIXELS,named_ids=()))
        self.assertEqual(value.components,())
        report=topology.public_summary(value)
        self.assertEqual(report["candidate_segment_count"],0)
        self.assertEqual(report["candidate_connected_component_count"],0)
        self.assertFalse(report["native_mrpt_room_identity_verified"])

    def test_excessive_islands_fail_closed(self):
        pixels=[10 if (i%2)==0 else 0 for i in range(PIXELS)]
        with patch.object(topology,"MAX_COMPONENTS",3):
            with self.assertRaises((ValueError,TypeError)):
                examine(source(pixels))

    def test_changed_source_and_forged_evidence_refused(self):
        raw=source()
        inventory=index.inventory(raw,expected_inflated_sha256=sha(raw),
                                  compressed_source_sha256="b"*64)
        with self.assertRaises((ValueError,TypeError)):
            topology.inspect(raw+b"x",inventory)
        value=examine(raw)
        forged=(
            replace(value,firmware_map_write_authorized=True),
            replace(value,actual_stock_v8_room_topology_verified=True),
            replace(value,actual_native_mrpt_correspondence_verified=True),
            replace(value,stock_v8_arrange_room_verified=True),
            replace(value,source_image_block_sha256="0"*64),
            replace(value,components=value.components[:-1]),
            replace(value,components=(
                replace(value.components[0],cell_count=10000),)+
                value.components[1:]),
            replace(value,components=(
                replace(value.components[0],bbox=(-1,0,2,3)),)+
                value.components[1:]),
            replace(value,raster_evidence=replace(
                value.raster_evidence,wall_count=0)),
        )
        for trial in forged:
            with self.subTest(trial=trial):
                with self.assertRaises((ValueError,TypeError)):
                    topology.public_summary(trial)

    def test_no_external_io_raw_map_or_command_apis(self):
        code=Path(topology.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell","json.dumps(",
                    "write_bytes(","write_text("):
            self.assertNotIn(bad,code)


if __name__=="__main__":
    unittest.main()

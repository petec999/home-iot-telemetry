#!/usr/bin/env python3
"""Synthetic read-only 3i raster masks, name-table reconciliation and privacy."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import unittest

import threeirobotix_upload_inventory as index
import threeirobotix_segment_raster as raster
from test_threeirobotix_segment_evidence import fixture
from test_threeirobotix_upload_probe import sha


def read(raw):
    inv=index.inventory(raw,expected_inflated_sha256=sha(raw),
                        compressed_source_sha256="b"*64)
    return raster.inspect(raw,inv)


def source():
    return fixture(names=((10,b"private-name-A"),(11,b"private-name-B")))


class SegmentRasterTests(unittest.TestCase):
    def test_valetudo_reference_raster_labels_without_native_proof(self):
        value=read(source())
        self.assertEqual(value.width_pixels,20)
        self.assertEqual(value.height_pixels,10)
        self.assertEqual(value.not_floor_count,50)
        self.assertEqual(value.unsegmented_floor_count,50)
        self.assertEqual(value.wall_count,50)
        self.assertEqual(len(value.segment_records),1)
        record=value.segment_records[0]
        self.assertEqual(record.segment_id,10)
        self.assertEqual(record.pixel_count,50)
        self.assertEqual(record.active_pixel_count,0)
        self.assertEqual(value.name_table_segment_ids,(10,11))
        self.assertTrue(record.present_in_name_table)
        report=raster.public_summary(value)
        self.assertTrue(report["all_source_pixels_accounted_for"])
        self.assertNotIn("pixel_count",report)
        self.assertEqual(report["raster_segment_count"],1)
        self.assertEqual(report["segment_name_table_count"],2)
        self.assertEqual(report["raster_segments_with_name_record_count"],1)
        self.assertEqual(report["name_records_without_raster_pixels_count"],1)
        self.assertFalse(report["stock_v8_room_raster_semantics_verified"])
        self.assertFalse(report["native_mrpt_room_identity_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertNotIn("private-name-A",repr(report))
        self.assertNotIn("10, 11",repr(report))
        self.assertNotIn(value.source_inflated_sha256,repr(report))
        self.assertNotIn(record.image_bbox,tuple(report.values()))

    def test_active_valetudo_pixel_and_unexpected_room_id_stay_candidates(self):
        # The source rule maps raw value 60 to candidate segment 10, active.
        changed=bytearray(source())
        changed[92+3]=60
        value=read(bytes(changed))
        self.assertEqual(value.segment_records[0].pixel_count,50)
        self.assertEqual(value.segment_records[0].active_pixel_count,1)
        report=raster.public_summary(value)
        self.assertTrue(report["source_valetudo_active_flag_observed"])
        self.assertNotIn("active_flagged_segment_pixel_count",report)
        # Another raw pixel 22 makes a candidate not in the name table.
        changed[92+7]=22
        next_value=read(bytes(changed))
        self.assertEqual(
            [x.segment_id for x in next_value.segment_records],[10,22])
        report=raster.public_summary(next_value)
        self.assertEqual(report["raster_segments_without_name_record_count"],1)
        self.assertFalse(report["native_mrpt_room_identity_verified"])

    def test_empty_name_table_is_diagnostic_not_missing_pixels(self):
        value=read(fixture(names=(),map_name=b""))
        self.assertEqual(value.name_table_segment_ids,())
        self.assertEqual(len(value.segment_records),1)
        report=raster.public_summary(value)
        self.assertEqual(report["segment_name_table_count"],0)
        self.assertEqual(report["raster_segments_without_name_record_count"],1)
        self.assertFalse(report["stock_v8_room_raster_semantics_verified"])

    def test_stale_source_or_forged_inventory_is_refused(self):
        raw=source()
        inventory=index.inventory(raw,expected_inflated_sha256=sha(raw),
                                  compressed_source_sha256="b"*64)
        with self.assertRaises((ValueError,TypeError)):
            raster.inspect(raw+b"x",inventory)
        with self.assertRaises((ValueError,TypeError)):
            raster.inspect(raw,replace(
                inventory,inflated_source_sha256="0"*64))
        bad_block=replace(
            inventory.candidate_blocks[1],sha256="0"*64)
        with self.assertRaises((ValueError,TypeError)):
            raster.inspect(raw,replace(
                inventory,candidate_blocks=(
                    inventory.candidate_blocks[0],bad_block,
                    *inventory.candidate_blocks[2:])))

    def test_forged_permission_and_inconsistent_private_accounting_refused(self):
        value=read(source())
        bad=(
            replace(value,firmware_map_write_authorized=True),
            replace(value,stock_v8_arrange_room_verified=True),
            replace(value,native_map_identity_verified=True),
            replace(value,actual_stock_v8_raster_semantics_verified=True),
            replace(value,true_native_3i_room_correspondence_verified=True),
            replace(value,source_image_block_sha256="not-a-sha"),
            replace(value,width_pixels=10),
            replace(value,wall_count=0),
            replace(value,name_table_segment_ids=(10,10)),
            replace(value,segment_records=(
                replace(value.segment_records[0],pixel_count=51),)),
            replace(value,segment_records=(
                replace(value.segment_records[0],present_in_name_table=False),)),
            replace(value,segment_records=(
                replace(value.segment_records[0],image_bbox=(-1,0,9,9)),)),
        )
        for trial in bad:
            with self.subTest(trial=trial):
                with self.assertRaises((ValueError,TypeError)):
                    raster.public_summary(trial)

    def test_no_device_filesystem_or_public_geometry_source(self):
        source_text=Path(raster.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell","json.dumps(",
                    "write_bytes(","write_text("):
            self.assertNotIn(bad,source_text)


if __name__=="__main__":
    unittest.main()

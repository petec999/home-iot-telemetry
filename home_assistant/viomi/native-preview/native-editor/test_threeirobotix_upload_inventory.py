#!/usr/bin/env python3
"""Synthetic non-device 3i block-index tests with explicit negative cases."""
from __future__ import annotations

from dataclasses import replace
import hashlib
from pathlib import Path
import struct
import unittest

import threeirobotix_upload_inventory as index
from test_threeirobotix_upload_probe import synthetic_upload,sha


def inspect(raw):
    return index.inventory(raw,expected_inflated_sha256=sha(raw),
                           compressed_source_sha256="b"*64)


def extra_path(*,count=1):
    raw=bytearray(synthetic_upload(flags=3))
    struct.pack_into("<H",raw,0,7)  # status + image + path
    raw+=struct.pack("<III",123,0xdead,count)+b"\x01"+struct.pack("<2f",.2,-.8)
    return bytes(raw)


def extra_named_block():
    raw=bytearray(synthetic_upload(flags=3))
    struct.pack_into("<H",raw,0,0x1003) # status + image + segment-names
    raw+=struct.pack("<I",123)+b"unknown-private-block"
    return bytes(raw)


class ThreeIRobotixBlockInventoryTests(unittest.TestCase):
    def test_exact_status_image_index_is_only_structural(self):
        value=inspect(synthetic_upload())
        self.assertEqual([x.block_type for x in value.candidate_blocks],
                         ["ROBOT_STATUS","MAP_IMAGE"])
        self.assertEqual([x.offset for x in value.candidate_blocks],[4,52])
        self.assertEqual([x.length for x in value.candidate_blocks],[48,240])
        self.assertEqual(value.candidate_blocks[1].sha256,
                         value.prefix.image_block_sha256)
        report=index.public_summary(value)
        self.assertEqual(report["declared_block_count"],2)
        self.assertFalse(report["actual_native_map_identity_verified"])
        self.assertFalse(report["stock_v8_rpc_frame_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertNotIn(str(value.prefix.uploaded_unique_map_id),repr(report))
        self.assertNotIn(value.inflated_source_sha256,repr(report))

    def test_variable_status_spans_and_known_path_length(self):
        for size in (20,48,80,128):
            with self.subTest(status_span=size):
                value=inspect(synthetic_upload(status_span=size))
                self.assertEqual(value.candidate_blocks[0].length,size)
        value=inspect(extra_path())
        self.assertEqual(
            [x.block_type for x in value.candidate_blocks],
            ["ROBOT_STATUS","MAP_IMAGE","PATH"])
        self.assertEqual(value.candidate_blocks[2].length,21)
        self.assertTrue(value.candidate_blocks[2].interpreted_header)
        self.assertEqual(index.public_summary(value)["declared_block_count"],3)

    def test_unknown_segment_block_is_not_interpreted(self):
        value=inspect(extra_named_block())
        self.assertEqual(value.candidate_blocks[2].block_type,"SEGMENT_NAMES")
        self.assertFalse(value.candidate_blocks[2].interpreted_header)
        self.assertTrue(index.public_summary(value)["other_blocks_remain_uninterpreted"])

    def test_path_length_mismatch_is_refused(self):
        with self.assertRaises((ValueError,TypeError)):
            inspect(extra_path(count=2))

    def test_duplicate_unique_id_occurrence_in_image_refuses(self):
        raw=bytearray(synthetic_upload())
        # Pixel payload begins after first image's 40-byte header.
        offset=52+40+40
        raw[offset:offset+4]=struct.pack("<I",123)
        # Prefix remains structurally valid but upstream index is ambiguous.
        prefix=index.upload.inspect_decompressed(
            bytes(raw),expected_inflated_sha256=sha(raw),
            compressed_source_sha256="b"*64)
        self.assertEqual(prefix.image_frame.width_pixels,20)
        with self.assertRaises((ValueError,TypeError)):
            inspect(bytes(raw))

    def test_extra_unadvertised_repeated_id_is_refused(self):
        raw=bytearray(extra_named_block())
        raw+=struct.pack("<I",123)+b"trailing-id"
        with self.assertRaises((ValueError,TypeError)):
            inspect(bytes(raw))

    def test_wrong_sha_and_forged_evidence_refused(self):
        raw=synthetic_upload()
        with self.assertRaises((ValueError,TypeError)):
            index.inventory(raw,expected_inflated_sha256="0"*64,
                            compressed_source_sha256="b"*64)
        value=inspect(raw)
        forged=(
            replace(value,full_uploaded_map_qualified=True),
            replace(value,stock_v8_rpc_frame_verified=True),
            replace(value,firmware_map_write_authorized=True),
            replace(value,actual_native_map_identity_verified=True),
            replace(value,inflated_source_sha256="0"*64),
            replace(value,candidate_blocks=value.candidate_blocks[:1]),
            replace(value,candidate_blocks=(
                value.candidate_blocks[0],
                replace(value.candidate_blocks[1],sha256="0"*64))),
            replace(value,candidate_blocks=(
                replace(value.candidate_blocks[0],length=49),
                value.candidate_blocks[1])),
            replace(value,candidate_blocks=(
                value.candidate_blocks[0],
                replace(value.candidate_blocks[1],offset=53))),
            replace(value,candidate_blocks=(
                value.candidate_blocks[0],
                replace(value.candidate_blocks[1],length=239))),
            replace(value,candidate_blocks=(
                replace(value.candidate_blocks[0],block_type="MAP_IMAGE"),
                value.candidate_blocks[1])),
            replace(value,prefix=replace(
                value.prefix,firmware_map_write_authorized=True)),
        )
        for candidate in forged:
            with self.subTest(candidate=candidate):
                with self.assertRaises((ValueError,TypeError)):
                    index.public_summary(candidate)

    def test_source_has_no_robot_or_filesystem_apis(self):
        code=Path(index.__file__).read_text()
        for forbidden in (
            "import subprocess","paramiko","urllib.request","import socket",
            "requests.get","raw_command(","sendCommand(","vacuum.start",
            "os.replace(","shutil.copy","mkfs","adb shell","json.dumps(",
            "open(","write_bytes("):
            self.assertNotIn(forbidden,code)


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Synthetic 3i segment-name records; private room text is never published."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import unittest

import threeirobotix_upload_inventory as index
import threeirobotix_segment_evidence as segments
from test_threeirobotix_upload_probe import sha,synthetic_upload


def fixture(names=((4,b"private-room-one"),(9,b"private-room-two")),
            *,map_name=b"private-home"):
    raw=bytearray(synthetic_upload(flags=3))
    struct.pack_into("<H",raw,0,0x1003)
    block=bytearray(struct.pack("<I",123)+bytes([len(map_name)])+map_name)
    block+=b"\x00"*4
    block+=struct.pack("<I",len(names))
    for room_id,name in names:
        block+=bytes([room_id,len(name)])+name+b"\x00"+bytes(8)
    raw+=block
    return bytes(raw)


def scan(raw):
    inv=index.inventory(raw,expected_inflated_sha256=sha(raw),
                        compressed_source_sha256="b"*64)
    return segments.inspect(raw,inv)


class SegmentEvidenceTests(unittest.TestCase):
    def test_strict_name_structure_and_candidate_id_count(self):
        value=scan(fixture())
        self.assertEqual(value.candidate_segment_ids,(4,9))
        self.assertFalse(value.actual_native_room_id_correspondence_verified)
        self.assertFalse(value.stock_v8_arrange_room_verified)
        report=segments.public_summary(value)
        self.assertEqual(report["candidate_segment_count"],2)
        self.assertTrue(report["private_room_names_and_ids_omitted"])
        self.assertFalse(report["native_mrpt_room_id_correspondence_verified"])
        self.assertNotIn("private-room-one",repr(report))
        self.assertNotIn("private-home",repr(report))
        self.assertNotIn("4, 9",repr(report))
        self.assertNotIn(value.source_inflated_sha256,repr(report))

    def test_empty_segment_table_is_possible_not_a_native_map_proof(self):
        value=scan(fixture(names=(),map_name=b""))
        self.assertEqual(value.candidate_segment_ids,())
        self.assertFalse(segments.public_summary(value)[
            "native_map_identity_verified"])

    def test_duplicate_room_id_and_truncated_record_fail_closed(self):
        with self.assertRaises((ValueError,TypeError)):
            scan(fixture(names=((4,b"a"),(4,b"b"))))
        for drop in (1,5,9):
            with self.subTest(drop=drop):
                with self.assertRaises((ValueError,TypeError)):
                    scan(fixture()[:-drop])

    def test_wrong_source_and_index_rejected(self):
        raw=fixture()
        inv=index.inventory(raw,expected_inflated_sha256=sha(raw),
                            compressed_source_sha256="b"*64)
        changed=raw.replace(b"private-room-one",b"private-room-dne")
        self.assertNotEqual(sha(changed),sha(raw))
        with self.assertRaises((ValueError,TypeError)):
            segments.inspect(changed,inv)
        plain=synthetic_upload()
        no_segments=index.inventory(
            plain,expected_inflated_sha256=sha(plain),
            compressed_source_sha256="b"*64)
        with self.assertRaises((ValueError,TypeError)):
            segments.inspect(plain,no_segments)

    def test_malformed_restored_evidence_and_forged_permission_rejected(self):
        original=scan(fixture())
        for forged in (
            replace(original,actual_native_room_id_correspondence_verified=True),
            replace(original,actual_native_map_identity_verified=True),
            replace(original,stock_v8_arrange_room_verified=True),
            replace(original,firmware_map_write_authorized=True),
            replace(original,name_bytes_discarded=False),
            replace(original,candidate_segment_ids=(4,4)),
            replace(original,candidate_segment_ids=(256,)),
            replace(original,source_segment_block_sha256="invalid"),
        ):
            with self.subTest(forged=forged):
                with self.assertRaises((ValueError,TypeError)):
                    segments.public_summary(forged)

    def test_no_io_or_raw_name_in_module(self):
        source=Path(segments.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell","json.dumps(",
                    "write_bytes(","decode(\"utf-8\""):
            self.assertNotIn(bad,source)


if __name__=="__main__":
    unittest.main()

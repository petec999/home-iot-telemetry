#!/usr/bin/env python3
"""Synthetic zipped 3i status/image prefix; no real map, network or device."""
from __future__ import annotations

from dataclasses import replace
import hashlib
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
import zlib

import threeirobotix_upload_probe as probe


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def synthetic_upload(*,unique=123,header_id=456,
                     extra=False,flawed_image_offset=False,
                     flags=None,payload=None,status_span=48):
    if flags is None:
        flags=3 | (4 if extra else 0)
    status=struct.pack("<I",unique)+bytes(status_span-4)
    image=struct.pack("<5I5f",unique,header_id,1,20,10,
                      -0.5,-0.5,0.5,0.5,0.05)
    if payload is None:
        payload=bytes([0,255,1,10]*50)
    image=image+payload
    if flawed_image_offset:
        status=status[:-4]+b"FAIL"
    tail=struct.pack("<I",unique)+b"extra diagnostic" if extra else b""
    return struct.pack("<HH",flags,0)+status+image+tail


class UploadPrefixTests(unittest.TestCase):
    def inspect(self,plain):
        packed=zlib.compress(plain)
        return probe.inspect_zlib(packed,expected_compressed_sha256=sha(packed))

    def test_strict_minimal_status_and_image_prefix(self):
        value=self.inspect(synthetic_upload())
        self.assertEqual(value.uploaded_unique_map_id,123)
        self.assertEqual(value.image_header_map_id,456)
        self.assertFalse(value.image_header_id_equals_upload_unique_id)
        self.assertEqual(value.image_frame.width_pixels,20)
        self.assertEqual(value.image_frame.height_pixels,10)
        self.assertEqual(value.image_frame.pixel_size,5)
        self.assertEqual(value.status_block_span_bytes,48)
        self.assertEqual(value.inflated_source_sha256,sha(synthetic_upload()))
        self.assertFalse(value.additional_blocks_present)
        self.assertFalse(value.firmware_map_write_authorized)
        result=probe.public_summary(value)
        self.assertFalse(result["image_header_id_matches_upload_unique_id"])
        self.assertFalse(result["full_uploaded_map_qualified"])
        self.assertFalse(result["stock_v8_rpc_frame_verified"])
        self.assertNotIn("456",repr(result))
        self.assertNotIn("123",repr(result))
        self.assertNotIn(value.image_block_sha256,repr(result))

    def test_regular_map_status_span_is_derived_not_assumed_48_bytes(self):
        for size in (20,28,60,80,128):
            with self.subTest(status_span=size):
                value=self.inspect(synthetic_upload(status_span=size))
                self.assertEqual(value.status_block_span_bytes,size)
                summary=probe.public_summary(value)
                self.assertTrue(summary["status_span_inferred_from_first_repeated_id"])
                self.assertFalse(summary["status_span_is_device_firmware_verified"])
                self.assertFalse(summary["full_uploaded_map_qualified"])

    def test_earlier_repeated_id_inside_status_fails_closed(self):
        raw=bytearray(synthetic_upload())
        raw[20:24]=struct.pack("<I",123)
        with self.assertRaises((ValueError,TypeError)):
            self.inspect(bytes(raw))

    def test_matching_upload_and_image_header_ids_do_not_validate_native_id(self):
        val=self.inspect(synthetic_upload(header_id=123))
        self.assertTrue(val.image_header_id_equals_upload_unique_id)
        summary=probe.public_summary(val)
        self.assertTrue(summary["image_header_id_matches_upload_unique_id"])
        self.assertFalse(summary["actual_native_map_identity_verified"])

    def test_additional_blocks_must_begin_at_exact_verified_boundary(self):
        val=self.inspect(synthetic_upload(extra=True))
        self.assertTrue(val.additional_blocks_present)
        self.assertTrue(val.additional_blocks_undecoded)
        report=probe.public_summary(val)
        self.assertTrue(report["additional_blocks_present_but_not_interpreted"])
        malformed=synthetic_upload(extra=True)
        changed=malformed[:-len(b"extra diagnostic")-4]+b"ABCD"+b"extra diagnostic"
        with self.assertRaises((ValueError,TypeError)):
            self.inspect(changed)

    def test_bogus_flags_wrong_length_and_repeated_header_rejected(self):
        cases=(
            synthetic_upload(flags=2),
            synthetic_upload(flags=1),
            synthetic_upload(flags=0),
            synthetic_upload(flawed_image_offset=True)[:-240]+b"short",
            synthetic_upload()[:-1],
            synthetic_upload()+b"garbage",
            synthetic_upload(payload=bytes([0])*199),
        )
        for raw in cases:
            with self.subTest(length=len(raw),flags=raw[:2]):
                with self.assertRaises((ValueError,TypeError)):
                    self.inspect(raw)
        broken=bytearray(synthetic_upload())
        broken[probe.IMAGE_BLOCK_OFFSET:probe.IMAGE_BLOCK_OFFSET+4]=b"abcd"
        with self.assertRaises((ValueError,TypeError)):
            self.inspect(bytes(broken))

    def test_invalid_zlib_checksum_trailing_compressed_data_and_zip_bomb(self):
        good=zlib.compress(synthetic_upload())
        with self.assertRaises((ValueError,TypeError)):
            probe.inspect_zlib(good,expected_compressed_sha256="0"*64)
        with self.assertRaises((ValueError,TypeError)):
            probe.inspect_zlib(good+b"tail",
                               expected_compressed_sha256=sha(good+b"tail"))
        with self.assertRaises((ValueError,TypeError)):
            probe.inspect_zlib(good[:-2],
                               expected_compressed_sha256=sha(good[:-2]))
        with patch.object(probe,"MAX_DECOMPRESSED_BYTES",128):
            with self.assertRaises((ValueError,TypeError)):
                probe.inspect_zlib(good,expected_compressed_sha256=sha(good))

    def test_forged_authorization_and_metadata_are_rejected(self):
        original=self.inspect(synthetic_upload())
        for forged in (
            replace(original,firmware_map_write_authorized=True),
            replace(original,stock_v8_rpc_frame_verified=True),
            replace(original,actual_native_map_identity_verified=True),
            replace(original,actual_3i_mrpt_landmarks_verified=True),
            replace(original,image_block_sha256="c"*64),
            replace(original,compressed_source_sha256="not-a-sha"),
            replace(original,inflated_source_sha256="unknown"),
            replace(original,map_flags=0),
            replace(original,map_flags=3|4),
            replace(original,uploaded_unique_map_id=0),
            replace(original,image_header_map_id=123),
            replace(original,status_block_span_bytes=99),
            replace(original,image_block_length=42),
            replace(original,decoded_length=42),
            replace(original,image_header_id_equals_upload_unique_id=True),
            replace(original,additional_blocks_undecoded=False),
            replace(original,image_frame=replace(
                original.image_frame,width_pixels=0)),
        ):
            with self.subTest(forged=forged):
                with self.assertRaises((ValueError,TypeError)):
                    probe.public_summary(forged)

    def test_no_disk_network_robot_or_public_pixel_data(self):
        source=Path(probe.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell","json.dumps(",
                    ".write_bytes(", ".write_text("):
            self.assertNotIn(bad,source)


if __name__=="__main__":
    unittest.main()

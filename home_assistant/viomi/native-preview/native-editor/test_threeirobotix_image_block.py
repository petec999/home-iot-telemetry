#!/usr/bin/env python3
"""Synthetic 40-byte public 3i header parsing, without private map dumps."""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct
import unittest

import threeirobotix_frame_reference as ref


def image_block(*,width=20,height=10,map_id=345,res=0.05,
                minx=-0.5,maxx=0.5,valid=1):
    header=struct.pack("<5I5f",0,map_id,valid,width,height,
                       minx,-0.5,maxx,0.5,res)
    return header+bytes([0,255,1,0]*(width*height//4))+bytes(
        [0]*(width*height%4))


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ThreeIRobotixImageBlockTests(unittest.TestCase):
    def test_parses_public_header_layout_and_sha_pinned_pixels(self):
        block=image_block()
        parsed=ref.frame_from_image_block(block,expected_block_sha256=digest(block))
        self.assertEqual(parsed.width_pixels,20)
        self.assertEqual(parsed.height_pixels,10)
        self.assertEqual(parsed.pixel_size,5)
        self.assertEqual(parsed.observed_vendor_map_id,345)
        self.assertEqual(parsed.source_image_sha256,digest(block))
        self.assertEqual(ref.reference_metric(
            parsed,(40.,15.),expected_image_sha256=digest(block)),
            (-.1,-.15))

    def test_changed_pixel_invalidates_snapshot_even_with_same_header(self):
        block=image_block()
        changed=block[:-1]+bytes([1])
        self.assertNotEqual(digest(block),digest(changed))
        with self.assertRaises((ValueError,TypeError)):
            ref.frame_from_image_block(changed,expected_block_sha256=digest(block))

    def test_bogus_lengths_and_headers_rejected(self):
        for changed in (
            image_block()[:-1],
            image_block()+b"x",
            image_block(width=1),
            image_block(height=1),
            image_block(map_id=0),
            image_block(res=float("nan")),
            image_block(res=-.05),
            image_block(minx=5,maxx=0),
            image_block(res=.00001),
            b"not an image block",
        ):
            with self.subTest(length=len(changed)):
                with self.assertRaises((ValueError,TypeError,struct.error)):
                    ref.frame_from_image_block(
                        changed,expected_block_sha256=digest(changed))

    def test_unproven_valid_flag_does_not_authorize_anything(self):
        # The upstream image-block header includes 'valid' but this value
        # has NOT been shown to govern V8 room edits.
        for value in (0,1,999):
            block=image_block(valid=value)
            frame=ref.frame_from_image_block(
                block,expected_block_sha256=digest(block))
            line=ref.private_line(
                frame,(10.,10.),(50.,10.),
                expected_image_sha256=digest(block))
            report=ref.public_summary(line)
            self.assertFalse(report["stock_v8_room_split_verified"])
            self.assertFalse(report["firmware_map_write_authorized"])

    def test_no_external_process_network_or_image_dump(self):
        source=Path(ref.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request",
                    "import socket","requests.get","raw_command(",
                    "sendCommand(","vacuum.start","os.replace(",
                    "shutil.copy","mkfs","adb shell","json.dumps("):
            self.assertNotIn(bad,source)


if __name__=="__main__":
    unittest.main()

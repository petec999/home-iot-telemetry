#!/usr/bin/env python3
"""Synthetic source-bound Viomi native vs 3i numeric room ID comparison.

The fixture uses independent native MRPT and 3i uploaded-map formats.
Numeric equality is not proof of a shared map or a stock V8 room command.
No household map bytes, IDs, labels, credentials or robot access.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import unittest

import native_3i_segment_correspondence as comparison
import native_map_catalogue as native_catalogue
import threeirobotix_upload_inventory as threei_inventory
from test_native_area_codec import load_pinned
from test_native_split_rpc_preview import native_files
from test_threeirobotix_segment_evidence import fixture as make_3i
from test_threeirobotix_upload_probe import sha


def threei_source(ids):
    names=tuple((value,("synthetic-%d"%value).encode("ascii")) for value in ids)
    raw=make_3i(names=names)
    inv=threei_inventory.inventory(
        raw,expected_inflated_sha256=sha(raw),
        compressed_source_sha256="b"*64)
    return raw,inv


class PrivateCorrespondenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def native(self):
        files=native_files()
        index=native_catalogue.decoded_catalogue(files,self.mrpt)
        self.assertEqual(index["maps"][0]["status"],"qualified_read_only")
        return files,index["maps"][0]["source_identity_sha256"]

    def compare(self,ids=(10,11)):
        files,native_sha=self.native()
        raw,index=threei_source(ids)
        return comparison.compare(files,self.mrpt,111,native_sha,raw,index)

    def test_perfect_numeric_room_match_cannot_verify_cross_map_identity(self):
        result=self.compare()
        self.assertEqual(result.native_room_ids,(10,11))
        self.assertEqual(result.uploaded_segment_ids,(10,11))
        self.assertEqual(result.numeric_overlap_ids,(10,11))
        self.assertEqual(result.native_binding_anchor_count,2)
        self.assertEqual(result.native_map_id,111)
        self.assertEqual(result.upload_unique_map_id,123)
        public=comparison.public_summary(result)
        self.assertEqual(public["equal_numeric_id_count"],2)
        self.assertTrue(public["native_and_3i_room_counts_equal"])
        self.assertFalse(public["native_to_threei_map_identity_verified"])
        self.assertFalse(public["native_to_threei_room_identity_verified"])
        self.assertFalse(public["stock_v8_arrange_room_verified"])
        self.assertFalse(public["firmware_map_write_authorized"])
        self.assertEqual(public["robot_commands"],0)
        self.assertNotIn(result.native_map_identity_sha256,repr(public))
        self.assertNotIn(result.upload_inflated_sha256,repr(public))
        self.assertNotIn("10, 11",repr(public))
        self.assertNotIn("synthetic-",repr(public))

    def test_partial_or_disjoint_numeric_overlap_stays_diagnostic_only(self):
        for ids,common,native_only,upload_only in (
            ((10,55),(10,),(11,),(55,)),
            ((20,30),(),(10,11),(20,30)),
            ((),(),(10,11),()),
            ((10,11,77),(10,11),(),(77,)),
        ):
            with self.subTest(threei_ids=ids):
                result=self.compare(ids)
                self.assertEqual(result.numeric_overlap_ids,common)
                self.assertEqual(result.native_only_ids,native_only)
                self.assertEqual(result.uploaded_only_ids,upload_only)
                summary=comparison.public_summary(result)
                self.assertEqual(summary["equal_numeric_id_count"],len(common))
                self.assertFalse(summary["native_to_threei_room_identity_verified"])
                self.assertFalse(summary["firmware_map_write_authorized"])

    def test_same_numeric_map_id_without_provenance_still_does_not_match(self):
        files,native_sha=self.native()
        raw,old_index=threei_source((10,11))
        # Change only the 3i upload marker IDs and image-header ID
        # in a full new synthetic snapshot. No actual 3i/native capture.
        changed=bytearray(raw)
        unique=struct.pack("<I",111)
        original=struct.pack("<I",123)
        changed[:]=changed.replace(original,unique)
        raw=bytes(changed)
        inv=threei_inventory.inventory(
            raw,expected_inflated_sha256=sha(raw),
            compressed_source_sha256="b"*64)
        result=comparison.compare(
            files,self.mrpt,111,native_sha,raw,inv)
        self.assertEqual(result.upload_unique_map_id,111)
        public=comparison.public_summary(result)
        self.assertTrue(public[
            "native_map_id_equals_threei_upload_unique_id_observed"])
        self.assertFalse(public["native_to_threei_map_identity_verified"])
        self.assertFalse(public["native_to_threei_room_identity_verified"])

    def test_stale_native_map_or_threei_upload_refused(self):
        files,native_sha=self.native()
        raw,inv=threei_source((10,11))
        for native_id,identity,source,index in (
            (112,native_sha,raw,inv),
            (111,"0"*64,raw,inv),
            (111,native_sha,raw+b"changed",inv),
            (111,native_sha,raw,replace(
                inv,inflated_source_sha256="0"*64)),
        ):
            with self.subTest(native_id=native_id,identity=identity):
                with self.assertRaises((ValueError,TypeError)):
                    comparison.compare(
                        files,self.mrpt,native_id,identity,source,index)

    def test_incomplete_or_forged_evidence_never_becomes_permission(self):
        result=self.compare()
        forged=(
            replace(result,independent_upload_provenance_verified=True),
            replace(result,vendor_and_native_map_identity_equivalence_verified=True),
            replace(result,native_and_3i_segment_identity_verified=True),
            replace(result,native_and_3i_coordinate_registration_verified=True),
            replace(result,stock_v8_arrange_room_verified=True),
            replace(result,firmware_map_write_authorized=True),
            replace(result,numeric_overlap_ids=(10,)),
            replace(result,uploaded_only_ids=(11,)),
            replace(result,native_room_ids=(10,10)),
            replace(result,native_binding_anchor_count=99),
            replace(result,upload_inflated_sha256="not-a-sha"),
        )
        for candidate in forged:
            with self.subTest(forged=candidate):
                with self.assertRaises((ValueError,TypeError)):
                    comparison.public_summary(candidate)

    def test_readonly_module_and_public_report_have_no_private_exports(self):
        code=Path(comparison.__file__).read_text()
        for forbidden in (
            "import subprocess","paramiko","urllib.request",
            "import socket","requests.get","raw_command(",
            "sendCommand(","vacuum.start","os.replace(",
            "shutil.copy","mkfs","adb shell","json.dumps(",
            "write_bytes(","write_text(",
        ):
            self.assertNotIn(forbidden,code)
        public=comparison.public_summary(self.compare())
        self.assertNotIn("native_room_ids",public)
        self.assertNotIn("uploaded_segment_ids",public)
        self.assertNotIn("native_map_id",public)
        self.assertTrue(public["private_room_ids_map_ids_and_hashes_omitted"])


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Synthetic local-file ingestion tests: no robot, HA or live map capture."""
from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

import audit_saved_3i_upload as audit
from test_threeirobotix_upload_probe import synthetic_upload
from test_threeirobotix_segment_evidence import fixture


def digest(data):
    return hashlib.sha256(data).hexdigest()


class SavedThreeIFileAuditTests(unittest.TestCase):
    def _invoke(self,filename,sha):
        output=io.StringIO()
        with redirect_stdout(output):
            code=audit.main(["--input",str(filename),"--sha256",sha])
        return code,json.loads(output.getvalue())

    def test_explicit_zlib_snapshot_without_names_is_privacy_safe(self):
        raw=zlib.compress(synthetic_upload())
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"source-private-3i.bin"
            file.write_bytes(raw)
            status,out=self._invoke(file,digest(raw))
        self.assertEqual(status,0)
        self.assertEqual(out["threei_index"]["declared_block_count"],2)
        self.assertFalse(out["segment_table_present"])
        self.assertFalse(out["segment_raster_audited"])
        self.assertFalse(out["authentic_device_capture_provenance_verified"])
        self.assertFalse(out["firmware_map_write_authorized"])
        self.assertEqual(out["filesystem_writes"],0)
        self.assertNotIn(str(file),repr(out))
        self.assertNotIn(digest(raw),repr(out))
        self.assertNotIn("source-private-3i",repr(out))

    def test_segment_table_and_raster_only_add_counts_not_private_names(self):
        raw=zlib.compress(fixture())
        summary=audit.summarize_saved_zlib(raw,digest(raw))
        self.assertTrue(summary["segment_table_present"])
        self.assertTrue(summary["segment_raster_audited"])
        self.assertEqual(summary["segments"]["candidate_segment_count"],2)
        self.assertEqual(summary["segments"]["candidate_raster_component_count"],5)
        self.assertEqual(summary["segments"]["fragmented_candidate_segment_count"],1)
        self.assertNotIn("private-room-one",repr(summary))
        self.assertNotIn("private-home",repr(summary))
        self.assertNotIn("image_bbox",repr(summary))
        self.assertNotIn("roomID",repr(summary))
        self.assertFalse(summary["stock_v8_arrange_room_verified"])

    def test_wrong_sha_or_malformed_zlib_emits_constant_refusal(self):
        blob=zlib.compress(synthetic_upload())
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"secret-address-house-map.zlib"
            file.write_bytes(blob)
            code,result=self._invoke(file,"0"*64)
            self.assertEqual(code,2)
            self.assertEqual(result["status"],"source_refused")
            self.assertEqual(result["refusal_phase"],"local_file")
            self.assertNotIn("secret",repr(result))
            self.assertNotIn("source-private",repr(result))
            self.assertNotIn(str(file),repr(result))
            self.assertNotIn(digest(blob),repr(result))
            file.write_bytes(b"not-a-zlib-stream")
            code,result=self._invoke(file,digest(b"not-a-zlib-stream"))
            self.assertEqual(code,2)
            self.assertEqual(result["status"],"source_refused")
            self.assertEqual(result["refusal_phase"],"compressed_stream")
            self.assertFalse(result["firmware_map_write_authorized"])
            self.assertEqual(result["robot_commands"],0)

    def test_3i_invalid_structure_and_segment_table_use_fixed_stages(self):
        bad_sources=(
            (zlib.compress(synthetic_upload(flags=1)),"threei_block_index"),
            (zlib.compress(fixture()[:-1]),"segment_evidence"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"private-invalid-upload.zlib"
            for blob,phase in bad_sources:
                with self.subTest(phase=phase):
                    file.write_bytes(blob)
                    code,report=self._invoke(file,digest(blob))
                    self.assertEqual(code,2)
                    self.assertEqual(report["status"],"source_refused")
                    self.assertEqual(report["refusal_phase"],phase)
                    self.assertFalse(report["firmware_map_write_authorized"])
                    self.assertNotIn("private-invalid",repr(report))
                    self.assertNotIn(digest(blob),repr(report))

    def test_refuse_symlink_directory_nonabsolute_and_oversized_file(self):
        blob=zlib.compress(synthetic_upload())
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"private-map"
            file.write_bytes(blob)
            link=Path(tmp)/"link"
            link.symlink_to(file)
            for path,sha in ((link,digest(blob)),(Path(tmp),digest(blob)),
                             ("relative-map.bin",digest(blob)),
                             (file,"bad_sha")):
                with self.subTest(path=path):
                    status,out=self._invoke(path,sha)
                    self.assertEqual(status,2)
                    self.assertEqual(out["status"],"source_refused")
                    self.assertEqual(out["refusal_phase"],"local_file")
            with patch.object(audit,"MAX_FILE_BYTES",len(blob)-1):
                status,out=self._invoke(file,digest(blob))
                self.assertEqual(status,2)
                self.assertEqual(out["status"],"source_refused")

    def test_readonly_open_flags_are_explicit_and_never_uses_network(self):
        source=Path(audit.__file__).read_text()
        self.assertIn("os.O_RDONLY",source)
        self.assertIn("os.O_NOFOLLOW",source)
        self.assertIn("os.O_NONBLOCK",source)
        self.assertIn("os.fstat(",source)
        for forbidden in (
            "os.O_WRONLY","os.O_RDWR","os.O_CREAT","os.O_TRUNC",
            "import socket","import requests","urllib.request",
            "subprocess","sendCommand(","raw_command(","vacuum.start",
            "os.replace(","shutil.copy","mkfs","adb shell",
            "homeassistant.call_service","os.system("
        ):
            self.assertNotIn(forbidden,source)

    def test_source_has_no_unqualified_live_capture_or_map_write(self):
        code=Path(audit.__file__).read_text()
        self.assertNotIn("get_map",code)
        self.assertNotIn("set_uploadmap",code)
        self.assertNotIn("sendCommand(",code)
        result=audit.summarize_saved_zlib(
            zlib.compress(synthetic_upload()),
            digest(zlib.compress(synthetic_upload())))
        self.assertFalse(result["same_native_mrpt_map_verified"])
        self.assertFalse(result["firmware_map_write_authorized"])


if __name__=="__main__":
    unittest.main()

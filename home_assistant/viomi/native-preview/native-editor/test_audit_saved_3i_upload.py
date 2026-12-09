#!/usr/bin/env python3
"""Synthetic local-file ingestion tests: no robot, HA or live map capture."""
from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

import audit_saved_3i_upload as audit
from test_threeirobotix_upload_probe import synthetic_upload
from test_threeirobotix_segment_evidence import fixture,chain_fixture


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
        self.assertEqual(summary["segments"]["raster_segment_count"],1)
        self.assertEqual(summary["segments"]["raster_segments_with_name_record_count"],0)
        self.assertEqual(summary["segments"]["raster_segments_without_name_record_count"],1)
        self.assertEqual(summary["segments"]["name_records_without_raster_pixels_count"],2)
        self.assertNotIn("private-room-one",repr(summary))
        self.assertNotIn("private-home",repr(summary))
        self.assertNotIn("image_bbox",repr(summary))
        self.assertNotIn("roomID",repr(summary))
        self.assertFalse(summary["stock_v8_arrange_room_verified"])

    def test_chain_profile_reaches_raster_and_privacy_safe_summary(self):
        raw=zlib.compress(chain_fixture())
        result=audit.summarize_saved_zlib(raw,digest(raw))
        self.assertTrue(result["segment_raster_audited"])
        self.assertEqual(result["segments"]["layout_profile"],
                         audit.segments.PROFILE_CHAIN)
        self.assertEqual(result["segments"]["map_name_record_count"],2)
        self.assertFalse(result["firmware_map_write_authorized"])
        self.assertNotIn("private-first",repr(result))
        self.assertNotIn("abcdef",repr(result))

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

    def test_raster_and_topology_limits_have_distinct_private_refusals(self):
        blob=zlib.compress(fixture())
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"private-map"
            file.write_bytes(blob)
            for module,limit,phase in (
                (audit.raster,"MAX_RASTER_PIXELS","segment_raster"),
                (audit.topology,"MAX_COMPONENTS","segment_topology"),
            ):
                with self.subTest(phase=phase), patch.object(module,limit,1):
                    code,report=self._invoke(file,digest(blob))
                    self.assertEqual(code,2)
                    self.assertEqual(report["refusal_phase"],phase)
                    self.assertFalse(report["firmware_map_write_authorized"])
                    self.assertNotIn(str(file),repr(report))
                    self.assertNotIn(digest(blob),repr(report))

    def test_direct_cli_does_not_create_bytecode_or_other_local_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for source in Path(audit.__file__).parent.glob("threeirobotix_*.py"):
                shutil.copyfile(source,root/source.name)
            script=root/Path(audit.__file__).name
            shutil.copyfile(audit.__file__,script)
            file=root/"private-map"
            blob=zlib.compress(fixture())
            file.write_bytes(blob)
            before={p.name:p.read_bytes() for p in root.iterdir()}
            for sha,expected in ((digest(blob),0),("0"*64,2)):
                # -E ignores inherited PYTHONDONTWRITEBYTECODE; deliberately
                # no -B, so the actual script must prevent its own pyc writes.
                run=subprocess.run([sys.executable,"-E",str(script),
                                    "--input",str(file),"--sha256",sha],
                                   cwd=root,capture_output=True,text=True,
                                   timeout=15,check=False)
                self.assertEqual(run.returncode,expected,run.stderr)
                self.assertEqual(json.loads(run.stdout)["filesystem_writes"],0)
                self.assertFalse((root/"__pycache__").exists())
                self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()},
                                 before)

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

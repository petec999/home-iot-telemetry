"""Offline one-shot native K11 private-mask writer regression.

Only synthetic mask bytes; no HA connection, private archive or actual file write.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).parent
PUBLISHER = HERE/"publish_parter_native_mask.py"
SPEC = importlib.util.spec_from_file_location("viomi_private_mask_publisher", PUBLISHER)
assert SPEC and SPEC.loader
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)

FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic-only-binary-mask"


class TestPrivateWriter(unittest.TestCase):
    def meta(self):
        return {
            "floor":publisher.FLOOR,
            "filename":publisher.FILE,
            "source_image_sha256":publisher.SOURCE_SHA,
            "native_grid_sha256":publisher.GRID_SHA,
            "mask_sha256":publisher.MASK_SHA,
            "image_width":publisher.DIMENSIONS[0],
            "image_height":publisher.DIMENSIONS[1],
            "labels":publisher.LABEL_COUNT,
            "room_navigation_authorized":False,
            "robot_commands":0,
            "archive_writes":0
        }

    def invoke(self, metadata=None, mismatched_png=False):
        result={}
        target=Path("/media/viomi-native-preview")/publisher.FILE
        original_read=Path.read_bytes
        original_is_file=Path.is_file
        exporter_bytes=(HERE.parent/"export_native_masks.py").read_bytes()
        self.assertEqual(hashlib.sha256(exporter_bytes).hexdigest(),
                         publisher.EXPORT_SHA)
        data = (b"\x89PNG\r\n\x1a\n"+b"wrong") if mismatched_png else FAKE_PNG

        def fake_read(path):
            if path==target:
                return FAKE_PNG if result.get("written") else b""
            return original_read(path)

        def fake_is_file(path):
            if path==target:
                return bool(result.get("written"))
            return original_is_file(path)

        def fake_sha(blob):
            if blob==FAKE_PNG:
                return publisher.MASK_SHA
            if blob==data:
                return "0"*64
            return hashlib.sha256(blob).hexdigest()

        def fake_write(dest, blob):
            self.assertEqual(dest,target)
            self.assertEqual(blob,data)
            result["written"]=True
            result["count"]=result.get("count",0)+1

        obj=types.SimpleNamespace(
            MEDIA=Path("/media/viomi-native-preview"),
            native=types.SimpleNamespace(
                toolkit_path=lambda path, src: path,
                write_private_media=fake_write),
            snapshot=lambda floor, toolkit:(
                dict(self.meta() if metadata is None else metadata),data),
        )
        fake_spec=types.SimpleNamespace(loader=types.SimpleNamespace(
            exec_module=lambda unused:None))
        with patch.object(publisher.importlib.util,"spec_from_file_location",
                          return_value=fake_spec), \
             patch.object(publisher.importlib.util,"module_from_spec",
                          return_value=obj), \
             patch.object(publisher,"sha",side_effect=fake_sha), \
             patch.object(Path,"read_bytes",autospec=True,
                          side_effect=fake_read), \
             patch.object(Path,"exists",return_value=False), \
             patch.object(Path,"is_file",autospec=True,
                          side_effect=fake_is_file), \
             patch.object(Path,"is_symlink",return_value=False):
            # Real Path.stat() must continue to work for the pinned source.
            with contextlib.redirect_stdout(io.StringIO()) as buffer:
                try:
                    publisher.main()
                except ValueError as exc:
                    result["exception"]=str(exc)
                result["stdout"]=buffer.getvalue()
        return result

    def test_exact_pinned_source_and_private_only_target(self):
        self.assertEqual(publisher.FLOOR,"parter")
        self.assertEqual(publisher.FILE,
            "saved-parter-native-mask-6eadf6f077fa1939.png")
        self.assertTrue(PUBLISHER.is_file())
        content=PUBLISHER.read_text()
        for unsafe in ("vacuum.start","vacuum.send_command","map_restore",
                       "shell_command","mqtt.publish",
                       "input_text.set_value","lovelace/config/save"):
            self.assertNotIn(unsafe,content)

    def test_only_one_new_private_mask_write(self):
        result=self.invoke()
        self.assertNotIn("exception",result)
        self.assertEqual(result["count"],1)
        report=json.loads(result["stdout"])
        self.assertEqual(report["state"],"created_private_mask")
        self.assertEqual(report["sha256"],publisher.MASK_SHA)
        self.assertTrue(report["no_original_files_overwritten"])
        self.assertEqual(report["robot_commands"],0)

    def test_provenance_change_refuses_before_write(self):
        modified=self.meta()
        modified["source_image_sha256"]="f"*64
        result=self.invoke(metadata=modified)
        self.assertIn("changed since",result["exception"])
        self.assertNotIn("written",result)

    def test_unexpected_content_refuses_before_write(self):
        result=self.invoke(mismatched_png=True)
        self.assertIn("changed since",result["exception"])
        self.assertNotIn("written",result)


if __name__=="__main__":
    unittest.main()

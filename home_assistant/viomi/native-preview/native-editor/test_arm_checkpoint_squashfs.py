#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Synthetic offline image inventory and mocked unsquashfs responses only."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import arm_checkpoint_squashfs as source


def counters():
    return {"images_seen": 0, "images_with_elf_member": 0,
            "unreadable_images": 0, "unreadable_members": 0,
            "nonmatching_sha256_members": 0, "pinned_sha256_members": 0,
            "image_inventory_unchanged": False}


class CheckpointSquashfsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        parent = self.root / "offline-analysis-test"
        parent.mkdir()
        self.image = parent / "image-01.bin"
        self.image.write_bytes(b"synthetic-image")
        self.binary = b"synthetic ELF bytes" * 10

    def fake(self, args, **kwargs):
        self.assertEqual(args[:3], ["/fake/unsquashfs", "-processors", "1"])
        self.assertNotIn("-d", args)
        if args[3] == "-ls":
            return subprocess.CompletedProcess(args, 0,
                b"squashfs-root\nsquashfs-root/usr/sbin/everest-server\n", b"")
        self.assertEqual(args[3], "-cat")
        self.assertEqual(args[5], "usr/sbin/everest-server")
        return subprocess.CompletedProcess(args, 0, self.binary, b"")

    def test_existing_pin_required(self):
        report = counters()
        with patch.object(source.audit, "EXPECTED", source.audit.sha(self.binary)):
            data, identities = source.acquire(self.root, "/fake/unsquashfs",
                                               report, runner=self.fake)
        self.assertEqual(data, self.binary)
        self.assertEqual(len(identities), 1)
        self.assertEqual(report["pinned_sha256_members"], 1)
        self.assertTrue(report["image_inventory_unchanged"])
        report = counters()
        with patch.object(source.audit, "EXPECTED", "0"*64):
            with self.assertRaisesRegex(ValueError, "no_member_matches_existing_sha256_pin"):
                source.acquire(self.root, "/fake/unsquashfs", report, runner=self.fake)
        self.assertEqual(report["nonmatching_sha256_members"], 1)
        self.assertEqual(report["pinned_sha256_members"], 0)

    def test_member_path_and_uniqueness(self):
        self.assertEqual(source.listed_roles(
            b"squashfs-root/usr/sbin/everest-server.old\n"), [])
        for bad in (b"squashfs-root/../everest-server\n",
                    b"squashfs-root//everest-server\n",
                    b"squashfs-root/-opt/everest-server\n",
                    b"squashfs-root/usr/everest-server\nsquashfs-root/bin/everest-server\n"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                source.listed_roles(bad)

    def test_source_change_and_read_failure_refuse(self):
        def changed(args, **kw):
            result = self.fake(args, **kw)
            if args[3] == "-cat":
                self.image.write_bytes(b"changed")
            return result
        with patch.object(source.audit, "EXPECTED", source.audit.sha(self.binary)):
            with self.assertRaisesRegex(ValueError, "offline_image_inventory_changed"):
                source.acquire(self.root, "/fake/unsquashfs", counters(), runner=changed)
        def failed(args, **kw):
            return subprocess.CompletedProcess(args, 1, b"", b"private stderr")
        with self.assertRaisesRegex(ValueError, "incomplete_offline_image_inspection"):
            source.acquire(self.root, "/fake/unsquashfs", counters(), runner=failed)

    def test_no_source_tool_diagnostic(self):
        with patch.object(source.shutil, "which", return_value=None):
            code, encoded = source.run()
        self.assertEqual(code, 2)
        doc = json.loads(encoded)
        self.assertEqual(doc["reason"], "unsquashfs_unavailable")
        self.assertFalse(doc["navigation_authorized"])
        self.assertEqual(doc["robot_commands"], 0)


if __name__ == "__main__":
    unittest.main()

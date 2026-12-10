#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Synthetic ELF tests only."""
import json
import unittest
from unittest.mock import patch

import arm_checkpoint_dispatch as audit
from test_arm_checkpoint_calls import synthetic


class CheckpointDispatchTests(unittest.TestCase):
    def test_exact_bounded_literal(self):
        blob = synthetic()
        elf = audit.audit.ELF32ARM(blob)
        self.assertEqual(audit.fixed_cstring(elf, 0x2000), "carto_slam.data")
        self.assertEqual(audit.fixed_cstring(elf, 0x2030), "unfinished_carto_slam.data")
        for address in (0x3000, 0x207f):
            with self.assertRaises(ValueError):
                audit.fixed_cstring(elf,address)

    def test_binary_and_literal_refusal(self):
        blob = synthetic()
        with self.assertRaisesRegex(ValueError, "analysis_binary_sha256_mismatch"):
            audit.inspect(blob)
        bad = bytearray(blob)
        bad[0x200] = 0xff
        with self.assertRaisesRegex(ValueError, "log_literal_encoding"):
            audit.fixed_cstring(audit.audit.ELF32ARM(bytes(bad)), 0x2000)
        bad[0x200:0x280] = b"A"*0x80
        with self.assertRaisesRegex(ValueError, "log_literal_termination"):
            audit.fixed_cstring(audit.audit.ELF32ARM(bytes(bad)), 0x2000)

    def test_no_source_tool_diagnostic(self):
        with patch.object(audit.shutil,"which",return_value=None):
            code, encoded = audit.run()
        report = json.loads(encoded)
        self.assertEqual(code,2)
        self.assertEqual(report["reason"],"unsquashfs_unavailable")
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertFalse(report["navigation_authorized"])
        self.assertEqual(report["robot_commands"],0)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Synthetic ELF tests for fixed reference and direct call evidence."""
import json
import unittest
from unittest.mock import patch

import arm_checkpoint_field_binding as audit
from test_arm_checkpoint_calls import synthetic


class CheckpointFieldBindingTests(unittest.TestCase):
    def setUp(self):
        self.elf = audit.audit.ELF32ARM(synthetic())

    def test_exact_mov_pair_and_mismatched_target(self):
        found = audit.matching_pair(self.elf, 0x1034, {0x2030})
        self.assertEqual(found, {"low_site": "0x1034", "high_site": "0x1038",
                                 "register": 1, "literal_address": "0x2030"})
        for pc, addresses in ((0x1034, {0x2000}), (0x1008, {0x2000})):
            with self.assertRaises(ValueError):
                audit.matching_pair(self.elf, pc, addresses)

    def test_verified_direct_edge_only(self):
        self.assertEqual(audit.verified_edges(self.elf, ((0x100c, 0x1030),)),
                         [{"site": "0x100c", "target": "0x1030"}])
        with self.assertRaises(ValueError):
            audit.verified_edges(self.elf, ((0x100c, 0x1034),))

    def test_same_binary_pin_required(self):
        with self.assertRaisesRegex(ValueError, "analysis_binary_sha256_mismatch"):
            audit.inspect(synthetic())

    def test_no_source_tool_diagnostic(self):
        with patch.object(audit.shutil, "which", return_value=None):
            code, encoded = audit.run()
        self.assertEqual(code, 2)
        report = json.loads(encoded)
        self.assertEqual(report["reason"], "unsquashfs_unavailable")
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertEqual(report["robot_commands"], 0)


if __name__ == "__main__":
    unittest.main()

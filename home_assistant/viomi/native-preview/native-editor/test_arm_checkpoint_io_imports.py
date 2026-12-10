#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Test actual relocation-backed call resolution on synthetic ELF only."""
import json
import struct
import unittest
from unittest.mock import patch

import arm_checkpoint_io_imports as audit
from test_arm_everest_dynamic_imports import fixture


def call_fixture():
    raw = bytearray(fixture().raw)
    # A32 BL from 0x1100 to the known synthetic PLT at 0x1000.
    struct.pack_into("<I",raw,0x200,
                     0xeb000000 | (((0x1000-0x1108)//4) & 0xffffff))
    return audit.audit.ELF32ARM(bytes(raw))


class CheckpointImportTests(unittest.TestCase):
    def test_exact_relocation_bound_call(self):
        elf = call_fixture()
        _,slots = audit.dynamic.import_slots(elf)
        row = audit.direct_call(elf, slots, 0x1100, 0x1000)
        self.assertEqual(row["relocation_bound_import"], "_Znwj")
        self.assertTrue(row["classic_plt_shape"])
        self.assertFalse(row["conditional"])
        report = audit.interval_calls(elf, slots, 0x1100, 0x1104)
        self.assertEqual(report["direct_bl_count"], 1)
        self.assertEqual(report["imports"], {"_Znwj":1})
        self.assertEqual(report["unresolved_or_local_calls"], [])

    def test_no_guess_without_relocation_and_wrong_target(self):
        elf = call_fixture()
        self.assertIsNone(audit.direct_call(elf,{},0x1100)["relocation_bound_import"])
        with self.assertRaises(ValueError):
            audit.direct_call(elf,{},0x1100,0x1004)
        with self.assertRaises(ValueError):
            audit.direct_call(elf,{},0x1104)

    def test_exact_add_semantics_accept_equivalent_immediate_encodings(self):
        for word in (0xe2841e2c, 0xe2841d0b):
            self.assertTrue(audit.add_immediate(word, rd=1, rn=4, offset=0x2c0))
        for word in (0xe2941e2c, 0x02841e2c, 0xe2842e2c,
                     0xe2851e2c, 0xe2441e2c, 0xe2841e2d,
                     0xe0841002, None):
            with self.subTest(word=word):
                self.assertFalse(audit.add_immediate(word, rd=1, rn=4, offset=0x2c0))

    def test_fixed_anchor_failure_identifies_address(self):
        elf = call_fixture()
        with patch.object(audit, "WORDS", {0x1100: 0}), \
             patch.object(audit, "CATALOGUE_OBJECT_ADD", 0x1104):
            with self.assertRaisesRegex(ValueError, "previous_checkpoint_instruction_mismatch_00001100"):
                audit.verify_anchors(elf)
        raw = bytearray(elf.raw)
        struct.pack_into("<I",raw,0x204,0xe2841d0b)
        elf = audit.audit.ELF32ARM(bytes(raw))
        with patch.object(audit, "WORDS", {0x1100: audit.relative.u32(elf, 0x1100)}), \
             patch.object(audit, "CATALOGUE_OBJECT_ADD", 0x1104):
            result = audit.verify_anchors(elf)
            self.assertEqual(result["exact_checkpoint_words_verified"], 1)
            self.assertTrue(result["catalogue_object_add_semantics_verified"])
            self.assertEqual(result["catalogue_object_add_word"], "0xe2841d0b")

    def test_source_pinning_and_no_tool(self):
        with self.assertRaisesRegex(ValueError,"analysis_binary_sha256_mismatch"):
            audit.inspect(call_fixture().raw)
        with patch.object(audit.shutil,"which",return_value=None):
            code, encoded = audit.run()
        self.assertEqual(code,2)
        report = json.loads(encoded)
        self.assertEqual(report["reason"],"unsquashfs_unavailable")
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertFalse(report["navigation_authorized"])


if __name__ == "__main__":
    unittest.main()

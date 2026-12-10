#!/usr/bin/env python3
"""Independent synthetic ARM and relocation fixtures, no device access."""
import struct
import unittest
from unittest.mock import patch

import observe_runtime_checkpoint_binding as probe
from test_arm_checkpoint_calls import synthetic
from test_arm_everest_dynamic_imports import fixture


class RuntimeCheckpointBindingTests(unittest.TestCase):
    def test_exact_operands_and_literal_reference(self):
        elf=probe.ELF32ARM(synthetic())
        self.assertTrue(probe.literal_pair(elf,0x1034,1,{0x2030}))
        self.assertFalse(probe.literal_pair(elf,0x1034,2,{0x2030}))
        self.assertFalse(probe.literal_pair(elf,0x1034,1,{0x2000}))
        self.assertFalse(probe.literal_pair(elf,0x3000,1,{0x2030}))
        self.assertEqual(probe.branch_target(elf,0x100c),0x1030)
        self.assertIsNone(probe.branch_target(elf,0x1030))
        self.assertTrue(probe.match_word(elf,0x1008,0xe59f0008))
        self.assertFalse(probe.match_word(elf,0x2000,probe.relative.u32(elf,0x2000)))

    def test_add_checks_semantics_not_one_encoding(self):
        for word in (0xe2841e2c,0xe2841d0b):
            self.assertTrue(probe.match_add(word,1,4,0x2c0))
        for word in (0xe2941e2c,0xe2842e2c,0xe2851e2c,
                     0x02841e2c,0xe2441e2c,0xe2841e2d,None):
            self.assertFalse(probe.match_add(word,1,4,0x2c0))

    def test_import_must_be_relocation_bound(self):
        raw=bytearray(fixture().raw)
        struct.pack_into("<I",raw,0x200,
                         0xeb000000 | (((0x1000-0x1108)//4)&0xffffff))
        elf=probe.ELF32ARM(bytes(raw))
        _,slots=probe.dynamic.import_slots(elf)
        self.assertTrue(probe.match_import(elf,slots,0x1100,("_Znwj",)))
        self.assertFalse(probe.match_import(elf,{},0x1100,("_Znwj",)))
        self.assertFalse(probe.match_import(elf,slots,0x1100,("fopen",)))
        self.assertFalse(probe.match_import(elf,slots,0x1104,("_Znwj",)))

    def test_unknown_build_is_reported_not_assumed(self):
        result=probe.analyze(synthetic())
        self.assertEqual(result["matched_anchor_count"],0)
        self.assertGreater(result["total_anchor_count"],50)
        self.assertFalse(result["runtime_specific_checkpoint_anchors_match"])
        self.assertFalse(result["runtime_catalogue_candidate_anchors_match"])
        self.assertIsNone(result["common_writer_direct_bl_to_catalogue_candidate"])
        self.assertFalse(result["full_register_dataflow_verified"])
        self.assertFalse(result["runtime_writer_semantics_verified"])
        self.assertFalse(result["firmware_map_write_authorized"])
        self.assertFalse(result["navigation_authorized"])
        self.assertNotIn("words_le_hex",repr(result))

    def test_group_failures_and_bounded_direct_edge_scan(self):
        self.assertEqual(probe.report_checks({"yes":True,"no":False}),
                         {"checked":2,"matched":1,"all_match":False,
                          "failed_labels":["no"]})
        self.assertFalse(probe.report_checks({})["all_match"])
        with patch.object(probe,"WRITER",(0x1000,0x1020)), \
             patch.object(probe,"CATALOGUE",(0x1030,0x1040)):
            r=probe.analyze(synthetic())
        self.assertTrue(r["common_writer_bounded_bl_scan_available"])
        self.assertTrue(r["common_writer_direct_bl_to_catalogue_candidate"])
        self.assertFalse(r["writer_isolation_verified"])
        self.assertFalse(r["binary_bytes_exported"])


if __name__=="__main__":
    unittest.main()

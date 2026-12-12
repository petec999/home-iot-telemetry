#!/usr/bin/env python3
"""Synthetic ELF tests for runtime-specific evidence, no robot access."""
import struct
import unittest
from unittest.mock import patch

import observe_runtime_checkpoint_calls as probe
from test_arm_checkpoint_calls import synthetic
from test_arm_everest_dynamic_imports import fixture


class RuntimeCheckpointTests(unittest.TestCase):
    def test_literal_discovery_independent_of_stock_addresses(self):
        blob=synthetic()
        with patch.object(probe.audit,"WINDOWS",{"unrelated":(0x900000,0x900004)}):
            r=probe.analyze(blob)
        self.assertFalse(r["discovery_uses_stock_virtual_addresses"])
        self.assertEqual(r["literal_evidence"]["finished_grid"]["exact_literal_count"],1)
        self.assertEqual(r["literal_evidence"]["unfinished_grid"]["exact_literal_count"],1)
        self.assertIn("0x1008",[v["site"] for v in r["literal_evidence"]["finished_grid"]["samples"]])
        self.assertIn("0x1034",[v["site"] for v in r["literal_evidence"]["unfinished_grid"]["samples"]])
        self.assertFalse(r["runtime_writer_semantics_verified"])
        self.assertFalse(r["firmware_map_write_authorized"])
        self.assertFalse(r["binary_bytes_exported"])

    def test_exact_diagnostic_and_nearby_calls(self):
        blob=bytearray(synthetic())
        blob[0x200:0x280]=bytes(0x80)
        raw=b"[CEntitySlamCarto] save finished slam data ! \n\0"
        blob[0x200:0x200+len(raw)]=raw
        r=probe.analyze(bytes(blob))
        item=r["literal_evidence"]["diagnostic_save_finished"]
        self.assertEqual(item["exact_literal_count"],1)
        self.assertEqual(item["reference_count"],1)
        self.assertIn({"site":"0x100c","target":"0x1030",
                       "role":"local_or_unresolved","conditional":False},
                      item["samples"][0]["nearby_call_candidates"])
        self.assertNotIn("[CEntitySlamCarto]",repr(r))

    def test_actual_relocation_and_plt_call_not_address_guess(self):
        raw=bytearray(fixture().raw)
        # A32 BL from 0x1100 to the independent synthetic PLT 0x1000.
        struct.pack_into("<I",raw,0x200,
                         0xeb000000 | (((0x1000-0x1108)//4)&0xffffff))
        with patch.object(probe,"IMPORTS",{"_Znwj":"write_object"}):
            r=probe.analyze(bytes(raw))
        self.assertEqual(r["dynamic_relocation_status"],"parsed_dynamic_relocations")
        self.assertEqual(r["relocation_import_roles"]["write_object"],1)
        self.assertEqual(r["recognized_plt_stubs"]["write_object"],1)
        self.assertEqual(r["direct_import_call_candidates"]["write_object"],1)
        self.assertEqual(r["nearby_writer_call_triples"]["candidate_count"],0)

    def test_writer_triples_are_bounded_candidates_only(self):
        events=[(0x1000,0x2000,"output_open"),(0x1010,0x2000,"write_object"),
                (0x1020,0x2000,"output_close"),
                (0x1200,0x2000,"output_open"),(0x1210,0x2000,"write_object"),
                (0x1220,0x3000,"output_close")]
        r=probe.writer_clusters(events)
        self.assertEqual(r["candidate_count"],1)
        self.assertEqual(r["samples"][0]["write_site"],"0x1010")
        self.assertFalse(r["samples"][0]["same_function_verified"])

    def test_refused_reader_never_reports_write_authority(self):
        with patch.object(probe.active,"run",side_effect=ValueError("private-error")):
            with patch("builtins.print") as printed:
                self.assertEqual(probe.main(),2)
        text=printed.call_args.args[0]
        self.assertIn('"firmware_map_write_authorized":false',text)
        self.assertNotIn("private-error",text)


if __name__=="__main__":
    unittest.main()

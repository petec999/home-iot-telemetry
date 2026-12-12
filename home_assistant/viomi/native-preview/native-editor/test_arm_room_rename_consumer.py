#!/usr/bin/env python3
"""Synthetic RX/RW storage strings and bounded ARM code evidence."""
import struct
import unittest
from test_arm_room_rename_contract import fixture
from test_arm_room_parser_contract import movwide,bl
from trace_stock_room_dispatch import ELF32ARM
import arm_room_rename_consumer as audit

class ConsumerEvidenceTests(unittest.TestCase):
    def make(self):
        raw=bytearray(fixture())
        # RX rodata and a separate non-executable segment.
        text=b"/mnt/UDISK/log/customer_map_list_path.plan\0"
        raw[0x4b0:0x4b0+len(text)]=text
        s=b"CSchemeData\0"
        raw[0x5b0:0x5b0+len(s)]=s
        struct.pack_into("<II",raw,0x450,movwide(False,1,0x13b0),movwide(True,1,0x13b0))
        struct.pack_into("<I",raw,0x458,bl(0x1358,0x1130))
        struct.pack_into("<I",raw,0x45c,0xe12fff1e)
        return ELF32ARM(bytes(raw))

    def test_rx_and_non_executable_strings(self):
        report=audit.storage_evidence(self.make())
        self.assertTrue(report["rx_segments_included"])
        r=report["known_fragments"]["customer_map_list_path"]
        self.assertEqual(r["fragment_hits"],1)
        self.assertEqual(r["hits_in_rx"],1)
        self.assertEqual(r["bounded_ascii_cstring_candidates"],1)
        self.assertEqual(r["a32_mov_pair_candidates"],["0x1350"])
        s=report["known_fragments"]["CSchemeData"]
        self.assertEqual(s["fragment_hits"],1)
        self.assertEqual(s["hits_in_rx"],0)
        self.assertNotIn("/mnt/UDISK",repr(report))
        self.assertFalse(report["full_storage_call_flow_verified"])

    def test_span_does_not_claim_runtime_or_persistence(self):
        result=audit.span(self.make(),0x1350,0x1360)
        self.assertEqual(result["bytes"],16)
        self.assertEqual(result["return_candidates"],["0x135c"])
        self.assertEqual(result["direct_branches"][0]["target"],"0x1130")
        self.assertFalse(result["runtime_reachability_verified"])
        self.assertFalse(result["exact_function_extent_verified"])
        with self.assertRaises(ValueError):
            audit.span(self.make(),0x13fc,0x1404)
        with self.assertRaises(ValueError):
            audit.handler_evidence(self.make())

    def test_cap_detects_another_hit(self):
        raw=bytearray(fixture())
        data=b"CSchemeData\0CSchemeData\0"
        raw[0x5b0:0x5b0+len(data)]=data
        row,_=audit._literal_candidates(ELF32ARM(bytes(raw)),"CSchemeData",cap=1)
        self.assertEqual(row["fragment_hits"],1)
        self.assertTrue(row["fragment_count_truncated"])

if __name__=="__main__":
    unittest.main()

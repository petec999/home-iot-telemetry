#!/usr/bin/env python3
"""Synthetic bounded A32 branch graph tests; no actual firmware or maps."""
import struct
import unittest
from test_arm_room_rename_contract import fixture
from trace_stock_room_dispatch import ELF32ARM
import arm_everest_case_trace as audit

def make():
    raw=bytearray(fixture())
    words={
        0x1350:0xe3a00001, # mov r0,#1
        0x1354:0x0a000002, # beq 0x1364
        0x1358:0xebffff74, # bl 0x1130 (synthetic)
        0x135c:0xea000002, # b 0x136c
        0x1360:0xebffff74, # skipped word
        0x1364:0xe590f000, # ldr pc,[r0]
        0x1368:0xebffff74, # must not follow indirect PC write
        0x136c:0xe12fff1e, # bx lr
    }
    for pc,word in words.items():
        struct.pack_into("<I",raw,0x100+pc-0x1000,word)
    return ELF32ARM(bytes(raw))

class CaseTraceTests(unittest.TestCase):
    def test_branches_and_unknown_pc_writes(self):
        r=audit.trace(make(),0x1350,0x1350,0x1370)
        self.assertEqual(r["instructions_visited"],6)
        self.assertEqual([x["start"] for x in r["words_by_contiguous_range"]],
                         ["0x1350","0x1364","0x136c"])
        self.assertEqual(len(r["a32_direct_call_targets"]),1)
        self.assertEqual({x["kind"] for x in r["unconditional_and_conditional_stop_sites"]},
                         {"return","indirect_jump"})
        self.assertFalse(r["complete_cfg_verified"])
        self.assertFalse(r["runtime_reachability_verified"])

    def test_limit_and_escape(self):
        r=audit.trace(make(),0x1350,0x1350,0x1370,max_steps=2)
        self.assertTrue(r["worklist_truncated"])
        r=audit.trace(make(),0x1350,0x1350,0x135c)
        self.assertEqual(r["bounded_range_exits"],["0x135c","0x1364"])
        with self.assertRaises(ValueError):
            audit.trace(make(),0x1350,0x1350,0x1404)

    def test_control_classification(self):
        for word,kind in ((0xe8bd8000,"return"),(0xe8b08000,"indirect_jump"),
                          (0xe12fff33,"indirect_call"),(0xe1a0f00e,"return"),
                          (0xe59ff004,"indirect_jump"),(0xef000000,"unsupported")):
            self.assertEqual(audit.classify(word,0x1000)[0],kind)
        self.assertEqual(audit.classify(0x012fff1e,0x1000),("return",True,None))

    def test_direct_caller_scan_counts_exact_target(self):
        r=audit.trace(make(),0x1350,0x1350,0x1370)
        target=int(r["a32_direct_call_targets"][0],16)
        callers=audit._find_callers(make(),{target})
        self.assertIn("0x1358",callers[hex(target)]["sites"])
        self.assertFalse(callers[hex(target)]["list_truncated"])

if __name__=="__main__":
    unittest.main()

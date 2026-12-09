#!/usr/bin/env python3
"""Independent synthetic ARM branch context for Viomi room RPC method xrefs."""
from __future__ import annotations

from pathlib import Path
import struct
import unittest

import arm_room_call_windows as calls
from trace_stock_room_dispatch import ELF32ARM
from test_arm_relative_room_xrefs import address_fixture


def _bl(pc,target,condition=14):
    offset=target-(pc+8)
    if offset%4 or not -(1<<25)<=offset<1<<25:
        raise ValueError("Unrepresentable ARM branch fixture")
    return (condition<<28)|0x0b000000|((offset>>2)&0xffffff)


def _b(pc,target,condition=1):
    offset=target-(pc+8)
    if offset%4:
        raise ValueError("Unrepresentable ARM branch fixture")
    return (condition<<28)|0x0a000000|((offset>>2)&0xffffff)


def with_dispatch_branches():
    blob=bytearray(address_fixture())
    # MOVW/MOVT at 0x1040/0x1044 construct a pointer to arrange_room;
    # then a synthetic call to a same-ELF parser thunk at 0x1070,
    # followed by a conditional jump to 0x1060.
    struct.pack_into("<I",blob,0x148,_bl(0x1048,0x1070))
    struct.pack_into("<I",blob,0x14c,_b(0x104c,0x1060))
    return bytes(blob)


class RoomCallWindowsTests(unittest.TestCase):
    def test_arm_conditional_branch_and_direct_bl_targets(self):
        for pc,target,condition in (
                (0x1048,0x1070,14),
                (0x1050,0x1000,1),
                (0x1054,0x1064,0)):
            code=_bl(pc,target,condition)
            result=calls.decode_a32_branch(code,pc)
            self.assertEqual(result["kind"],"BL")
            self.assertEqual(result["destination"],target)
            self.assertEqual(result["condition"],condition)
            self.assertTrue(result["direct"])
        branch=calls.decode_a32_branch(_b(0x104c,0x1060),0x104c)
        self.assertEqual(branch["kind"],"B")
        self.assertEqual(branch["destination"],0x1060)
        self.assertEqual(branch["condition"],1)
        self.assertEqual(
            calls.decode_a32_branch(0xe12fff33,0x1050)["kind"],
            "BLX_REGISTER")

    def test_context_correlates_string_xref_to_candidate_calls(self):
        elf=ELF32ARM(with_dispatch_branches())
        result=calls.branch_window(elf,0x1040,0x1400,before=0,after=12)
        self.assertEqual(result["string_xref_site"],0x1040)
        self.assertEqual(result["direct_bl_targets_after_xref"],[0x1070])
        entry=next(x for x in result["branches"] if x["site"]==0x1048)
        self.assertEqual(entry["kind"],"BL")
        self.assertEqual(entry["destination"],0x1070)
        conditional=next(x for x in result["branches"] if x["site"]==0x104c)
        self.assertEqual(conditional["kind"],"B")
        self.assertEqual(conditional["condition"],1)
        self.assertFalse(result["possible_branch_flow_confirmed"])

    def test_full_report_is_no_write_and_no_control_flow_proof(self):
        elf=ELF32ARM(with_dispatch_branches())
        report=calls.analyze(elf)
        self.assertEqual(report["format"],"viomi-v8-static-arm-room-rpc-call-context-v1")
        item=report["method_context"]["arrange_room"]
        self.assertEqual(item["a32_movw_movt_xref_sites"],1)
        self.assertIn("0x1070",item["nearby_branch_candidates"][0]
                      ["direct_call_targets_after_string"])
        self.assertFalse(item["handler_or_request_schema_verified"])
        self.assertFalse(report["native_rpc_dispatch_verified"])
        self.assertFalse(report["firmware_native_room_write_authorized"])
        self.assertFalse(report["room_edit_handler_verified"])
        self.assertEqual(report["robot_commands"],0)

    def test_reject_arbitrary_method_and_unqualified_pointer(self):
        elf=ELF32ARM(with_dispatch_branches())
        for site,target in ((0x1040,0x1337),(0x1008,0x1400),
                            (0x1042,0x1400),(-1,0x1400)):
            with self.subTest(site=site,target=target):
                with self.assertRaises((ValueError,TypeError)):
                    calls.branch_window(elf,site,target)

    def test_bounded_scan_does_not_read_nonmapped_addresses(self):
        elf=ELF32ARM(with_dispatch_branches())
        with self.assertRaises(ValueError):
            calls.branch_window(elf,0x1040,0x1400,after=200)
        with self.assertRaises(ValueError):
            calls.branch_window(elf,0x1040,0x1400,before=100)

    def test_no_robot_or_filesystem_side_effects(self):
        text=Path(calls.__file__).read_text()
        for forbidden in ("subprocess","paramiko","urllib.request",
                          "import socket","sendCommand(","raw_command(",
                          "vacuum.start","os.replace(","shutil.copy","mkfs",
                          "adb shell"):
            self.assertNotIn(forbidden,text)


if __name__=="__main__":
    unittest.main()

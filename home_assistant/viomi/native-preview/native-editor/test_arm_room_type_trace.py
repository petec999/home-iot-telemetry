#!/usr/bin/env python3
"""Synthetic ELF32 A32 register/stack provenance; no stock firmware or robot."""
from __future__ import annotations

from pathlib import Path
import struct
import unittest

import arm_room_type_trace as trace
from trace_stock_room_dispatch import ELF32ARM
from test_arm_room_parser_contract import spaced_json_access_fixture
from test_arm_room_value_flow import cmp_imm, branch


def _offset(va):
    return 0x100+va-0x1000


def _fixture(*,mode="mov"):
    data=bytearray(spaced_json_access_fixture())
    # Replace *empty* synthetic code with genuine A32 no-ops; never touch
    # MOVW/MOVT/BL key-accessor sequences.
    for pc in range(0x1190,0x11c8,4):
        offset=_offset(pc)
        if struct.unpack_from("<I",data,offset)[0]==0:
            struct.pack_into("<I",data,offset,trace.NOP)
    if mode=="stack":
        struct.pack_into("<I",data,_offset(0x1190),0xe58d000c) # STR r0,[sp,#12]
        struct.pack_into("<I",data,_offset(0x11a8),0xe59d400c) # LDR r4,[sp,#12]
    else:
        struct.pack_into("<I",data,_offset(0x1190),0xe1a04000) # MOV r4,r0
        if mode=="overwritten":
            struct.pack_into("<I",data,_offset(0x11a8),0xe1a04003) # MOV r4,r3
        if mode=="unknown":
            struct.pack_into("<I",data,_offset(0x11a8),0xe2844001) # ADD r4,r4,#1
        if mode=="branch":
            struct.pack_into("<I",data,_offset(0x11a8),
                             branch(0x11a8,0x11c0,14))
    struct.pack_into("<I",data,_offset(0x11c0),cmp_imm(4,1))
    struct.pack_into("<I",data,_offset(0x11c4),
                     branch(0x11c4,0x11e0,1))
    return bytes(data)


class TypePrefixTracerTests(unittest.TestCase):
    def test_return_in_r0_moved_to_callee_saved_register(self):
        report=trace.analyze(ELF32ARM(_fixture()))
        self.assertEqual(report["native_field_string_and_BL_verified"],True)
        self.assertEqual(report["type_accessor_call_offset"],"0x2c")
        self.assertEqual(report["scan_end_before_pointArr_offset"],"0x68")
        candidates=report["type_return_to_compare_candidates"]
        self.assertEqual(len(candidates),1)
        self.assertEqual(candidates[0]["register"],4)
        self.assertEqual(candidates[0]["immediate"],1)
        self.assertEqual(candidates[0]["branch_condition"],"NE")
        self.assertFalse(candidates[0]["type_accessor_return_is_numeric_verified"])
        self.assertFalse(report["type_0_or_1_meaning_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertEqual(report["robot_commands"],0)

    def test_stack_saved_source_carries_across_subsequent_accessor_calls(self):
        report=trace.analyze(ELF32ARM(_fixture(mode="stack")))
        self.assertEqual(report["type_return_to_compare_candidates"][0]["register"],4)
        self.assertFalse(report["stack_alias_and_callee_memory_effects_verified"])

    def test_register_clobber_is_not_mistaken_for_type(self):
        report=trace.analyze(ELF32ARM(_fixture(mode="overwritten")))
        self.assertEqual(report["type_return_to_compare_candidates"],[])
        self.assertEqual(report["stop_reason"],"control_flow_branch")

    def test_unknown_instruction_and_control_flow_fail_closed(self):
        for mode,reason in (("unknown","unsupported_instruction"),
                            ("branch","control_flow_branch")):
            with self.subTest(mode=mode):
                report=trace.analyze(ELF32ARM(_fixture(mode=mode)))
                self.assertEqual(report["stop_reason"],reason)
                self.assertEqual(report["type_return_to_compare_candidates"],[])
                self.assertFalse(report["full_cfg_verified"])

    def test_predicated_operations_are_not_assumed_unconditional(self):
        data=bytearray(_fixture())
        struct.pack_into("<I",data,_offset(0x1190),0x01a04000) # MOVEQ r4,r0
        report=trace.analyze(ELF32ARM(bytes(data)))
        self.assertEqual(report["stop_reason"],"unsupported_instruction")
        self.assertEqual(report["type_return_to_compare_candidates"],[])

    def test_unknown_type_access_or_untrusted_span_refused(self):
        data=bytearray(_fixture())
        # Remove required 'type' token while leaving all other key strings.
        data[0x500+0x70:0x500+0x75]=b"other"
        with self.assertRaises((ValueError,TypeError)):
            trace.analyze(ELF32ARM(bytes(data)))
        with self.assertRaises((ValueError,TypeError)):
            trace.scan(ELF32ARM(_fixture()),0x1191,0x11c8,0x1130)

    def test_readonly_and_public_report_has_no_private_payload(self):
        report=trace.analyze(ELF32ARM(_fixture()))
        self.assertNotIn("sample_wire_payload",report)
        self.assertNotIn("native_room_id",report)
        self.assertNotIn("private_map_geometry",report)
        self.assertFalse(report["source_is_numeric_type_verified"])
        self.assertFalse(report["firmware_executed"])
        src=Path(trace.__file__).read_text()
        for forbidden in ("import subprocess","paramiko","urllib.request",
                          "import socket","requests.get","raw_command(",
                          "sendCommand(","vacuum.start","os.replace(",
                          "shutil.copy","mkfs","adb shell"):
            self.assertNotIn(forbidden,src)


if __name__=="__main__":
    unittest.main()

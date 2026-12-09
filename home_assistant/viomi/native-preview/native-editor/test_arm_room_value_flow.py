#!/usr/bin/env python3
"""Independent synthetic ARM32 fixture for bounded Viomi native JSON control flow.

This test constructs A32 CMP, BEQ/BNE and BL instructions from raw opcode
fields in a fabricated ELF32 image. No device, HA, firmware execution,
native map data or room write.
"""
from __future__ import annotations

from pathlib import Path
import struct
import unittest

import arm_room_value_flow as flow
from trace_stock_room_dispatch import ELF32ARM
from test_arm_room_parser_contract import spaced_json_access_fixture,bl


def cmp_imm(register,imm,condition=14):
    assert 0<=register<=15 and 0<=imm<=255
    return (condition<<28)|0x03500000|(register<<16)|imm


def tst_imm(register,imm):
    return 0xe3100000|(register<<16)|imm


def mov_imm(register,imm):
    return 0xe3a00000|(register<<12)|imm


def branch(pc,dest,condition=1):
    offset=dest-(pc+8)
    assert offset%4==0 and -(1<<25)<=offset<1<<25
    return (condition<<28)|0x0a000000|((offset>>2)&0xffffff)


def fixture_with_value_branches():
    blob=bytearray(spaced_json_access_fixture())
    # Native type key is at 0x1180; common key accessor BL 0x118c.
    # An immediate comparison with zero followed by BNE, fabricated
    # to show what a candidate split-vs-join branch would look like.
    struct.pack_into("<I",blob,0x100+(0x1190-0x1000),cmp_imm(4,0))
    struct.pack_into("<I",blob,0x100+(0x1194-0x1000),
                     branch(0x1194,0x11e0,1))
    # mapID field accessor BL at 0x1174; sample scalar converter call.
    struct.pack_into("<I",blob,0x100+(0x1178-0x1000),
                     bl(0x1178,0x1138))
    # pointArr field accessor BL at 0x11d4; example array-helper call.
    struct.pack_into("<I",blob,0x100+(0x11d8-0x1000),
                     bl(0x11d8,0x1140))
    # roomArr is final key; sample second compare and explicit enum 1.
    struct.pack_into("<I",blob,0x100+(0x11f0-0x1000),cmp_imm(5,1))
    struct.pack_into("<I",blob,0x100+(0x11f4-0x1000),
                     branch(0x11f4,0x1208,0))
    struct.pack_into("<I",blob,0x100+(0x11f8-0x1000),mov_imm(6,1))
    struct.pack_into("<I",blob,0x100+(0x11fc-0x1000),tst_imm(6,1))
    return bytes(blob)


class StaticJsonValueFlowTest(unittest.TestCase):
    def test_decode_independent_a32_immediate_instructions(self):
        cmp=flow.immediate_compare(cmp_imm(4,0))
        self.assertEqual(cmp["operator"],"CMP")
        self.assertEqual(cmp["register"],4)
        self.assertEqual(cmp["immediate"],0)
        self.assertEqual(cmp["condition"],14)
        tst=flow.immediate_compare(tst_imm(6,1))
        self.assertEqual(tst["operator"],"TST")
        self.assertEqual(tst["immediate"],1)
        mov=flow.immediate_move(mov_imm(6,1))
        self.assertEqual(mov["operator"],"MOV")
        self.assertEqual(mov["register"],6)
        self.assertEqual(mov["immediate"],1)

    def test_parser_field_windows_partition_code_without_cross_field_attribution(self):
        elf=ELF32ARM(fixture_with_value_branches())
        report=flow.analyze(elf)
        self.assertTrue(report["native_parser_key_access_verified"])
        self.assertEqual(report["known_field_count"],6)
        self.assertFalse(report["type_0_or_1_meaning_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        fields=report["json_field_evidence"]
        self.assertEqual(list(fields),["mapID","type","roomID",
                                       "lang","pointArr","roomArr"])
        self.assertEqual(fields["mapID"]["calls"][0]["target"],"0x1138")
        self.assertEqual(fields["pointArr"]["calls"][0]["target"],"0x1140")
        compare=fields["type"]["immediate_compares"]
        self.assertEqual(len(compare),1)
        self.assertEqual(compare[0]["operator"],"CMP")
        self.assertEqual(compare[0]["immediate"],0)
        pair=fields["type"]["nearby_compare_branch_candidates"][0]
        self.assertEqual(pair["branch_condition"],"NE")
        self.assertEqual(pair["constant"],0)
        self.assertTrue(any(x["immediate"]==1 for x in
                            fields["roomArr"]["immediate_compares"]))
        self.assertFalse(fields["roomArr"]["runtime_value_types_verified"])
        self.assertFalse(fields["roomArr"]["split_vs_merge_enum_confirmed"])
        self.assertEqual(report["robot_commands"],0)

    def test_nonadjacent_and_predicated_comparisons_not_associated(self):
        # Exercise the bounded decoder directly. Changing instructions near
        # type in the whole ELF would overwrite the next verified JSON key.
        for variant in ("intervening_cmp","intervening_bl",
                        "predicated_cmp"):
            blob=bytearray(fixture_with_value_branches())
            offset=lambda va:0x100+(va-0x1000)
            if variant=="intervening_cmp":
                struct.pack_into("<I",blob,offset(0x11f0),cmp_imm(4,0))
                struct.pack_into("<I",blob,offset(0x11f4),cmp_imm(5,1))
                struct.pack_into("<I",blob,offset(0x11f8),
                                 branch(0x11f8,0x1208,1))
            elif variant=="intervening_bl":
                struct.pack_into("<I",blob,offset(0x11f0),cmp_imm(4,0))
                struct.pack_into("<I",blob,offset(0x11f4),
                                 bl(0x11f4,0x1138))
                struct.pack_into("<I",blob,offset(0x11f8),
                                 branch(0x11f8,0x1208,1))
            else:
                struct.pack_into("<I",blob,offset(0x11f0),
                                 cmp_imm(4,0,condition=0))
                struct.pack_into("<I",blob,offset(0x11f4),
                                 branch(0x11f4,0x1208,1))
                struct.pack_into("<I",blob,offset(0x11f8),mov_imm(6,1))
            report=flow.window(ELF32ARM(bytes(blob)),0x11f0,0x1200,0x1130)
            candidates=report["nearby_compare_branch_candidates"]
            if variant=="intervening_cmp":
                self.assertNotIn(0,[c["constant"] for c in candidates])
                self.assertIn(1,[c["constant"] for c in candidates])
            else:
                self.assertEqual(candidates,[])
            self.assertFalse(report["split_vs_merge_enum_confirmed"])

    def test_absence_of_comparisons_is_not_support_for_enum(self):
        elf=ELF32ARM(spaced_json_access_fixture())
        fields=flow.analyze(elf)["json_field_evidence"]
        self.assertEqual(fields["type"]["nearby_compare_branch_candidates"],[])
        self.assertFalse(fields["type"]["split_vs_merge_enum_confirmed"])

    def test_compare_decoder_rejects_non_immediate_data_operations(self):
        self.assertIsNone(flow.immediate_compare(0xe1500001))
        self.assertIsNone(flow.immediate_compare(0xe5900000))
        self.assertIsNone(flow.immediate_compare(0xff500000))
        self.assertIsNone(flow.immediate_move(0xe0800001))
        self.assertIsNone(flow.immediate_move(0xffa00001))

    def test_invalid_span_and_unqualified_method_contract_fails_closed(self):
        elf=ELF32ARM(fixture_with_value_branches())
        with self.assertRaises((ValueError,TypeError)):
            flow.window(elf,0x1120,0x1500,0x1130)
        with self.assertRaises((ValueError,TypeError)):
            flow.window(elf,0x111f,0x1128,0x1130)
        invalid=bytearray(fixture_with_value_branches())
        invalid[0x500+0x10:0x500+0x10+12]=b"not_arrange!"
        with self.assertRaises((ValueError,TypeError)):
            flow.analyze(ELF32ARM(bytes(invalid)))

    def test_no_device_or_filesystem_write_capability(self):
        source=Path(flow.__file__).read_text()
        for bad in ("subprocess","paramiko","urllib.request","import socket",
                    "requests.get","raw_command(","sendCommand(",
                    "vacuum.start","os.replace(","shutil.copy","mkfs",
                    "adb shell"):
            self.assertNotIn(bad,source)


if __name__=="__main__":
    unittest.main()

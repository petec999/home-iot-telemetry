#!/usr/bin/env python3
"""Independent synthetic ARM32 phase-layout fixture; no real maps or robots."""
from __future__ import annotations

from pathlib import Path
import struct
import unittest

import arm_room_parser_phases as phases
from trace_stock_room_dispatch import ELF32ARM
from test_arm_room_parser_contract import spaced_json_access_fixture,bl,movwide
from test_arm_room_value_flow import cmp_imm,branch


def fixture_phases(*,change_last=False):
    data=bytearray(spaced_json_access_fixture())
    code=lambda va:0x100+(va-0x1000)
    # Rename parser entry at 0x1280, so that the two array parser
    # loops can contain distinct helper call traces.
    struct.pack_into("<I",data,code(0x1100),bl(0x1100,0x1280))
    # Clear the OLD roomArr key site/call before moving it.
    for pc in (0x11e0,0x11e4,0x11ec):
        struct.pack_into("<I",data,code(pc),0xe1a00000) # A32 MOV r0,r0
    # Place roomArr key at 0x1240 (same NUL-terminated string at 0x205d).
    struct.pack_into("<I",data,code(0x1240),movwide(False,2,0x205d))
    struct.pack_into("<I",data,code(0x1244),movwide(True,2,0x205d))
    struct.pack_into("<I",data,code(0x124c),bl(0x124c,0x1130))
    # One shared scalar validation guard after lang accessor at 0x11bc.
    struct.pack_into("<I",data,code(0x11c0),cmp_imm(3,0))
    struct.pack_into("<I",data,code(0x11c4),branch(0x11c4,0x1200,1))
    # pointArr: accessor at 0x11d4, then 5 native array-helper BL.
    targets=(0x1130,0x1140,0x1150,0x1160,0x1170)
    for i,pc in enumerate((0x11d8,0x11dc,0x11e0,0x11e4,0x11e8)):
        struct.pack_into("<I",data,code(pc),bl(pc,targets[i]))
    struct.pack_into("<I",data,code(0x1200),cmp_imm(6,2))
    struct.pack_into("<I",data,code(0x1204),branch(0x1204,0x1220,12))
    # roomArr: accessor at 0x124c, then 4 identical helper calls
    # followed by one different target. Correlation is NOT semantic proof.
    targets=(0x1130,0x1140,0x1150,0x1160,
             0x11f0 if change_last else 0x1180)
    for i,pc in enumerate((0x1250,0x1254,0x1258,0x125c,0x1260)):
        struct.pack_into("<I",data,code(pc),bl(pc,targets[i]))
    struct.pack_into("<I",data,code(0x1264),cmp_imm(7,1))
    struct.pack_into("<I",data,code(0x1268),branch(0x1268,0x1278,1))
    return bytes(data)


class RoomParserPhasesTests(unittest.TestCase):
    def test_three_distinct_bounded_phases_and_common_array_helpers(self):
        elf=ELF32ARM(fixture_phases())
        report=phases.analyze(elf)
        self.assertEqual(report["format"],"viomi-stock-v8-arrange-parser-phases-v1")
        self.assertEqual(set(report["phases"]),
                         {"after_four_scalar_keys","pointArr","roomArr"})
        self.assertEqual(report["point_and_room_arrays_common_initial_call_count"],4)
        self.assertEqual(report["point_and_room_arrays_common_initial_call_targets"],
                         ["0x1130","0x1140","0x1150","0x1160"])
        self.assertTrue(report["shared_array_parsing_helpers_observed"])
        point=report["phases"]["pointArr"]
        room=report["phases"]["roomArr"]
        scalar=report["phases"]["after_four_scalar_keys"]
        self.assertGreaterEqual(point["direct_call_count_capped"],5)
        self.assertGreaterEqual(room["direct_call_count_capped"],5)
        self.assertEqual(scalar["immediate_comparisons"][0]["constant"],0)
        self.assertEqual(point["immediate_comparisons"][0]["constant"],2)
        self.assertEqual(room["immediate_comparisons"][0]["constant"],1)
        self.assertFalse(report["type_0_or_1_meaning_verified"])
        self.assertFalse(report["type_value_to_route_dataflow_verified"])
        self.assertFalse(report["array_member_types_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertEqual(report["robot_commands"],0)

    def test_scalar_to_array_direct_branch_is_not_proof_of_type_semantics(self):
        report=phases.analyze(ELF32ARM(fixture_phases()))
        routes=report["direct_cross_phase_branch_candidates"]
        self.assertIn({
            "source_phase":"after_four_scalar_keys",
            "destination_phase":"pointArr",
            "branch_offset_from_parser":"0xc4",
            "target_offset_from_parser":"0x100",
            "branch_condition":"NE",
            "adjacent_unconditional_compare":{
                "operator":"CMP","immediate":0},
            "type_value_proven_as_branch_operand":False,
            "branch_reachability_verified":False,
        },routes)
        self.assertTrue(report["cross_phase_branch_candidate_scan_complete"])
        self.assertFalse(report["type_value_to_route_dataflow_verified"])

    def test_pointarr_branch_to_roomarr_is_only_a_cross_phase_candidate(self):
        blob=bytearray(fixture_phases())
        struct.pack_into("<I",blob,0x100+(0x1204-0x1000),
                         branch(0x1204,0x1250,12))
        report=phases.analyze(ELF32ARM(bytes(blob)))
        routes=report["direct_cross_phase_branch_candidates"]
        self.assertTrue(any(r["source_phase"]=="pointArr" and
                            r["destination_phase"]=="roomArr" and
                            r["branch_condition"]=="GT" and
                            r["adjacent_unconditional_compare"]=={
                                "operator":"CMP","immediate":2}
                            for r in routes))
        self.assertFalse(report["room_edit_firmware_supported"])

    def test_truncated_branch_evidence_cannot_be_called_complete(self):
        original=phases.MAX_REPORT_BRANCHES
        try:
            phases.MAX_REPORT_BRANCHES=0
            report=phases.analyze(ELF32ARM(fixture_phases()))
            self.assertFalse(report["cross_phase_branch_candidate_scan_complete"])
            self.assertEqual(report["direct_cross_phase_branch_candidates"],[])
            self.assertFalse(report["type_0_or_1_meaning_verified"])
        finally:
            phases.MAX_REPORT_BRANCHES=original

    def test_differing_array_path_is_never_the_same_semantics(self):
        elf=ELF32ARM(fixture_phases(change_last=True))
        report=phases.analyze(elf)
        self.assertEqual(report["point_and_room_arrays_common_initial_call_count"],4)
        self.assertTrue(report["shared_array_parsing_helpers_observed"])
        self.assertFalse(report["room_edit_firmware_supported"])

    def test_capped_array_trace_must_not_claim_full_comparison(self):
        original=phases.MAX_REPORT_CALLS
        try:
            phases.MAX_REPORT_CALLS=2
            report=phases.analyze(ELF32ARM(fixture_phases(change_last=True)))
            self.assertTrue(report["shared_array_parsing_helpers_observed"])
            self.assertFalse(report["array_call_trace_comparison_complete"])
            self.assertTrue(report["array_call_trace_prefix_only"])
            self.assertTrue(report["phases"]["pointArr"]["direct_calls_truncated"])
            self.assertGreater(report["phases"]["pointArr"]["direct_call_count_total"],2)
            self.assertFalse(report["room_edit_firmware_supported"])
        finally:
            phases.MAX_REPORT_CALLS=original

    def test_invalid_key_layout_or_unknown_dispatch_refused(self):
        malformed=bytearray(fixture_phases())
        # Corrupt native roomArr key text, preserving original code shape.
        malformed[0x500+(0x205d-0x2000):0x500+(0x205d-0x2000)+7]=b"invalid"
        with self.assertRaises((ValueError,TypeError)):
            phases.analyze(ELF32ARM(bytes(malformed)))
        malformed=bytearray(fixture_phases())
        # Redirect arrange_room dispatch handler BL away from 0x1160.
        struct.pack_into("<I",malformed,0x100+(0x1070+48-0x1000),
                         bl(0x10a0,0x2020))
        with self.assertRaises((ValueError,TypeError)):
            phases.analyze(ELF32ARM(bytes(malformed)))

    def test_no_device_or_filesystem_side_effects(self):
        text=Path(phases.__file__).read_text()
        for bad in ("import subprocess","paramiko","urllib.request","import socket",
                    "requests.get","raw_command(","sendCommand(",
                    "vacuum.start","os.replace(","shutil.copy","mkfs",
                    "adb shell"):
            self.assertNotIn(bad,text)


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Synthetic HA-independent stock-SquashFS PIC tracer integration tests."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,MagicMock

import probe_stock_room_pic as stock_pic
from test_arm_relative_room_xrefs import address_fixture
from test_arm_room_call_windows import with_dispatch_branches
from test_arm_room_parser_contract import synthetic_dispatch
from test_arm_room_value_flow import fixture_with_value_branches
from test_arm_room_parser_phases import fixture_phases
from test_arm_room_type_trace import _fixture as type_trace_fixture


class OfflinePicAuditTest(unittest.TestCase):
    def test_synthetic_vendor_elf_yields_only_unqualified_pic_evidence(self):
        record=stock_pic.inspect_bytes(address_fixture(),"RobotApp")
        self.assertEqual(record["status"],"inspected")
        self.assertGreater(record["executable_bytes"],0)
        data=record["method_evidence"]["arrange_room"]["candidate_addressing"]
        self.assertGreater(data["a32_ldr_add_pc"],0)
        self.assertGreater(data["thumb16_adr"],0)
        self.assertFalse(record["firmware_native_room_rpc_supported"])
        self.assertEqual(record["robot_commands"],0)
        self.assertNotIn("private",json.dumps(record))

    def test_known_arm_bl_context_stays_candidate_only(self):
        record=stock_pic.inspect_bytes(with_dispatch_branches(),"RobotApp")
        near=record["arm_direct_call_context"]["arrange_room"]
        self.assertEqual(near["code_reference_sites"],1)
        self.assertEqual(len(near["bounded_following_calls"]),1)
        self.assertTrue(any(x["target"]=="0x1070" for x in
                            near["bounded_following_calls"][0]
                                ["direct_bl_after_string"]))
        self.assertFalse(near["handler_verified"])
        self.assertFalse(record["firmware_native_room_rpc_supported"])

    def test_vendor_method_parser_keys_only_statically_correlated(self):
        record=stock_pic.inspect_bytes(synthetic_dispatch(),"RobotApp")
        schema=record["native_parser_schema_evidence"]
        self.assertEqual(schema["status"],
                         "static_dispatch_and_key_pattern_correlated")
        self.assertTrue(schema["same_comparator_in_three_command_cases"])
        self.assertEqual(schema["dispatch_cases"]["arrange_room"]
                         ["candidate_parser_entry"],"0x1160")
        self.assertIn("pointArr",
                      schema["arrange_parser_span"]["known_key_references"])
        self.assertFalse(schema["native_rpc_runtime_dispatch_confirmed"])
        self.assertFalse(schema["firmware_map_write_authorized"])
        self.assertFalse(record["firmware_native_room_rpc_supported"])

    def test_bounded_native_type_and_array_value_evidence_is_inert(self):
        record=stock_pic.inspect_bytes(fixture_with_value_branches(),"RobotApp")
        value=record["native_parser_value_flow_evidence"]
        self.assertEqual(value["status"],
                         "static_value_and_branch_evidence_collected")
        self.assertEqual(value["known_field_count"],6)
        self.assertEqual(value["json_field_evidence"]["type"]
                         ["immediate_compares"][0]["immediate"],0)
        self.assertFalse(value["type_0_or_1_meaning_verified"])
        self.assertFalse(value["json_value_types_verified"])
        self.assertFalse(value["firmware_map_write_authorized"])
        self.assertFalse(record["firmware_native_room_rpc_supported"])

    def test_scalar_and_array_phase_evidence_shares_only_a_call_prefix(self):
        record=stock_pic.inspect_bytes(fixture_phases(),"RobotApp")
        phase=record["native_parser_phase_evidence"]
        self.assertEqual(phase["status"],
                         "static_scalar_and_array_phase_evidence_collected")
        self.assertEqual(phase["shared_point_room_call_prefix_count"],4)
        self.assertEqual(phase["shared_point_room_call_targets"],
                         ["0x1130","0x1140","0x1150","0x1160"])
        self.assertEqual(set(phase["scalar_and_array_phase_summaries"]),
                         {"after_four_scalar_keys","pointArr","roomArr"})
        self.assertTrue(phase["array_call_trace_comparison_complete"])
        self.assertTrue(phase["cross_phase_branch_candidate_scan_complete"])
        self.assertIn({
            "source_phase":"after_four_scalar_keys",
            "destination_phase":"pointArr",
            "branch_offset_from_parser":"0x64",
            "target_offset_from_parser":"0xa0",
            "branch_condition":"NE",
            "adjacent_unconditional_compare":{"operator":"CMP","immediate":0},
            "type_value_proven_as_branch_operand":False,
            "branch_reachability_verified":False,
        },phase["candidate_cross_phase_branches"])
        self.assertFalse(phase["type_value_to_route_dataflow_verified"])
        self.assertFalse(phase["type_0_or_1_meaning_verified"])
        self.assertFalse(phase["firmware_map_write_authorized"])
        self.assertFalse(record["firmware_native_room_rpc_supported"])

    def test_type_return_prefix_in_firmware_probe_never_authorizes_rpc(self):
        record=stock_pic.inspect_bytes(type_trace_fixture(),"RobotApp")
        result=record["native_type_return_prefix_evidence"]
        self.assertEqual(result["status"],"bounded_type_return_prefix_examined")
        candidates=result["type_return_to_compare_candidates"]
        self.assertEqual(len(candidates),1)
        self.assertEqual(candidates[0]["immediate"],1)
        self.assertEqual(candidates[0]["branch_condition"],"NE")
        self.assertFalse(result["source_is_numeric_type_verified"])
        self.assertFalse(result["type_0_or_1_meaning_verified"])
        self.assertFalse(result["firmware_map_write_authorized"])
        self.assertFalse(record["firmware_native_room_rpc_supported"])
        self.assertEqual(record["robot_commands"],0)

    def test_both_vendor_roles_read_only_from_previous_squashfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"offline-analysis-fixture"
            folder.mkdir()
            image=folder/"image-00.bin"
            image.write_bytes(b"hsqs"+b"\0"*500)
            calls=[]
            def fake_run(argv,**kwargs):
                calls.append(tuple(argv))
                if "-ls" in argv:
                    return MagicMock(returncode=0,stdout=(
                       b"squashfs-root/usr/bin/RobotApp\n"
                       b"squashfs-root/usr/bin/everest-server\n"
                       b"squashfs-root/usr/bin/anything_else\n"))
                if "-cat" in argv:
                    if argv[-1].endswith("/RobotApp"):
                        return MagicMock(returncode=0,stdout=address_fixture())
                    if argv[-1].endswith("/everest-server"):
                        return MagicMock(returncode=0,stdout=address_fixture())
                    raise AssertionError("Unexpected extracted path")
                raise AssertionError("Unexpected shell")
            with patch.object(stock_pic.subprocess,"run",side_effect=fake_run):
                value=stock_pic.inspect_stock_image(image,root,"/usr/bin/unsquashfs")
            self.assertEqual(len(value),2)
            self.assertTrue(all(x["status"]=="inspected" for x in value))
            self.assertTrue(all(x["robot_commands"]==0 for x in value))
            self.assertTrue(all(c[0]=="/usr/bin/unsquashfs" and
                                "-processors" in c and "1" in c
                                for c in calls))
            self.assertEqual(len([c for c in calls if "-cat" in c]),2)

    def test_reject_unsupported_architecture_and_unknown_role(self):
        with self.assertRaises((ValueError,TypeError)):
            stock_pic.inspect_bytes(b"bad","RobotApp")
        with self.assertRaises((ValueError,TypeError)):
            stock_pic.inspect_bytes(address_fixture(),"attack")
        data=bytearray(address_fixture())
        data[4]=2 # Not ELF32.
        with self.assertRaises((ValueError,TypeError)):
            stock_pic.inspect_bytes(bytes(data),"RobotApp")

    def test_symlink_private_source_refused_before_any_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"offline-analysis-fixture"
            folder.mkdir()
            image=folder/"image-00.bin"
            image.write_bytes(b"hsqs"+b"\0"*500)
            alias=folder/"image-01.bin"
            alias.symlink_to(image)
            with patch.object(stock_pic.subprocess,"run") as call:
                with self.assertRaises((ValueError,TypeError)):
                    stock_pic.inspect_stock_image(alias,root,"/usr/bin/unsquashfs")
                call.assert_not_called()

    def test_exit_code_requires_a_real_elf(self):
        with patch.object(stock_pic,"run",return_value={
                "format":stock_pic.FORMAT,"native_elf_programs_inspected":0}):
            with patch("sys.argv",["probe_stock_room_pic.py"]):
                self.assertEqual(stock_pic.main(),2)
        with patch.object(stock_pic,"run",return_value={
                "format":stock_pic.FORMAT,"native_elf_programs_inspected":2}):
            with patch("sys.argv",["probe_stock_room_pic.py"]):
                self.assertEqual(stock_pic.main(),0)

    def test_no_robot_or_firmware_write_capabilities(self):
        code=Path(stock_pic.__file__).read_text()
        for forbidden in ("paramiko","requests.get","set_map(",
                          "sendCommand(","shutil.copy","mkfs",
                          "adb shell","os.replace(","firmware.install",
                          "shell_command."):
            self.assertNotIn(forbidden,code)
        self.assertNotIn('add_argument("--apply"',code)


if __name__=="__main__":
    unittest.main()

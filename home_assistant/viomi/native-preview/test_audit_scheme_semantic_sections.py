"""Offline synthetic checks for redacted read-only Viomi scheme grammar reporting."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

import audit_scheme_grid_consistency as grid
import audit_scheme_semantic_sections as report
from test_audit_scheme_grid_consistency import fixture, scheme


class FakeCodec:
    """Synthetic parser with schema shaped like pinned native_mrpt.scheme_file."""
    @staticmethod
    def scheme_file(raw):
        g=grid.grid_prefix(raw,scheme=True)
        changed=raw.endswith(b"changed")
        return {
            "version":1,"all_bytes_consumed":True,
            "grid":{"width":g["size"][0],"height":g["size"][1],
                    "cells_sha256":hashlib.sha256(g["cells"]).hexdigest(),
                    "cell_histogram":{1:len(g["cells"])},
                    "complete_grid_object_validated":True,
                    "settings_vector_sha256":"same"},
            "scheme_fields_4_8":[0,0],
            "two_poses":[[1.0,2.0,3.0],[4.0,5.0,6.0]],
            "pose_list":[["HIDDEN_COORDINATES"]] if changed else [],
            "areas":[{"name":"PRIVATE_ROOM"}] if changed else [],
            "walls":[],
            "doors":[],
            "extra_pose_list":[],
        }


class FakeBadCodec(FakeCodec):
    @staticmethod
    def scheme_file(raw):
        obj=FakeCodec.scheme_file(raw)
        obj["grid"]["cells_sha256"]="0"*64
        return obj


class SemanticTests(unittest.TestCase):
    def test_section_differences_do_not_leak_raw_fields(self):
        old=scheme([1,1,1,1])
        new=old[:-1]+b"changed"
        result=report.parse_full_sections(new,old,FakeCodec)
        self.assertEqual(result["status"],"recognized_complete_reconstructed_grammar")
        self.assertTrue(result["all_bytes_consumed_both"])
        self.assertTrue(result["grid_cells_equal"])
        self.assertTrue(result["grid_non_cell_fields_equal"])
        self.assertFalse(result["section_values_equal"]["areas"])
        self.assertFalse(result["section_values_equal"]["pose_list"])
        self.assertTrue(result["section_values_equal"]["walls"])
        self.assertEqual(result["section_counts_only"]["areas"],{"current":1,"saved":0})
        dumped=json.dumps(result)
        self.assertNotIn("PRIVATE_ROOM",dumped)
        self.assertNotIn("HIDDEN_COORDINATES",dumped)
        self.assertFalse(result["navigation_authorized"])

    def test_mismatch_between_full_parser_and_prefix_is_rejected(self):
        old=scheme([1,1,1,1])
        result=report.parse_full_sections(old,old,FakeBadCodec)
        self.assertEqual(result["status"],"unsupported_full_grammar")
        self.assertFalse(result["parsed_current_and_saved"])

    def test_unrecognized_scheme_prefix_fails_closed(self):
        valid=scheme([1,1,1,1])
        with self.assertRaisesRegex(ValueError,"scheme"):
            report.parse_full_sections(b"BAD"+valid[3:],valid,FakeCodec)

    def test_report_contains_no_map_identifiers_or_raw_map(self):
        live,lfile,saved,sfile=fixture()
        result=report.report(live,lfile,saved,sfile,FakeCodec)
        self.assertEqual(result["format"],"viomi-native-scheme-sections-v1")
        self.assertTrue(result["scheme_grid_equals_saved_parter"])
        self.assertFalse(result["map_current_identity_confirmed"])
        self.assertFalse(result["navigation_authorized"])
        self.assertFalse(result["restore_authorized"])
        self.assertEqual(result["robot_commands"],0)
        self.assertEqual(result["ha_config_writes"],0)
        text=json.dumps(result)
        for word in ("finished_map_id","PRIVATE_ROOM","pose_coordinates",
                     "finished_grid_sha256","cells_sha256"):
            self.assertNotIn(word,text)


    def run_main(self, *, reject_dock_number=None):
        """Mock source and hardware entirely; no actual robot or API access."""
        from test_audit_scheme_grid_consistency import fixture
        live,livefiles,saved,savedfiles=fixture()
        private_reason="PRIVATE_ID_XYZ unexpected robot state"
        class FakeNative:
            def __init__(self):
                self.docked_checks=0
                self.transport_calls=0
                self.capture_calls=0
            def load_modules(self,path):
                return types.SimpleNamespace(c=self)
            def docked(self):
                self.docked_checks+=1
                if self.docked_checks==reject_dock_number:
                    raise ValueError(private_reason)
                print("PASS: synthetic dock")
            def ssh_transport(self,reader):
                self.transport_calls+=1
                return "read-only"
            def collect(self,transport,floor):
                self.capture_calls+=1
                return live,livefiles
        class FakeFloor:
            def __init__(self):
                self.saved_calls=0
            def read_saved(self,reader,folder,floor):
                self.saved_calls+=1
                return saved,savedfiles
        native,fc=FakeNative(),FakeFloor()
        with tempfile.TemporaryDirectory() as working:
            root=Path(working)
            (root/"lock").touch()
            with (mock.patch.object(report.prior,"FLOORS",root),
                  mock.patch.object(report.prior,"safe_code",return_value=b"synthetic"),
                  mock.patch.object(report.prior,"load",side_effect=lambda path,name:
                                    native if path==report.prior.WRAPPER else fc),
                  mock.patch.dict(sys.modules,{"native_mrpt":types.SimpleNamespace(
                                  scheme_file=FakeCodec.scheme_file)})):
                output,logs=io.StringIO(),io.StringIO()
                with contextlib.redirect_stdout(output),contextlib.redirect_stderr(logs):
                    status=report.main()
        return status,json.loads(output.getvalue()),logs.getvalue(),native,fc,private_reason

    def test_refused_first_dock_guard_is_precise_and_no_ssh(self):
        rc,out,logs,native,fc,private=self.run_main(reject_dock_number=1)
        self.assertEqual(rc,2)
        self.assertEqual(out["outcome"],"refused")
        self.assertEqual(out["failed_stage"],"first_docked_state_guard")
        self.assertEqual(out["error_type"],"ValueError")
        self.assertEqual(out["fresh_docked_checks_passed"],0)
        self.assertFalse(out["two_pass_capture_completed"])
        self.assertEqual(native.transport_calls,0)
        self.assertEqual(native.capture_calls,0)
        self.assertEqual(fc.saved_calls,0)
        self.assertNotIn(private,json.dumps(out))
        self.assertNotIn(private,logs)
        self.assertFalse(out["navigation_authorized"])

    def test_refused_second_dock_guard_preserves_fail_closed(self):
        rc,out,logs,native,fc,private=self.run_main(reject_dock_number=2)
        self.assertEqual(rc,2)
        self.assertEqual(out["failed_stage"],"second_docked_state_guard")
        self.assertEqual(out["fresh_docked_checks_passed"],1)
        self.assertTrue(out["two_pass_capture_completed"])
        self.assertEqual(native.transport_calls,1)
        self.assertEqual(native.capture_calls,1)
        self.assertEqual(fc.saved_calls,0)
        self.assertNotIn(private,json.dumps(out))

    def test_successful_synthetic_main_remains_single_private_safe_json(self):
        rc,out,logs,native,fc,private=self.run_main()
        self.assertEqual(rc,0)
        self.assertEqual(out["outcome"],"completed")
        self.assertEqual(out["full_scheme_sections"]["status"],
                         "recognized_complete_reconstructed_grammar")
        self.assertEqual(native.docked_checks,2)
        self.assertEqual(fc.saved_calls,1)
        self.assertFalse(out["navigation_authorized"])
        self.assertEqual(out["robot_commands"],0)

if __name__=="__main__":
    unittest.main()

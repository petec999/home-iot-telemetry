"""Offline synthetic checks for redacted read-only Viomi scheme grammar reporting."""
from __future__ import annotations

import hashlib
import json
import struct
import unittest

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


if __name__=="__main__":
    unittest.main()

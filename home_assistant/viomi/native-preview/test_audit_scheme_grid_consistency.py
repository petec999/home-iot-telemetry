"""Synthetic tests: native grid differences are evidence, not navigation proof."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

import audit_scheme_grid_consistency as audit
import compare_current_saved_floor as prior


def pixels(values,width=2,height=2):
    return (audit.MAGIC+
            audit.HEADER.pack(8,width,height,0.0,float(width),
                              0.0,float(height),1.0)+bytes(values))


def scheme(values,width=2,height=2):
    return audit.SCHEME_HEADER+struct.pack("<II",0,0)+pixels(values,width,height)+b"\x88"


def fixture():
    prefix=audit.LOG
    filenames=("carto_slam.data","resume_data.info","customer_map_list_path.plan",
               "scheme_data.info10","unfinished_carto_slam.data",
               "unfinished_data.info")
    current={prefix+name:b"synthetic" for name in filenames}
    current[prefix+"carto_slam.data"]=pixels([1,1,2,2])
    current[prefix+"unfinished_carto_slam.data"]=pixels([1,1,1,2])
    current[prefix+"scheme_data.info10"]=scheme([1,1,1,1])
    marker="mnt/UDISK/config/memory_map_specail.ini"
    current[marker]=b""
    hints={"mnt/UDISK/config/"+name for name in
           ("followWall-icp-params.ini","map_builder.lua","sparse_pose_graph.lua")}
    inv={"directories":{"mnt/UDISK/log":"present","mnt/UDISK/config":"present",
                        "data/log":"missing","data/config":"missing"},
         "candidates":{p:"regular" for p in {marker,*hints,*current}},
         "unrepresentable_candidate_counts":None}
    current_manifest={
        "matching_read_passes":2,"transport":"authorized-ssh",
        "remote_write_requested":False,"inventory":inv,
        "analysis":{"structure_status":"candidate_parsed",
          "selected_candidate_root":"mnt/UDISK","candidate_validation":{
            "map_id":10,"finished_grid":{"cells_sha256":"a"*64},
            "simulation_eligible":True,"scheme_matches_finished_grid":False,
            "simulation_review_flags":[],"room_count":3}}}
    saved={prefix+"carto_slam.data":pixels([1,1,1,1]),
           prefix+"scheme_data.info10":scheme([1,1,1,1])}
    saved_manifest={"analysis":{"structure_status":"candidate_parsed",
          "selected_candidate_root":"mnt/UDISK","candidate_validation":{
            "map_id":10,"finished_grid":{"cells_sha256":"b"*64},
            "simulation_eligible":True,"scheme_matches_finished_grid":True,
            "simulation_review_flags":[],"room_count":3}}}
    return current_manifest,current,saved_manifest,saved


class GridPrefixTests(unittest.TestCase):
    def test_extract_scheme_grid_at_strict_offset(self):
        actual=audit.grid_prefix(scheme([4,3,2,1]),scheme=True)
        self.assertEqual(actual["size"],(2,2))
        self.assertEqual(actual["cells"],bytes([4,3,2,1]))
        self.assertEqual(actual["metric_frame"],(0.0,2.0,0.0,2.0,1.0))

    def test_unsupported_scheme_or_truncated_grid_rejected(self):
        for raw in [b"scheme"+pixels([1,2,3,4]),scheme([1,2,3,4])[:-8]]:
            with self.assertRaisesRegex(ValueError,"scheme|grid|Truncated"):
                audit.grid_prefix(raw,scheme=True)
        with self.assertRaisesRegex(ValueError,"bit depth|metric"):
            b=bytearray(pixels([1,2,3,4]))
            b[len(audit.MAGIC)]=16
            audit.grid_prefix(bytes(b))

    def test_difference_counts_transitions_without_semantic_guessing(self):
        a=audit.grid_prefix(pixels([1,2,3,4]))
        b=audit.grid_prefix(pixels([1,5,3,5]))
        d=audit.difference(a,b)
        self.assertTrue(d["comparable"])
        self.assertEqual(d["changed_cells"],2)
        self.assertEqual(d["changed_fraction"],0.5)
        self.assertFalse(d["transitions_are_occupancy_semantics"])
        self.assertEqual(d["raw_byte_transitions_top"][0]["count"],1)

    def test_three_way_patterns_partition_all_cells(self):
        ref=audit.grid_prefix(pixels([1,1,1,1]))
        finished=audit.grid_prefix(pixels([1,2,2,3]))
        unfinished=audit.grid_prefix(pixels([1,1,2,4]))
        patterns=audit.three_way_grid_patterns(ref,finished,unfinished)
        self.assertTrue(patterns["comparable"])
        self.assertEqual(patterns["all_three_equal"],1)
        self.assertEqual(patterns["only_finished_differs"],1)
        self.assertEqual(patterns["finished_and_unfinished_changed_to_same_value"],1)
        self.assertEqual(patterns["all_three_values_differ"],1)
        self.assertEqual(patterns["cell_count"],4)
        self.assertFalse(patterns["temporal_order_proven"])
        self.assertFalse(patterns["navigation_authorized"])
        self.assertEqual(audit.difference(ref,finished)["changed_cells"],3)
        self.assertEqual(audit.difference(ref,unfinished)["changed_cells"],2)
        self.assertEqual(audit.difference(finished,unfinished)["changed_cells"],2)

    def test_scheme_opaque_changes_do_not_imply_grid_change(self):
        raw=scheme([1,2,3,4])
        changed_tail=raw[:-1]+b"opaque_metadata_changed"
        section=audit.compare_scheme_sections(changed_tail,raw)
        self.assertTrue(section["comparable"])
        self.assertTrue(section["grid_cells_equal"])
        self.assertFalse(section["entire_scheme_file_equal"])
        self.assertTrue(section["preamble_before_grid_cells_equal"])
        self.assertFalse(section["opaque_suffix_after_grid_cells_equal"])
        self.assertFalse(section["opaque_suffix_lengths_equal"])
        self.assertFalse(section["scheme_complete_object_validated"])
        changed_preamble=bytearray(raw)
        changed_preamble[len(audit.SCHEME_HEADER)]=1
        section=audit.compare_scheme_sections(bytes(changed_preamble),raw)
        self.assertFalse(section["preamble_before_grid_cells_equal"])
        self.assertTrue(section["grid_cells_equal"])

    def test_three_way_without_unfinished_never_invents_comparison(self):
        a=audit.grid_prefix(pixels([1,2,3,4]))
        p=audit.three_way_grid_patterns(a,a,None)
        self.assertFalse(p["comparable"])

    def test_geometry_mismatch_never_pixelwise_matches(self):
        a=audit.grid_prefix(pixels([1,2,3,4]))
        b=audit.grid_prefix(pixels([1,2,3,4,5,6],3,2))
        self.assertFalse(audit.difference(a,b)["comparable"])


class ReportTests(unittest.TestCase):
    def test_current_scheme_matches_saved_but_not_finished(self):
        report=audit.report(*fixture())
        self.assertTrue(report["same_native_map_id_as_saved"])
        self.assertFalse(report["decoder_scheme_matches_finished_grid"])
        self.assertFalse(report["candidate_qualified"])
        self.assertEqual(report["current_files"]["unfinished"],"complete_pair")
        self.assertEqual(report["current_finished_vs_saved_finished"]["changed_cells"],2)
        self.assertEqual(report["current_scheme_vs_current_finished"]["changed_cells"],2)
        self.assertEqual(report["current_scheme_vs_current_unfinished"]["changed_cells"],1)
        self.assertEqual(report["current_unfinished_vs_current_finished"]["changed_cells"],1)
        self.assertTrue(report["saved_scheme_vs_saved_finished"]["same_cells"])
        p=report["three_way_grid_patterns"]
        self.assertTrue(p["comparable"])
        self.assertEqual(p["cell_count"],4)
        self.assertEqual(p["all_three_equal"],2)
        self.assertEqual(p["only_finished_differs"],1)
        self.assertEqual(p["only_unfinished_differs"],0)
        self.assertEqual(p["finished_and_unfinished_changed_to_same_value"],1)
        self.assertEqual(p["all_three_values_differ"],0)
        self.assertTrue(p["reference_grid_is_current_scheme"])
        self.assertTrue(report["scheme_file_sections_vs_saved"]["entire_scheme_file_equal"])
        self.assertTrue(report["checkpoint_file_bytes_vs_saved"]["byte_equality_is_not_navigation_proof"])
        self.assertFalse(report["scheme_complete_object_validated"])
        self.assertFalse(report["active_floor_confirmation"])
        self.assertFalse(report["navigation_authorized"])
        self.assertFalse(report["restore_authorized"])
        self.assertEqual(report["robot_commands"],0)

    def test_unknown_file_is_rejected(self):
        m,f,s,g=fixture()
        key=audit.LOG+"unexpected.dat"
        f[key]=b"x";m["inventory"]["candidates"][key]="regular"
        with self.assertRaisesRegex(ValueError,"Unexpected or incomplete"):
            audit.report(m,f,s,g)

    def test_partial_unfinished_pair_is_rejected(self):
        m,f,s,g=fixture()
        key=audit.LOG+"unfinished_data.info"
        f.pop(key);m["inventory"]["candidates"].pop(key)
        with self.assertRaisesRegex(ValueError,"Unexpected or incomplete"):
            audit.report(m,f,s,g)

    def test_no_scheme_prefix_reports_unknown_without_claiming_match(self):
        m,f,s,g=fixture()
        f[audit.LOG+"scheme_data.info10"]=b"unknown scheme data"
        result=audit.report(m,f,s,g)
        self.assertEqual(result["current_files"]["scheme_prefix"],
                         "unsupported_or_incomplete_prefix")
        self.assertFalse(result["current_scheme_vs_current_finished"]["comparable"])
        self.assertFalse(result["three_way_grid_patterns"]["comparable"])
        self.assertFalse(result["scheme_file_sections_vs_saved"]["comparable"])
        self.assertFalse(result["navigation_authorized"])

    def test_main_keeps_stdout_machine_readable_and_does_not_write(self):
        m,f,s,g=fixture()
        class Native:
            def __init__(self):
                self.read_count=0;self.docked_count=0
            def load_modules(self,path):
                return type("C",(),{"c":self})()
            def docked(self):
                self.docked_count+=1
                print("PASS: synthetic dock")
            def ssh_transport(self,reader):return "read-only"
            def collect(self,t,floor):
                self.read_count+=1
                return m,f
        class Floor:
            def read_saved(self,reader,folder,floor):
                self.assert_called=True
                return s,g
        with tempfile.TemporaryDirectory() as home:
            ns=Native();fl=Floor();root=Path(home)
            (root/"lock").touch()
            with (mock.patch.object(prior,"FLOORS",root),
                  mock.patch.object(prior,"safe_code",return_value=b"synthetic"),
                  mock.patch.object(prior,"load",side_effect=lambda path,name:
                                    ns if path==prior.WRAPPER else fl)):
                output,logs=io.StringIO(),io.StringIO()
                with contextlib.redirect_stdout(output),contextlib.redirect_stderr(logs):
                    audit.main()
        answer=json.loads(output.getvalue())
        self.assertEqual(ns.read_count,1)
        self.assertEqual(ns.docked_count,2)
        self.assertEqual(logs.getvalue().count("PASS: synthetic dock"),2)
        self.assertFalse(answer["navigation_authorized"])
        self.assertEqual(answer["ha_config_writes"],0)


if __name__=="__main__":
    unittest.main()

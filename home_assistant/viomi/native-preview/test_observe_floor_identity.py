"""Synthetic fail-closed regression: archival floor ≠ live navigation state."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

import observe_floor_identity as advisory
import audit_scheme_grid_consistency as grids
import compare_current_saved_floor as prior
from test_audit_scheme_grid_consistency import fixture, scheme, pixels


class SyntheticSchemeDecoder:
    """Fake complete parser with no private map data in the returned report."""
    @staticmethod
    def scheme_file(raw):
        g=grids.grid_prefix(raw,scheme=True)
        changed_pose=raw.endswith(b"POSE_CHANGED")
        changed_rooms=raw.endswith(b"ROOMS_CHANGED")
        return {
            "version":1,"all_bytes_consumed":True,
            "grid":{"width":g["size"][0],"height":g["size"][1],
                    "cells_sha256":hashlib.sha256(g["cells"]).hexdigest(),
                    "complete_grid_object_validated":True,"settings":"same"},
            "scheme_fields_4_8":[0,0],
            "two_poses":[[0,0,0],[9,9,9]] if changed_pose else [[0,0,0],[1,1,1]],
            "pose_list":[],
            "areas":[{"PRIVATE_NAME":"NEVER_OUTPUT"}] if changed_rooms else [{"floor":"ok"}],
            "walls":[],"doors":[1,2,3,4],"extra_pose_list":[1,2,3],
        }


def prepared():
    live,files,saved_ground,ground_files=fixture()
    live["analysis"]["candidate_validation"]["finished_grid"]["cells_sha256"]=(
        hashlib.sha256(grids.grid_prefix(
            files[advisory.LOG+"carto_slam.data"])["cells"]).hexdigest())
    # Model normal SLAM drift: schema still the preserved floor, live grid changed.
    live["analysis"]["candidate_validation"]["scheme_matches_finished_grid"]=False
    saved_ground["analysis"]["candidate_validation"]["finished_grid"]["cells_sha256"]=(
        hashlib.sha256(grids.grid_prefix(
            ground_files[advisory.LOG+"carto_slam.data"])["cells"]).hexdigest())
    ground_files[advisory.CATALOG]=files[advisory.CATALOG]
    # An independently distinct archived upper floor, from verified storage.
    upstairs_scheme=scheme([9,9,9,9])
    upstairs_grid=pixels([9,9,9,9])
    upper={
        "transport":"authorized-ssh",
        "matching_read_passes":2,"remote_write_requested":False,
        "analysis":{"structure_status":"candidate_parsed",
          "selected_candidate_root":"mnt/UDISK",
          "candidate_validation":{
            "map_id":20,"finished_grid":{"cells_sha256":hashlib.sha256(bytes([9]*4)).hexdigest()},
            "simulation_eligible":True,"scheme_matches_finished_grid":True,
            "simulation_review_flags":[],"room_count":4}}
    }
    upper_files={advisory.LOG+"carto_slam.data":upstairs_grid,
                 advisory.LOG+"scheme_data.info20":upstairs_scheme,
                 advisory.CATALOG:b"upstairs catalog"}
    saved={"parter":(saved_ground,ground_files),"pietro":(upper,upper_files)}
    return live,files,saved


class ArchiveIdentityTests(unittest.TestCase):
    def test_exact_static_anchor_allows_only_advisory_for_drifted_finished_grid(self):
        live,files,saved=prepared()
        # The two current poses may move without mutating static floor identity.
        files[advisory.LOG+"scheme_data.info10"]+=b"POSE_CHANGED"
        report=advisory.inspect(live,files,saved,SyntheticSchemeDecoder)
        self.assertEqual(report["archive_content_candidate"],"parter")
        self.assertEqual(report["verified_archive_count"],2)
        self.assertTrue(report["two_consistent_ssh_reads"])
        self.assertIsInstance(report["observed_at_epoch"],int)
        self.assertGreater(report["observed_at_epoch"],0)
        ground=report["archived_floor_comparisons"][0]
        self.assertTrue(ground["same_map_id"])
        self.assertTrue(ground["same_map_catalogue"])
        self.assertTrue(ground["same_static_scheme_grid"])
        self.assertTrue(ground["stable_scheme_sections_qualified"])
        self.assertTrue(ground["two_pose_section_changed"])
        self.assertFalse(report["archived_floor_comparisons"][1]["archive_content_candidate"])
        self.assertFalse(report["live_checkpoint"]["scheme_vs_finished_same_cells"])
        self.assertEqual(report["live_checkpoint"]["scheme_vs_finished_changed_cells"],2)
        self.assertFalse(report["live_checkpoint"]["checkpoint_qualified_for_navigation"])
        self.assertFalse(report["physical_floor_confirmed"])
        self.assertFalse(report["active_floor_confirmation"])
        self.assertFalse(report["navigation_authorized"])
        self.assertFalse(report["room_cleaning_authorized"])
        self.assertFalse(report["restore_authorized"])
        self.assertEqual(report["robot_commands"],0)
        self.assertNotIn("PRIVATE_NAME",json.dumps(report))
        self.assertNotIn("cells_sha256",json.dumps(report))
        self.assertNotIn("finished_map_id",json.dumps(report))

    def test_same_id_but_different_scheme_grid_is_not_recognized(self):
        live,files,saved=prepared()
        files[advisory.LOG+"scheme_data.info10"]=scheme([4,4,4,4])
        result=advisory.inspect(live,files,saved,SyntheticSchemeDecoder)
        self.assertIsNone(result["archive_content_candidate"])
        self.assertFalse(result["archived_floor_comparisons"][0]["same_static_scheme_grid"])

    def test_same_id_scheme_but_different_catalogue_is_not_recognized(self):
        live,files,saved=prepared()
        files[advisory.CATALOG]=b"not archived"
        result=advisory.inspect(live,files,saved,SyntheticSchemeDecoder)
        self.assertIsNone(result["archive_content_candidate"])

    def test_changed_static_room_section_blocks_advisory(self):
        live,files,saved=prepared()
        files[advisory.LOG+"scheme_data.info10"]+=b"ROOMS_CHANGED"
        result=advisory.inspect(live,files,saved,SyntheticSchemeDecoder)
        self.assertIsNone(result["archive_content_candidate"])
        self.assertFalse(result["archived_floor_comparisons"][0]["stable_scheme_sections_qualified"])
        self.assertFalse(result["navigation_authorized"])

    def test_equal_finished_and_scheme_still_does_not_authorize_navigation(self):
        live,files,saved=prepared()
        raw=pixels([1,1,1,1])
        files[advisory.LOG+"carto_slam.data"]=raw
        live["analysis"]["candidate_validation"]["finished_grid"]["cells_sha256"]=(
            hashlib.sha256(bytes([1,1,1,1])).hexdigest())
        live["analysis"]["candidate_validation"]["scheme_matches_finished_grid"]=True
        result=advisory.inspect(live,files,saved,SyntheticSchemeDecoder)
        self.assertEqual(result["archive_content_candidate"],"parter")
        self.assertTrue(result["live_checkpoint"]["scheme_vs_finished_same_cells"])
        self.assertFalse(result["navigation_authorized"])
        self.assertFalse(result["active_floor_confirmation"])

    def test_duplicated_archive_id_rejected(self):
        live,files,saved=prepared()
        saved["pietro"][0]["analysis"]["candidate_validation"]["map_id"]=10
        with self.assertRaisesRegex(ValueError,"collide"):
            advisory.inspect(live,files,saved,SyntheticSchemeDecoder)

    def test_archive_collision_same_grid_but_different_id_rejected(self):
        live,files,saved=prepared()
        upper,upper_files=saved["pietro"]
        upper_files[advisory.LOG+"scheme_data.info20"]=scheme([1,1,1,1])
        upper_files[advisory.LOG+"carto_slam.data"]=pixels([1,1,1,1])
        with self.assertRaisesRegex(ValueError,"not distinct"):
            advisory.inspect(live,files,saved,SyntheticSchemeDecoder)

    def test_unstable_or_wrong_provenance_never_recognized(self):
        for key,value in (("matching_read_passes",1),
                          ("transport","local-copy"),
                          ("remote_write_requested",True)):
            live,files,saved=prepared()
            live[key]=value
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError,"double-read"):
                    advisory.inspect(live,files,saved,SyntheticSchemeDecoder)

    def test_incomplete_unfinished_pair_never_recognized(self):
        live,files,saved=prepared()
        item=advisory.LOG+"unfinished_data.info"
        files.pop(item)
        live["inventory"]["candidates"].pop(item)
        with self.assertRaisesRegex(ValueError,"inventory"):
            advisory.inspect(live,files,saved,SyntheticSchemeDecoder)

    def test_unknown_native_file_never_recognized(self):
        live,files,saved=prepared()
        item=advisory.LOG+"unexpected.dat"
        files[item]=b"opaque"
        live["inventory"]["candidates"][item]="regular"
        with self.assertRaisesRegex(ValueError,"inventory"):
            advisory.inspect(live,files,saved,SyntheticSchemeDecoder)

    def test_manifest_finished_grid_sha_must_match_raw_bytes(self):
        live,files,saved=prepared()
        live["analysis"]["candidate_validation"]["finished_grid"]["cells_sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"raw bytes"):
            advisory.inspect(live,files,saved,SyntheticSchemeDecoder)

    def test_missing_one_archive_is_rejected(self):
        live,files,saved=prepared()
        saved.pop("pietro")
        with self.assertRaisesRegex(ValueError,"two verified"):
            advisory.inspect(live,files,saved,SyntheticSchemeDecoder)


class MainFailClosedTests(unittest.TestCase):
    def run_main(self,refuse_first=False,refuse_fresh_first=False):
        live,files,saved=prepared()
        class Native:
            reads=0
            dock_checks=0
            def load_modules(self,path):return types.SimpleNamespace(c=self)
            def docked(self):
                self.dock_checks+=1
                if refuse_first:raise ValueError("PRIVATE_LOCAL_STATE")
                print("PASS: synthetic fresh dock")
            def ssh_transport(self,reader):return "read-only"
            def collect(self,t,floor):
                self.reads+=1
                return live,files
        class Floor:
            def __init__(self):self.fresh_checks=0
            def docked(self,wrapper):
                self.fresh_checks+=1
                if refuse_fresh_first and self.fresh_checks==1:
                    raise ValueError("PRIVATE_STALE_HA_STATE")
                print("PASS: synthetic newly sampled docked state")
            def read_saved(self,reader,folder,floor):
                return saved[floor]
        native=Native()
        floor_obj=Floor()
        with tempfile.TemporaryDirectory() as working:
            root=Path(working)
            (root/"lock").touch()
            with (mock.patch.object(prior,"FLOORS",root),
                  mock.patch.object(prior,"safe_code",return_value=b"synthetic"),
                  mock.patch.object(prior,"load",side_effect=lambda path,name:
                                    native if path==prior.WRAPPER else floor_obj),
                  mock.patch.dict("sys.modules",{"native_mrpt":types.SimpleNamespace(
                                  scheme_file=SyntheticSchemeDecoder.scheme_file)})):
                stdout,stderr=io.StringIO(),io.StringIO()
                with contextlib.redirect_stdout(stdout),contextlib.redirect_stderr(stderr):
                    rc=advisory.main()
        return rc,json.loads(stdout.getvalue()),stderr.getvalue(),native,floor_obj

    def test_missing_docked_state_refuses_before_native_ssh(self):
        rc,result,stderr,native,floor_obj=self.run_main(refuse_first=True)
        self.assertEqual(rc,2)
        self.assertEqual(result["outcome"],"refused")
        self.assertEqual(result["failed_stage"],"first_docked_guard")
        self.assertEqual(result["docked_guards_passed"],0)
        self.assertEqual(native.reads,0)
        self.assertNotIn("PRIVATE_LOCAL_STATE",json.dumps(result))
        self.assertNotIn("PRIVATE_LOCAL_STATE",stderr)
        self.assertFalse(result["navigation_authorized"])

    def test_stale_first_floor_guard_aborts_before_any_ssh(self):
        rc,result,stderr,native,floor_obj=self.run_main(
            refuse_fresh_first=True)
        self.assertEqual(rc,2)
        self.assertEqual(result["failed_stage"],"first_docked_guard")
        self.assertEqual(result["docked_guards_passed"],0)
        self.assertEqual(floor_obj.fresh_checks,1)
        self.assertEqual(native.dock_checks,0)
        self.assertEqual(native.reads,0)
        self.assertNotIn("PRIVATE_STALE_HA_STATE",json.dumps(result))
        self.assertNotIn("PRIVATE_STALE_HA_STATE",stderr)
        self.assertFalse(result["navigation_authorized"])

    def test_normal_main_reports_json_and_leaves_navigation_blocked(self):
        rc,result,stderr,native,floor_obj=self.run_main()
        self.assertEqual(rc,0)
        self.assertEqual(result["outcome"],"completed")
        self.assertEqual(result["archive_content_candidate"],"parter")
        self.assertEqual(native.reads,1)
        self.assertEqual(native.dock_checks,2)
        self.assertEqual(floor_obj.fresh_checks,2)
        self.assertEqual(stderr.count("PASS: synthetic fresh dock"),2)
        self.assertEqual(stderr.count("PASS: synthetic newly sampled docked state"),2)
        self.assertFalse(result["navigation_authorized"])
        self.assertFalse(result["active_floor_confirmation"])


if __name__=="__main__":
    unittest.main()

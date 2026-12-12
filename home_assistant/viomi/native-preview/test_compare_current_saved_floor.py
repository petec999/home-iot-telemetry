"""Synthetic tests: independent read-only native map comparison, no writes."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import compare_current_saved_floor as comparison


class Wrapper:
    def __init__(self):
        self.docked_checks=0
        self.ssh_connections=0
    def load_modules(self,path):
        return type("Native",(),{"c":self})()
    def docked(self):
        self.docked_checks+=1
        # Real Floor Control docked() emits a PASS line for each fresh HA read.
        print('PASS: synthetic fresh HA status')
    def ssh_transport(self,reader):
        self.ssh_connections+=1
        return "readonly"
    def collect(self,transport,floor):
        if transport!="readonly" or floor!="parter":raise RuntimeError("Bad transport")
        v={"map_id":10,"finished_grid":{"cells_sha256":"a"*64},
           "parsed_optional":{"unfinished_grid":{"cells_sha256":"b"*64}},
           "simulation_eligible":True,"scheme_matches_finished_grid":True,
           "simulation_review_flags":[],"room_count":5}
        names=("carto_slam.data","resume_data.info","customer_map_list_path.plan",
               "scheme_data.info10","unfinished_carto_slam.data","unfinished_data.info")
        files={("mnt/UDISK/log/"+name):b"dummy" for name in names}
        marker="mnt/UDISK/config/memory_map_specail.ini"
        files[marker]=b""
        hints={"mnt/UDISK/config/"+name for name in
               ("followWall-icp-params.ini","map_builder.lua","sparse_pose_graph.lua")}
        inventory={"directories":{"mnt/UDISK/log":"present","mnt/UDISK/config":"present",
                                   "data/log":"missing","data/config":"missing"},
                   "candidates":{p:"regular" for p in {marker,*hints,*files}},
                   "unrepresentable_candidate_counts":None}
        manifest={"matching_read_passes":2,"transport":"authorized-ssh",
                  "remote_write_requested":False,"inventory":inventory,
                  "analysis":{"structure_status":"candidate_parsed",
                              "selected_candidate_root":"mnt/UDISK",
                              "candidate_validation":v}}
        return manifest,files


class FloorControl:
    def read_saved(self,reader,folder,floor):
        v={"map_id":10 if floor=="parter" else 20,
           "finished_grid":{"cells_sha256":("a" if floor=="parter" else "c")*64},
           "room_count":5}
        return {"analysis":{"structure_status":"candidate_parsed",
                            "candidate_validation":v}},{}
    def validate(self,manifest,files):
        raise ValueError("Unexpected unfinished files in strict Floor Control inventory")


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        home=Path(self.temp.name)
        floor=home/"floor-control"
        floor.mkdir()
        (floor/"lock").touch()
        capture=home/"viomi-native-ssh-capture.py"
        control=home/"floor-bridge-control.py"
        capture.write_bytes(b"synthetic-capture")
        control.write_bytes(b"synthetic-control")
        self.wrapper=Wrapper()
        self.fc=FloorControl()
        patches=[
          mock.patch.object(comparison,"FLOORS",floor),
          mock.patch.object(comparison,"WRAPPER",capture),
          mock.patch.object(comparison,"CONTROL",control),
          mock.patch.object(comparison,"safe_code",return_value=b"synthetic"),
          mock.patch.object(comparison,"load",side_effect=lambda path,name:
                            self.wrapper if path==capture else self.fc),
        ]
        for item in patches:
            item.start();self.addCleanup(item.stop)

    def test_compare_finished_grid_without_mutation(self):
        stdout=io.StringIO()
        stderr=io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            comparison.main()
        # If helper logs leak to stdout, this strict JSON parse must fail.
        result=json.loads(stdout.getvalue())
        self.assertEqual(stderr.getvalue().count('PASS: synthetic fresh HA status'),2)
        self.assertEqual(self.wrapper.docked_checks,2)
        self.assertEqual(self.wrapper.ssh_connections,1)
        self.assertTrue(result["capture"]["two_consistent_ssh_reads"])
        self.assertTrue(result["capture"]["finished_files_present"])
        self.assertTrue(result["capture"]["unfinished_files_present"])
        self.assertEqual(result["capture"]["unfinished_pair_state"],"complete_pair")
        self.assertTrue(result["capture"]["inventory_consistent"])
        self.assertTrue(result["capture"]["finished_candidate_evidence_qualified"])
        self.assertEqual(result["current"]["decoder"],"candidate_parsed")
        self.assertTrue(result["saved_floor_comparisons"]["parter"]["same_map_id"])
        self.assertTrue(result["saved_floor_comparisons"]["parter"]["same_finished_grid_sha256"])
        self.assertFalse(result["saved_floor_comparisons"]["pietro"]["same_finished_grid_sha256"])
        self.assertFalse(result["floor_control_strict_validator"]["accepted"])
        self.assertEqual(result["observed_saved_floor_finished_grid_match"],"parter")
        self.assertTrue(result["observation_is_not_authorization"])
        self.assertFalse(result["active_floor_confirmation"])
        self.assertFalse(result["floor_switch_or_restore_authorized"])
        self.assertEqual(result["robot_commands"],0)
        self.assertEqual(result["robot_file_writes"],0)
        self.assertEqual(result["ha_config_writes"],0)

    def report(self):
        stdout=io.StringIO()
        with contextlib.redirect_stdout(stdout),contextlib.redirect_stderr(io.StringIO()):
            comparison.main()
        return json.loads(stdout.getvalue())

    def test_partial_unfinished_pair_never_qualifies(self):
        original=self.wrapper.collect
        def incomplete(transport,floor):
            manifest,files=original(transport,floor)
            name="mnt/UDISK/log/unfinished_data.info"
            files.pop(name)
            manifest["inventory"]["candidates"].pop(name)
            return manifest,files
        with mock.patch.object(self.wrapper,"collect",side_effect=incomplete):
            result=self.report()
        self.assertEqual(result["capture"]["unfinished_pair_state"],"partial_pair")
        self.assertFalse(result["capture"]["finished_candidate_evidence_qualified"])
        self.assertIsNone(result["observed_saved_floor_finished_grid_match"])
        self.assertFalse(result["active_floor_confirmation"])

    def test_unknown_native_file_never_qualifies(self):
        original=self.wrapper.collect
        def extra(transport,floor):
            manifest,files=original(transport,floor)
            name="mnt/UDISK/log/unknown-map-file"
            files[name]=b"unexpected"
            manifest["inventory"]["candidates"][name]="regular"
            return manifest,files
        with mock.patch.object(self.wrapper,"collect",side_effect=extra):
            result=self.report()
        self.assertEqual(result["capture"]["unexpected_log_files_count"],1)
        self.assertFalse(result["capture"]["finished_candidate_evidence_qualified"])
        self.assertIsNone(result["observed_saved_floor_finished_grid_match"])

    def test_one_missing_finished_scheme_never_qualifies(self):
        original=self.wrapper.collect
        def missing(transport,floor):
            manifest,files=original(transport,floor)
            name="mnt/UDISK/log/scheme_data.info10"
            files.pop(name)
            manifest["inventory"]["candidates"].pop(name)
            return manifest,files
        with mock.patch.object(self.wrapper,"collect",side_effect=missing):
            result=self.report()
        self.assertFalse(result["capture"]["finished_files_present"])
        self.assertFalse(result["capture"]["finished_candidate_evidence_qualified"])
        self.assertIsNone(result["observed_saved_floor_finished_grid_match"])

    def test_saved_floors_ambiguous_never_produce_a_single_match(self):
        original=self.fc.read_saved
        def both(reader,folder,floor):
            return original(reader,folder,"parter")
        with mock.patch.object(self.fc,"read_saved",side_effect=both):
            result=self.report()
        self.assertIsNone(result["observed_saved_floor_finished_grid_match"])
        self.assertTrue(result["saved_floor_comparisons"]["pietro"]["same_finished_grid_sha256"])

    def test_changed_grid_hash_with_valid_map_id_does_not_match(self):
        original=self.wrapper.collect
        def changed(transport,floor):
            manifest,files=original(transport,floor)
            manifest["analysis"]["candidate_validation"]["finished_grid"]["cells_sha256"]="f"*64
            return manifest,files
        with mock.patch.object(self.wrapper,"collect",side_effect=changed):
            result=self.report()
        self.assertTrue(result["capture"]["finished_candidate_evidence_qualified"])
        self.assertIsNone(result["observed_saved_floor_finished_grid_match"])
        self.assertFalse(result["active_floor_confirmation"])

    def test_unfinished_absent_but_finished_valid_is_observation_only(self):
        original=self.wrapper.collect
        def finished(transport,floor):
            manifest,files=original(transport,floor)
            for name in ("unfinished_carto_slam.data","unfinished_data.info"):
                item="mnt/UDISK/log/"+name
                files.pop(item)
                manifest["inventory"]["candidates"].pop(item)
            return manifest,files
        with mock.patch.object(self.wrapper,"collect",side_effect=finished):
            result=self.report()
        self.assertEqual(result["capture"]["unfinished_pair_state"],"absent")
        self.assertEqual(result["observed_saved_floor_finished_grid_match"],"parter")
        self.assertFalse(result["active_floor_confirmation"])

    def test_owner_run_script_pins_exact_comparator_sha(self):
        """A comparator edit must force a reviewed installer pin update."""
        script=(Path(__file__).parent/"manual-install-decoder-json-fix.sh").read_text()
        digest=hashlib.sha256(Path(comparison.__file__).read_bytes()).hexdigest()
        self.assertIn(digest+"  compare_current_saved_floor.py",script)
        self.assertRegex(script,r"ref_compare='[0-9a-f]{40}'")

    def test_pending_map_transaction_aborts_before_ssh(self):
        pending=comparison.FLOORS/"pending.json"
        pending.write_text("{}")
        with self.assertRaisesRegex(ValueError,"pending"):
            comparison.main()
        self.assertEqual(self.wrapper.ssh_connections,0)


if __name__=="__main__":
    unittest.main()

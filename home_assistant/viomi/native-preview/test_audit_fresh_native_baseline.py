#!/usr/bin/env python3
import unittest
import copy
import audit_fresh_native_baseline as audit


class FreshBaselineTests(unittest.TestCase):
    def setUp(self):
        self.files = {
            "mnt/UDISK/log/customer_map_list_path.plan": b"catalogue",
            "mnt/UDISK/log/carto_slam.data": b"grid",
            "mnt/UDISK/log/unfinished_data.info": b"opaque",
        }
        self.manifest = {
            "format": "viomi-native-readonly-evidence-v1",
            "matching_read_passes": 2, "remote_write_requested": False,
            "files": {k: {"bytes": len(v), "sha256": audit.existing.sha(v)}
                      for k, v in self.files.items()},
        }

    def test_exact_capture_and_non_catalogue_change(self):
        before = audit.verified_members(self.manifest, self.files)
        self.assertTrue(audit.relation(before, before)["exact_all_member_match"])
        after = {**before, "log/unfinished_data.info": b"changed"}
        r = audit.relation(after, before)
        self.assertFalse(r["exact_all_member_match"])
        self.assertTrue(r["catalogue_byte_identical"])
        self.assertEqual(r["different_common_member_count"], 1)
        self.assertEqual(audit.relation({}, before)["missing_member_count"], 3)
        self.assertEqual(audit.relation(after, {})["additional_member_count"], 3)

    def test_reject_changed_bytes_inventory_and_provenance_fields(self):
        for manifest, files in (
            ({**self.manifest, "matching_read_passes": 1}, self.files),
            ({**self.manifest, "remote_write_requested": True}, self.files),
            (self.manifest, {}),
            (self.manifest, {**self.files, "mnt/UDISK/log/other": b"x"}),
            (self.manifest, {**self.files, "mnt/UDISK/log/carto_slam.data": b"tampered"}),
        ):
            with self.assertRaises(ValueError):
                audit.verified_members(manifest, files)
        bad = copy.deepcopy(self.manifest)
        bad["files"]["mnt/UDISK/log/carto_slam.data"]["bytes"] = 999
        with self.assertRaises(ValueError):
            audit.verified_members(bad, self.files)

    def test_unknown_paths_refused_even_with_correct_hashes(self):
        files = {"mnt/UDISK/log/../log/carto_slam.data": b"x"}
        manifest = {**self.manifest, "files": {
            k: {"bytes": len(v), "sha256": audit.existing.sha(v)}
            for k, v in files.items()}}
        with self.assertRaises(ValueError):
            audit.verified_members(manifest, files)


    def test_member_categories_hide_map_ids(self):
        a = {"log/customer_map_list_path.plan": b"same",
             "log/scheme_data.info123456789": b"one",
             "log/unfinished_data.info": b"opaque"}
        b = {"log/customer_map_list_path.plan": b"same",
             "log/scheme_data.info987654321": b"two",
             "log/resume_data.info": b"resume"}
        result = audit.member_changes(a, b)
        self.assertEqual(result["scheme"], {"equal": 0, "changed": 0,
                                            "additional": 1, "missing": 1})
        self.assertEqual(result["catalogue"]["equal"], 1)
        self.assertEqual(result["unfinished_resume"]["additional"], 1)
        self.assertEqual(result["finished_resume"]["missing"], 1)
        self.assertNotIn("123456789", repr(result))
        self.assertNotIn("987654321", repr(result))
        with self.assertRaises(ValueError):
            audit.member_changes({"unknown": b"x"}, {})

    def test_qualification_reasons_reproduce_reference_gate(self):
        root = "mnt/UDISK/"
        files = {root + p: b"x" for p in ("log/carto_slam.data",
                  "log/resume_data.info", "log/customer_map_list_path.plan",
                  "log/scheme_data.info123456789")}
        files[root + "config/memory_map_specail.ini"] = b""
        candidates = dict.fromkeys(files, "regular")
        candidates.update({root + "config/" + p: "regular" for p in
            ("followWall-icp-params.ini", "map_builder.lua", "sparse_pose_graph.lua")})
        m = {"analysis": {"structure_status": "candidate_parsed",
                          "selected_candidate_root": "mnt/UDISK",
                          "candidate_validation": {
                              "map_id": 123456789,
                              "finished_grid": {"cells_sha256": "a" * 64},
                              "scheme_matches_finished_grid": True,
                              "simulation_eligible": True,
                              "simulation_review_flags": [],
                          }},
             "inventory": {"candidates": candidates,
                           "directories": {"mnt/UDISK/log": "present",
                                           "mnt/UDISK/config": "present",
                                           "data/log": "missing", "data/config": "missing"}}}
        good = audit.qualification_details(m, files)
        self.assertEqual(good["failed_checks"], [])
        self.assertTrue(good["all_reference_conditions_pass"])
        bad = copy.deepcopy(m)
        v = bad["analysis"]["candidate_validation"]
        v.update(scheme_matches_finished_grid=False, simulation_eligible=False,
                 simulation_review_flags=["PRIVATE123456789"])
        report = audit.qualification_details(bad, files)
        self.assertEqual(set(report["failed_checks"]),
                         {"scheme_matches_finished_grid", "simulation_eligible",
                          "no_simulation_review_flags"})
        self.assertEqual(report["review_flag_count"], 1)
        self.assertNotIn("PRIVATE", repr(report))
        self.assertNotIn("123456789", repr(report))
        self.assertNotIn("a" * 64, repr(report))

    def test_grid_prefix_aggregate_only(self):
        import struct
        g = audit.grid_audit
        def grid(cells):
            return g.MAGIC + g.HEADER.pack(8, 2, 2, 0., 1., 0., 1., .5) + cells
        base = grid(b"abcd")
        changed = grid(b"axcd")
        def scheme(raw):
            return g.SCHEME_HEADER + struct.pack("<II", 123456789, 0) + raw + b"suffix"
        a = {"log/carto_slam.data": changed,
             "log/unfinished_carto_slam.data": base,
             "log/scheme_data.info123456789": scheme(base)}
        b = {"log/carto_slam.data": base,
             "log/scheme_data.info123456789": scheme(base)}
        r = audit.grid_evidence(a, b)
        self.assertEqual(r["current_finished_vs_archive_finished"]["changed_cells"], 1)
        self.assertEqual(r["current_finished_vs_archive_finished"]["changed_fraction"], .25)
        self.assertTrue(r["current_scheme_vs_current_unfinished"]["same_cells"])
        self.assertTrue(r["scheme_file_sections"]["entire_scheme_file_equal"])
        self.assertFalse(audit.grid_evidence({}, b)["current_scheme_vs_archive_scheme"]["comparable"])
        self.assertNotIn("123456789", repr(r))
        self.assertNotIn("abcd", repr(r))


if __name__ == "__main__":
    unittest.main()

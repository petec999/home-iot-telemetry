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


if __name__ == "__main__":
    unittest.main()

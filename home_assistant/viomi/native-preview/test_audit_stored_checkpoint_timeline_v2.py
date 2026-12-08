"""Synthetic data only: classify archive-grid candidates for both floors.

Verifies that no result asserts physical floor or unmasks raw private data.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

import audit_stored_checkpoint_timeline as prior
import audit_stored_checkpoint_timeline_v2 as v2
from test_audit_stored_checkpoint_timeline import sample,write_zip


class TwoArchiveReviewTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name)
        floor=home/"floor-control"
        folder=home/"evidence"
        floor.mkdir()
        folder.mkdir()
        self.saved=floor
        self.evidence=folder
        self.part=sample(finished=(1,1,1,1))
        self.top=sample(finished=(9,9,9,9),scheme_cells=(9,9,9,9),
                        scheme_name="scheme_data.info20",
                        catalog=b"PRIVATE_UPPER_REFERENCE")
        write_zip(floor/"parter.zip",self.part)
        write_zip(floor/"pietro.zip",self.top)
        for obj,key,value in (
            (prior,"EVIDENCE",folder),
            (v2,"FLOOR_DIR",floor),
        ):
            patch=mock.patch.object(obj,key,value)
            patch.start()
            self.addCleanup(patch.stop)

    def capture(self,index,files):
        return write_zip(self.evidence/f"candidate-20261208T10{index:02}00000000Z-native.zip",
                         files)

    def test_both_floors_checked_and_only_archival_candidate_returned(self):
        self.capture(0,self.top)
        self.capture(1,self.part)
        self.capture(2,sample(finished=(1,1,1,2),unfinished=(1,1,3,1)))
        result=v2.run()
        self.assertEqual(result["capture_count"],3)
        self.assertEqual(result["parsed_count"],3)
        self.assertEqual(result["archival_grid_catalogue_candidates_count"],
                         {"parter":2,"pietro":1})
        one,two,three=result["captures"]
        self.assertEqual(one["archival_grid_catalogue_candidate"],"pietro")
        self.assertEqual(two["archival_grid_catalogue_candidate"],"parter")
        self.assertEqual(three["archival_grid_catalogue_candidate"],"parter")
        self.assertTrue(one["archive_candidate_is_not_physical_floor_confirmation"])
        self.assertEqual(three["checkpoint_state"],"finished_and_unfinished")
        trio=three["three_way_overlapping_changes"]
        self.assertTrue(trio["comparable"])
        self.assertEqual(trio["all_three_equal"],2)
        self.assertEqual(trio["only_finished_differs"],1)
        self.assertEqual(trio["only_unfinished_differs"],1)
        self.assertEqual(trio["finished_and_unfinished_changed_to_same_value"],0)
        self.assertEqual(trio["all_three_values_differ"],0)
        self.assertEqual(trio["cell_count"],4)
        self.assertFalse(result["navigation_authorized"])
        self.assertFalse(result["physical_floor_confirmed"])
        self.assertFalse(result["restore_authorized"])
        self.assertFalse(result["room_cleaning_authorized"])
        self.assertEqual(result["ssh_connections"],0)
        text=json.dumps(result)
        for private in ("PRIVATE_UPPER_REFERENCE","scheme_data.info20",
                        "cells_sha256","finished_map_id","candidate-2026"):
            self.assertNotIn(private,text)

    def test_unmatched_catalogue_is_not_assumed_to_be_another_floor(self):
        unknown=sample(finished=(1,1,1,2),catalog=b"UNKNOWN_PRIVATE_CATALOG")
        self.capture(0,unknown)
        row=v2.run()["captures"][0]
        self.assertIsNone(row["archival_grid_catalogue_candidate"])
        self.assertFalse(row["reference_distances"]["comparable"])

    def test_nonidentical_but_collision_references_fail_closed(self):
        # Even if the same pixels/catalogue appear under a distinct native ID,
        # no physical floor may be inferred; if archive IDs collide, refuse.
        write_zip(self.saved/"pietro.zip",self.part)
        with self.assertRaisesRegex(ValueError,"duplicated saved floor reference"):
            v2.run()

    def test_bad_pietro_backup_blocks_whole_report(self):
        path=self.saved/"pietro.zip"
        path.unlink()
        self.capture(0,self.part)
        with self.assertRaises((ValueError,OSError)):
            v2.run()

    def test_missing_unfinished_metadata_refuses_row_without_aborting_all(self):
        bad=sample(finished=(1,1,1,1),unfinished=(1,1,1,2))
        bad.pop("mnt/UDISK/log/unfinished_data.info")
        self.capture(0,bad)
        self.capture(1,self.part)
        results=v2.run()["captures"]
        self.assertEqual(results[0]["status"],"refused")
        self.assertEqual(results[1]["status"],"parsed")
        self.assertIsNone(results[0].get("archival_grid_catalogue_candidate"))
        self.assertFalse(v2.run()["navigation_authorized"])

    def test_only_archived_files_eligible(self):
        self.capture(0,self.part)
        write_zip(self.evidence/"surprise.zip",self.top)
        self.assertEqual(v2.run()["capture_count"],1)
        self.assertIsNone(v2.run(limit=1).get("robot_map_restore_request"))
        with self.assertRaisesRegex(ValueError,"limit"):
            v2.run(limit=17)

if __name__=="__main__":
    unittest.main()

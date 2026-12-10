#!/usr/bin/env python3
"""Synthetic archive and name-only preflight tests, no private maps."""
from dataclasses import replace
import hashlib
import io
import json
import unittest
import zipfile

import customer_map_codec as customers
import native_map_catalogue as catalogue
import native_rename_preflight as audit
from test_native_delta_guard import fixture_files
from test_native_area_codec import load_pinned

def archive(files,*,bad_hash=False):
    private={"mnt/UDISK/"+k:v for k,v in files.items()}
    manifest={"format":"viomi-native-readonly-evidence-v1","matching_read_passes":2,
              "remote_write_requested":False,"files":{
              k:{"bytes":len(v),"sha256":hashlib.sha256(v).hexdigest()} for k,v in private.items()}}
    if bad_hash:
        manifest["files"][next(iter(private))]["sha256"]="0"*64
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps(manifest))
        for k,v in private.items():z.writestr("raw/"+k,v)
    return stream.getvalue()

class PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def test_pure_preflight_and_plan_selection_refusal(self):
        files,_=fixture_files()
        original=dict(files)
        report=audit.analyze(files,self.mrpt)
        self.assertEqual(report["hypothetical_name_only_trials_passed"],8)
        self.assertEqual(report["synthetic_plan_selection_changes_rejected"],4)
        self.assertEqual(report["unexpected_plan_selection_accepts"],0)
        self.assertEqual(report["map_profiles"][0]["fixed_plan_1_count"],0)
        self.assertFalse(report["vendor_behavior_emulated"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertFalse(report["navigation_authorized"])
        self.assertNotIn("Ground",repr(report))
        self.assertNotIn("111",repr(report))
        self.assertEqual(files,original)

    def test_plan1_distinguishes_mirrors_and_custom_names(self):
        files,_=fixture_files()
        old=customers.decode(files[catalogue.NAME])
        p=old.current
        plan=replace(p.plans[0],plan_id=1,
                     rooms=(p.rooms[0],replace(p.rooms[1],name_bytes=b"Private custom name")))
        updated=replace(p,plans=(plan,),current_plan_id=1)
        report=audit.plan_profile(updated)
        self.assertTrue(report["current_plan_is_1"])
        self.assertEqual(report["fixed_plan_1_count"],1)
        self.assertEqual(report["plan_1_details"]["different_name_count"],1)
        self.assertEqual(report["plan_1_details"]["exact_native_room_record_count"],1)
        self.assertFalse(report["plan_1_details"]["complete_room_records_match"])
        self.assertNotIn("Private custom name",repr(report))

    def test_manifest_validation(self):
        files,_=fixture_files()
        self.assertEqual(audit.archive_files(archive(files)),files)
        with self.assertRaises(ValueError):
            audit.archive_files(archive(files,bad_hash=True))

    def test_unqualified_map_does_not_run_hypothetical_trials(self):
        files,_=fixture_files()
        files.pop(catalogue.SLAM)
        report=audit.analyze(files,self.mrpt)
        self.assertFalse(report["all_native_maps_qualified_read_only"])
        self.assertEqual(report["hypothetical_name_only_trials"],0)
        self.assertFalse(report["firmware_map_write_authorized"])

if __name__=="__main__":
    unittest.main()

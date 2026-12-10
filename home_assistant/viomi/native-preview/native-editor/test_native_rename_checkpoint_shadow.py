#!/usr/bin/env python3
"""Synthetic shadow comparisons with the actual independently pinned MRPT codec."""
from dataclasses import replace
import json
import unittest

import customer_map_codec as customers
import native_map_catalogue as cat
import native_rename_checkpoint_shadow as shadow
import native_scheme_container as schemes
from test_native_area_codec import load_pinned
from test_native_delta_guard import fixture_files
from test_native_map_catalogue import make_grid
from test_native_room_binding import pose


class CheckpointRenameShadowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt = load_pinned()

    def fixture(self, *, changed=True):
        files,_ = fixture_files()
        old = customers.verified_roundtrip(files[cat.NAME])
        key = "log/scheme_data.info111"
        reference = {cat.NAME:customers.encode(replace(old,maps=(old.current,))),
                     cat.SLAM:files[cat.SLAM],key:files[key],
                     "log/resume_data.info":b"synthetic-resume",
                     shadow.MARKER:b""}
        scheme = schemes.verified_roundtrip(reference[key],self.mrpt)
        observed = {**reference,key:schemes.encode(replace(scheme,first_pose=pose(.5,.5))),
                    cat.SLAM:make_grid(4) if changed else reference[cat.SLAM],
                    "log/resume_data.info":b"changed-synthetic-resume",
                    "log/unfinished_carto_slam.data":make_grid(5),
                    "log/unfinished_data.info":b"synthetic-unfinished"}
        return reference,observed,key

    def test_incoherent_checkpoint_never_passes_strict_guard(self):
        ref,obs,_=self.fixture()
        before=dict(obs)
        report=shadow.trials(ref,obs,self.mrpt)
        self.assertEqual(report["hypothetical_catalogue_only_trials"],4)
        self.assertEqual(report["strict_reference_trials_passed"],4)
        self.assertEqual(report["strict_observed_snapshot_trials_refused"],4)
        self.assertEqual(report["strict_observed_snapshot_trials_passed"],0)
        self.assertEqual(report["scheme_vs_finished_changed_cells"],1)
        self.assertEqual(report["scheme_vs_unfinished_changed_cells"],1)
        self.assertTrue(report["all_non_catalogue_bytes_preserved_in_shadow"])
        self.assertTrue(report["strict_checkpoint_mismatch_preserved"])
        self.assertFalse(report["stored_snapshot_is_live_capture"])
        self.assertEqual(obs,before)
        self.assertNotIn("synthetic-resume",repr(report))
        self.assertNotIn("Offline shadow",repr(report))

    def test_coherent_checkpoint_still_diagnostic_only(self):
        ref,obs,_=self.fixture(changed=False)
        result=shadow.trials(ref,obs,self.mrpt)
        self.assertEqual(result["strict_observed_snapshot_trials_passed"],4)
        self.assertEqual(result["strict_observed_snapshot_trials_refused"],0)
        self.assertFalse(result["strict_checkpoint_mismatch_preserved"])
        self.assertFalse(result["stored_snapshot_is_live_capture"])

    def test_wrong_inventory_and_changed_static_sections_refused(self):
        ref,obs,key=self.fixture()
        scheme=schemes.verified_roundtrip(obs[key],self.mrpt)
        cases=[
            {**obs,"log/unexpected":b"x"},
            {k:v for k,v in obs.items() if k!="log/unfinished_data.info"},
            {k:v for k,v in obs.items() if k!="log/resume_data.info"},
            {**obs,shadow.MARKER:b"changed"},
            {**obs,key:schemes.encode(replace(scheme,path_poses=(pose(.5,.5),)))},
            {**obs,cat.NAME:ref[cat.NAME]+b"x"},
            {**obs,cat.SLAM:obs[cat.SLAM]+b"x"},
            {**obs,"log/unfinished_carto_slam.data":b"invalid grid"},
        ]
        for n,bad in enumerate(cases):
            with self.subTest(case=n),self.assertRaises((ValueError,TypeError,KeyError)):
                shadow.trials(ref,bad,self.mrpt)

    def test_independent_pins_and_duplicate_json_keys(self):
        record={"archive_sha256":"a"*64,"workspace_png_sha256":"b"*64}
        doc={"format":"viomi-native-rename-source-pins-v1",
             "sources":{"parter":record,"pietro":record}}
        self.assertEqual(shadow.source_pins(json.dumps(doc).encode()),doc["sources"])
        for bad in (b'{"format":"x","format":"y"}',
                    json.dumps({**doc,"sources":{"parter":record}}).encode(),
                    json.dumps({**doc,"sources":{"parter":record,"pietro":{**record,"archive_sha256":"bad"}}}).encode()):
            with self.assertRaises(ValueError):
                shadow.source_pins(bad)


if __name__ == "__main__":
    unittest.main()

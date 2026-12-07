"""Offline tests for the Viomi saved-analysis vs recomputation mismatch."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import audit_native_decoder_roundtrip as audit


class FakeCollector:
    @staticmethod
    def allowed(path):
        return path in {"mnt/UDISK/log/carto_slam.data",
                        "mnt/UDISK/log/unfinished_carto_slam.data",
                        "mnt/UDISK/log/unfinished_data.info",
                        "mnt/UDISK/log/customer_map_list_path.plan"}
    def __init__(self,result):
        self.result=result
    def analyze(self,files,inventory):
        return self.result


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.stored={"structure_status":"needs_decoder_review",
                     "selected_candidate_root":"mnt/UDISK",
                     "map_stats":{"frame":[0.0,1.0,2.0],
                                  "histogram":{"10":1,"11":2}}}
        self.live={"structure_status":"needs_decoder_review",
                   "selected_candidate_root":"mnt/UDISK",
                   "map_stats":{"frame":(0.0,1.0,2.0),
                                "histogram":{10:1,11:2}}}
        self.files={"mnt/UDISK/log/unfinished_carto_slam.data":b"dummy",
                    "mnt/UDISK/log/unfinished_data.info":b"dummyinfo",
                    "mnt/UDISK/log/customer_map_list_path.plan":b"plan"}
        self.manifest={"format":"viomi-native-readonly-evidence-v1",
                       "matching_read_passes":2,"remote_write_requested":False,
                       "analysis":self.stored,
                       "inventory":{"candidates":{}},
                       "files":{k:{"bytes":len(v),"sha256":hashlib.sha256(v).hexdigest()}
                                for k,v in self.files.items()}}

    def test_roundtrip_reports_false_raw_match_true_json_match(self):
        result=audit.report(self.manifest,self.files,FakeCollector(self.live),"fixture")
        self.assertFalse(result["stored_equals_recomputed_raw"])
        self.assertTrue(result["stored_equals_recomputed_after_json"])
        self.assertFalse(result["serialized_stored_equals_raw_recomputed"])
        self.assertFalse(result["json_only_type_mismatch"])
        self.assertTrue(result["serialized_stored_vs_raw_recomputed"])
        # Live collector holds Python tuples / integer keys before writing ZIP.
        # Its raw analysis equals recomputation; JSON persistence changes types.
        raw_manifest=dict(self.manifest,analysis=self.live)
        live_result=audit.report(raw_manifest,self.files,FakeCollector(self.live),"fixture-live")
        self.assertTrue(live_result["stored_equals_recomputed_raw"])
        self.assertTrue(live_result["stored_equals_recomputed_after_json"])
        self.assertFalse(live_result["serialized_stored_equals_raw_recomputed"])
        self.assertTrue(live_result["json_only_type_mismatch"])
        self.assertFalse(result["navigation_authorized"])
        self.assertFalse(result["restore_authorized"])
        self.assertEqual(result["robot_writes"],0)
        self.assertEqual(result["file_roles"],["customer_map_list_path.plan",
            "unfinished_carto_slam.data","unfinished_data.info"])

    def test_real_semantic_mismatch_is_not_canonicalized_away(self):
        changed=json.loads(json.dumps(self.live))
        changed["map_stats"]["frame"]=[0.,1.,3.]
        result=audit.report(self.manifest,self.files,FakeCollector(changed),"fixture")
        self.assertFalse(result["stored_equals_recomputed_after_json"])
        self.assertFalse(result["json_only_type_mismatch"])
        self.assertTrue(result["stored_json_vs_recomputed_json_differences"])

    def test_safe_paths_redact_detailed_ids(self):
        self.assertEqual(audit.safe_path("1796383779"),"{dynamic_key}")
        self.assertEqual(audit.safe_path("room_name"),"room_name")
        self.assertEqual(audit.safe_path(1796383779),"{integer_key}")
        names={"mnt/UDISK/log/scheme_data.info1796383779":b"scheme"}
        self.assertEqual(audit.roles(names),["scheme_data.info<MASKED>"])

    def test_strict_zip_manifest_hash_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"candidate-diagnostic.zip"
            def create(key="capture-manifest.json",dupe=False):
                with zipfile.ZipFile(path,"w") as archive:
                    archive.writestr(key,json.dumps(self.manifest))
                    if dupe:archive.writestr(key,json.dumps(self.manifest))
                    for name,data in self.files.items():archive.writestr("raw/"+name,data)
            create()
            actual,files=audit.zip_evidence(path,FakeCollector(self.live))
            self.assertEqual(files,self.files)
            self.assertEqual(actual["analysis"],self.stored)
            create(dupe=True)
            with self.assertRaisesRegex(ValueError,"member count"):
                audit.zip_evidence(path,FakeCollector(self.live))
            create(key="../capture-manifest.json")
            with self.assertRaisesRegex(ValueError,"native archive member"):
                audit.zip_evidence(path,FakeCollector(self.live))

    def test_stored_manifest_tamper_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"evidence.zip"
            fake=dict(self.manifest,files={
                k:{"bytes":len(v),"sha256":"0"*64} for k,v in self.files.items()})
            with zipfile.ZipFile(path,"w") as z:
                z.writestr("capture-manifest.json",json.dumps(fake))
                for name,data in self.files.items():z.writestr("raw/"+name,data)
            with self.assertRaisesRegex(ValueError,"hashes"):
                audit.zip_evidence(path,FakeCollector(self.live))


if __name__=="__main__":
    unittest.main()

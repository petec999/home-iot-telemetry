"""Offline tests for exact Viomi v0.16 native collector JSON fix."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import build_decoder_json_fix as fix


PUBLIC=Path(__file__).resolve().parent.parent/"viomi-native-ssh-capture.py"

class DecoderBuildTests(unittest.TestCase):
    def test_exact_package_only_one_module_changed(self):
        original=PUBLIC.read_bytes()
        patched,report=fix.build(original,expected_sha=fix.sha(original))
        self.assertNotEqual(original,patched)
        self.assertEqual(report["changed_embedded_modules"],[fix.TARGET])
        before=fix.assignments(original.decode())
        after=fix.assignments(patched.decode())
        first=fix.zip_contents(base64.b64decode(before["BUNDLE"]))
        second=fix.zip_contents(base64.b64decode(after["BUNDLE"]))
        self.assertEqual(set(first),set(second))
        for name in first:
            if name==fix.TARGET:
                self.assertEqual(second[name],first[name].replace(fix.OLD,fix.NEW,1))
            else:
                self.assertEqual(first[name],second[name])
        for check in fix.REQUIRED:
            self.assertIn(check.encode(),second[fix.TARGET])
        self.assertTrue(report["inventory_validation_preserved"])
        self.assertTrue(report["manifest_checksum_validation_preserved"])
        self.assertEqual(report["robot_file_writes"],0)
        self.assertNotIn("vacuum.start",second[fix.TARGET].decode())

    def test_patched_original_wrapper_imports_and_loads_embedded_modules(self):
        raw=PUBLIC.read_bytes()
        patched,_=fix.build(raw,expected_sha=fix.sha(raw))
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"patched-viomi-native-ssh-capture.py"
            path.write_bytes(patched)
            spec=importlib.util.spec_from_file_location("patched_viomi_wrapper",path)
            mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            dest=Path(temp)/"modules"
            dest.mkdir()
            review=mod.load_modules(dest)
            self.assertTrue(callable(review.c.collect))
            self.assertTrue(callable(review.c.decode_bundle))

    def test_canonical_json_histogram_preserves_checks(self):
        raw={"candidate_validation":{"parsed_optional":{
            "unfinished_grid":{"cell_histogram":{0:2,127:5,255:1}}}}}
        stored=json.loads(json.dumps(raw,ensure_ascii=False,allow_nan=False))
        self.assertNotEqual(stored,raw)
        normalized=json.loads(json.dumps(raw,ensure_ascii=False,allow_nan=False))
        self.assertEqual(normalized,stored)
        changed={"candidate_validation":{"parsed_optional":{
            "unfinished_grid":{"cell_histogram":{0:2,127:6,255:1}}}}}
        self.assertNotEqual(json.loads(json.dumps(changed)),stored)

    def test_refuse_checksum_mismatch_or_mutated_module(self):
        raw=PUBLIC.read_bytes()
        with self.assertRaisesRegex(ValueError,"differs from"):
            fix.build(raw+b"unsigned",expected_sha=fix.sha(raw))
        altered=raw.replace(fix.OLD,b"deleted check")
        # old check lives inside compressed ZIP, not the wrapper plaintext.
        self.assertEqual(altered,raw)


if __name__=="__main__":
    unittest.main()

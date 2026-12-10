#!/usr/bin/env python3
"""Exercise the actual candidate bytes and strict recovery, no robot/files."""
from dataclasses import replace
import json
import unittest

import customer_map_codec as customers
import native_map_catalogue as cat
import native_rename_preflight as archives
import native_rename_transaction as transaction
from test_native_workspace_rename_intent import WorkspaceIntentTests
from test_native_area_codec import load_pinned


class TransactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def fixture(self,mirror=True):
        doc,raw,png,pins,_,_=WorkspaceIntentTests().fixture()
        doc["update_exact_plan_name_mirrors"]=mirror
        req=json.dumps(doc).encode()
        return req,raw,png,self.mrpt,pins,archives.archive_files(raw),doc

    def test_exact_native_candidate_and_recovery(self):
        for mirror in (False,True):
            with self.subTest(mirror=mirror):
                req,raw,png,mrpt,pins,files,doc=self.fixture(mirror)
                args=(req,raw,png,mrpt)
                c=transaction.prepare(*args,**pins)
                self.assertEqual(c.original_catalogue,files[cat.NAME])
                self.assertNotEqual(c.proposed_catalogue,c.original_catalogue)
                before=customers.verified_roundtrip(c.original_catalogue)
                after=customers.verified_roundtrip(c.proposed_catalogue)
                self.assertEqual(after.current,after.maps[0])
                self.assertEqual(before.current.rooms[0],after.current.rooms[0])
                self.assertEqual(after.current.rooms[1],replace(before.current.rooms[1],name_bytes=doc["requested_name"].encode()))
                for a,b in zip(before.current.plans[0].rooms,after.current.plans[0].rooms):
                    self.assertEqual(a,replace(b,name_bytes=a.name_bytes))
                    self.assertEqual(b.name_bytes,doc["requested_name"].encode() if mirror and a.field_4==10 else a.name_bytes)
                report=transaction.recheck(c,*args,**pins)
                self.assertEqual(report["changed_native_file_count"],1)
                self.assertEqual(report["exact_plan_name_mirror_updates"],int(mirror))
                self.assertTrue(report["exact_original_restoration_simulated"])
                self.assertFalse(report["firmware_map_write_authorized"])
                self.assertNotIn(doc["requested_name"],repr(report))
                self.assertNotIn(doc["archive_sha256"],repr(report))
                proposed={**files,cat.NAME:c.proposed_catalogue}
                recovery=transaction.recovery_preview(c,proposed,*args,**pins)
                self.assertTrue(recovery["original_snapshot_restored_in_memory_byte_exact"])
                self.assertEqual(files,archives.archive_files(raw))

    def test_fail_closed_stale_or_tampered(self):
        req,raw,png,mrpt,pins,files,doc=self.fixture()
        args=(req,raw,png,mrpt)
        c=transaction.prepare(*args,**pins)
        for forged in (replace(c,source_intent_sha256="0"*64),
                       replace(c,proposed_catalogue=c.original_catalogue),
                       replace(c,baseline_fingerprints=()),
                       replace(c,exact_plan_name_mirror_updates=0)):
            with self.assertRaises(ValueError):
                transaction.recheck(forged,*args,**pins)
        changed=json.dumps({**doc,"requested_name":"Another name"}).encode()
        with self.assertRaises(ValueError):
            transaction.recheck(c,changed,raw,png,mrpt,**pins)
        with self.assertRaises(ValueError):
            transaction.prepare(*args,**{**pins,"expected_archive_sha256":"0"*64})
        proposed={**files,cat.NAME:c.proposed_catalogue}
        for observed in (files,{**proposed,cat.SLAM:files[cat.SLAM]+b"x"},
                         {**proposed,"log/extra":b"x"},
                         {k:v for k,v in proposed.items() if k!=cat.SLAM}):
            with self.assertRaises(ValueError):
                transaction.recovery_preview(c,observed,*args,**pins)
        self.assertNotIn(doc["requested_name"],repr(c))
        self.assertNotIn(doc["archive_sha256"],repr(c))

if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Durable journal primitives tested in disposable local directories only."""
import tempfile
from pathlib import Path
import unittest

import native_floor_transfer_journal as journal
import native_floor_transfer_fs_trial as fs
import test_native_floor_transfer_shadow as fixtures
from test_native_area_codec import load_pinned
from test_native_rename_preflight import archive


class FloorTransferJournalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def setUp(self):
        fixture=fixtures.FloorTransferShadowTests()
        fixture.mrpt=self.mrpt
        self.refs,self.observed=fixture.fixture()
        self.references_raw={k:archive(v) for k,v in self.refs.items()}
        self.source_raw=archive(self.observed)
        self.pins={k:journal.shadow.sha(v) for k,v in self.references_raw.items()}
        self.kw={"references_raw":self.references_raw,"pins":self.pins,
                 "source_label":"parter","target_label":"pietro","mrpt":self.mrpt}
        self.work=tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root=Path(self.work.name).resolve()
        (self.root/"lock").touch(mode=0o600)

    def test_prepare_arm_reopen_and_all_prefixes(self):
        with journal.locked(self.root) as j:
            report=j.prepare(self.source_raw,**self.kw)
            self.assertFalse(report["pending_armed"])
            self.assertFalse((self.root/"pending.json").exists())
            self.assertEqual((report["source_members"],report["target_members"]),(7,5))
            self.assertEqual((j.path(report["id"])/"source.zip").read_bytes(),self.source_raw)
            result=j.arm(report["id"],expected_plan_sha=report["plan_sha256"],**self.kw)
            self.assertTrue(result["pending_armed"])
            self.assertFalse(result["device_write_authorized"])
        with self.assertRaises(ValueError):
            j.path(report["id"])
        with journal.locked(self.root) as j:
            checked=j.open_pending(**self.kw)
            moves,rows=fs.expected_states(checked["source"],checked["target"])
            self.assertEqual(len(moves),10)
            for i,row in enumerate(rows):
                observed={k:row[k] for k in ("live","staged","old")}
                recovered=journal.classify(checked,observed)
                self.assertEqual(recovered["matched_prefix"],i)
                self.assertEqual(recovered["all_target_members_verified"],i==10)
                self.assertFalse(recovered["boot_authorized"])
                self.assertFalse(recovered["device_write_authorized"])
            self.assertTrue((self.root/"pending.json").exists())

    def test_changed_source_backup_refused(self):
        with journal.locked(self.root) as j:
            report=j.prepare(self.source_raw,**self.kw)
            p=j.path(report["id"])/"source.zip"
            p.write_bytes(self.source_raw+b"x")
            with self.assertRaises((ValueError,KeyError)):
                j.arm(report["id"],expected_plan_sha=report["plan_sha256"],**self.kw)
            self.assertFalse((self.root/"pending.json").exists())

    def test_pins_and_approval_digest_mismatch_refused(self):
        with journal.locked(self.root) as j:
            report=j.prepare(self.source_raw,**self.kw)
            with self.assertRaises(ValueError):
                j.arm(report["id"],expected_plan_sha="0"*64,**self.kw)
            bad={**self.kw,"pins":{**self.pins,"parter":"0"*64}}
            with self.assertRaises(ValueError):
                j.arm(report["id"],expected_plan_sha=report["plan_sha256"],**bad)
            self.assertFalse((self.root/"pending.json").exists())

    def test_existing_pending_and_lock_are_never_overwritten(self):
        with journal.locked(self.root) as j:
            report=j.prepare(self.source_raw,**self.kw)
            with self.assertRaises(BlockingIOError):
                with journal.locked(self.root):
                    pass
            (self.root/"pending.json").write_bytes(b"legacy or damaged")
            with self.assertRaises(ValueError):
                j.arm(report["id"],expected_plan_sha=report["plan_sha256"],**self.kw)
            self.assertEqual((self.root/"pending.json").read_bytes(),b"legacy or damaged")

    def test_unknown_partial_state_refused(self):
        with journal.locked(self.root) as j:
            report=j.prepare(self.source_raw,**self.kw)
            j.arm(report["id"],expected_plan_sha=report["plan_sha256"],**self.kw)
            checked=j.open_pending(**self.kw)
            _,rows=fs.expected_states(checked["source"],checked["target"])
            row={k:dict(rows[4][k]) for k in ("live","staged","old")}
            row["old"]["log/carto_slam.data"]=b"corruption"
            with self.assertRaises(ValueError):
                journal.classify(checked,row)


if __name__=="__main__":
    unittest.main()

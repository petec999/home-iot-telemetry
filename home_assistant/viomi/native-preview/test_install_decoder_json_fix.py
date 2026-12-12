"""Synthetic guarded install/recovery tests for exact Viomi decoder JSON patch."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

import install_decoder_json_fix as mod


@contextmanager
def no_lock(*args,**kw):
    yield


class FakeBridge:
    def __init__(self):self.launched=0;self.fail_once=False
    def token(self):return "test-token"
    def atomic(self,path,data,mode=None):
        path.write_bytes(data)
        if mode is not None:path.chmod(mode)
    def launch(self):
        self.launched+=1
        if self.fail_once:
            self.fail_once=False
            raise RuntimeError("Simulated launch failure")


class DecoderInstallTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home=Path(temp.name)/"map-manager"
        home.mkdir()
        (home/"floor-control").mkdir()
        cap=home/"viomi-native-ssh-capture.py"
        cap.write_bytes(b"synthetic-original-wrapper")
        cap.chmod(0o600)
        bridge=home/"floor-bridge.py"
        bridge.write_bytes(b"synthetic-current-bridge")
        lock=home/"decoder-json-fix-install.lock"
        self.home,self.cap,self.bridge,self.lock=home,cap,bridge,lock
        self.original=cap.read_bytes()
        self.patched=b"synthetic-fixed-wrapper"
        self.fake=FakeBridge()
        self.stops=0
        self.expected={
            "changed_embedded_modules":[mod.builder.TARGET],
            "manifest_checksum_validation_preserved":True,
            "inventory_validation_preserved":True}
        self.patches=[
            mock.patch.object(mod,"BASE",home),
            mock.patch.object(mod,"FLOORS",home/"floor-control"),
            mock.patch.object(mod,"WRAPPER",cap),
            mock.patch.object(mod,"BRIDGE",bridge),
            mock.patch.object(mod,"LOCK",lock),
            mock.patch.object(mod,"EXPECTED_BRIDGE_SHA",hashlib.sha256(bridge.read_bytes()).hexdigest()),
            mock.patch.object(mod,"EXPECTED_PATCHED_SHA",hashlib.sha256(self.patched).hexdigest()),
            mock.patch.object(mod.builder,"EXPECTED_INSTALLED_SHA",hashlib.sha256(self.original).hexdigest()),
            mock.patch.object(mod.builder,"build",return_value=(self.patched,self.expected)),
            mock.patch.object(mod.helpers,"load",return_value=self.fake),
            mock.patch.object(mod.helpers,"exclusive",side_effect=no_lock),
            mock.patch.object(mod.helpers,"can_install",return_value=True),
            mock.patch.object(mod.helpers,"get_report",return_value={"t":int(time.time())+20,
                                                                   "p":0,"b":0,"a":"parter","r":1,
                                                                   "m":"Mapa rozpoznana"}),
            mock.patch.object(mod.helpers,"worker_pid",return_value=12345),
            mock.patch.object(mod.helpers,"stop_worker",side_effect=self.stop),
        ]
        for p in self.patches:
            p.start();self.addCleanup(p.stop)

    def stop(self):
        self.stops+=1

    def test_exact_upgrade_keeps_backup_and_reloads_one_worker(self):
        mod.run()
        self.assertEqual(self.cap.read_bytes(),self.patched)
        self.assertEqual(self.fake.launched,1)
        self.assertEqual(self.stops,1)
        self.assertEqual(self.cap.stat().st_mode & 0o777,0o600)
        backups=list(self.home.glob("decoder-json-fix-backup-*"))
        self.assertEqual(len(backups),1)
        self.assertEqual((backups[0]/"viomi-native-ssh-capture.py").read_bytes(),
                         self.original)

    def test_rollback_after_relaunch_failure(self):
        self.fake.fail_once=True
        with self.assertRaisesRegex(RuntimeError,"Simulated launch failure"):
            mod.run()
        self.assertEqual(self.cap.read_bytes(),self.original)
        self.assertEqual(self.stops,2)
        self.assertEqual(self.fake.launched,2)

    def test_missing_original_fails_without_worker_change(self):
        self.cap.write_bytes(b"unexpected alteration")
        with self.assertRaisesRegex(RuntimeError,"original native collector changed"):
            mod.run()
        self.assertEqual(self.stops,0)
        self.assertEqual(self.fake.launched,0)


if __name__=="__main__":
    unittest.main()

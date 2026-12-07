"""Synthetic exact-upgrade installation and rollback tests; no HA or vacuum."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import install_live_tracking_v3 as installer
import patch_live_tracking_v2 as prior
import patch_live_tracking_v3 as patch


class FakeWS:
    def __init__(self,url):
        self.item={"id":"vid123","url":url,"type":"module"}
        self.commands=[]
        self.fail_once=False
    def call(self,op,**kwargs):
        self.commands.append((op,kwargs))
        if op=="lovelace/resources":
            return [self.item.copy()]
        if op=="lovelace/resources/update":
            self.item["url"]=kwargs["url"]
            if self.fail_once:
                self.fail_once=False
                raise RuntimeError("Simulated error after HA update")
            return {}
        raise AssertionError(op)
    def close(self):pass


class LiveV3InstallTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home=Path(temp.name)
        self.root=home/"map-manager"
        self.root.mkdir()
        self.js=home/"www"/"viomi"/"viomi-room-map.js"
        self.js.parent.mkdir(parents=True)
        self.prefix=(b"class ViomiRoomMap extends HTMLElement {}\n"
                     b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
                     b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        self.v2=self.prefix+prior.upgraded_suffix().encode()
        self.js.write_bytes(self.v2)
        self.v2sha=hashlib.sha256(self.v2).hexdigest()
        self.old_url=installer.URL+"?v=live-track-v2-"+self.v2sha[:16]
        self.ws=FakeWS(self.old_url)
        patches=[
            mock.patch.object(installer,"BASE",self.root),
            mock.patch.object(installer,"LOCK",self.root/"live-tracking-v3-install.lock"),
            mock.patch.object(installer,"JS",self.js),
            mock.patch.object(installer,"OLD_URL",self.old_url),
            mock.patch.object(installer,"socket",return_value=self.ws),
            mock.patch.object(installer.shutil,"which",return_value=None),
            mock.patch.object(prior.prior,"BASELINE",hashlib.sha256(self.prefix).hexdigest()),
            mock.patch.object(patch,"INSTALLED_V2_SHA",self.v2sha),
        ]
        for item in patches:
            item.start();self.addCleanup(item.stop)

    def test_exact_upgrade_idempotent(self):
        installer.run()
        current=self.js.read_bytes()
        self.assertIn(patch.V3_MARKER.encode(),current)
        self.assertNotIn(patch.V2_MARKER.encode(),current)
        self.assertEqual(self.ws.item["url"],
                         installer.URL+"?v=live-track-v3-"+hashlib.sha256(current).hexdigest()[:16])
        self.assertEqual(len([c for c in self.ws.commands if c[0]=="lovelace/resources/update"]),1)
        self.assertEqual(self.js.stat().st_mode & 0o777,0o644)
        installer.run()
        self.assertEqual(self.js.read_bytes(),current)
        self.assertEqual(len([c for c in self.ws.commands if c[0]=="lovelace/resources/update"]),1)
        backups=list(self.root.glob("live-tracking-v3-backup-*"))
        self.assertEqual(len(backups),1)
        self.assertEqual((backups[0]/"viomi-room-map.js").read_bytes(),self.v2)

    def test_refuse_unrelated_resource(self):
        self.ws.item["url"]=installer.URL+"?v=some-other-component"
        with self.assertRaisesRegex(RuntimeError,"differs from reviewed V2"):
            installer.run()
        self.assertEqual(self.js.read_bytes(),self.v2)

    def test_rollback_on_postcommit_failure(self):
        self.ws.fail_once=True
        with self.assertRaisesRegex(RuntimeError,"Simulated error"):
            installer.run()
        self.assertEqual(self.js.read_bytes(),self.v2)
        self.assertEqual(self.ws.item["url"],self.old_url)
        self.assertEqual(len([c for c in self.ws.commands if c[0]=="lovelace/resources/update"]),2)


if __name__=="__main__":
    unittest.main()

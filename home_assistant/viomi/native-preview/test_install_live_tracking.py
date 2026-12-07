"""Synthetic exact-source Lovelace resource patch qualification; no HA or robot."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import install_live_tracking as install
import patch_live_tracking_card as patch


class FakeWS:
    def __init__(self,url):
        self.item={"id":"abc123","url":url,"type":"module"}
        self.commands=[]
        self.fail=False
    def call(self,op,**kw):
        self.commands.append((op,kw))
        if op=="lovelace/resources":
            return [self.item.copy()]
        if op=="lovelace/resources/update":
            self.item["url"]=kw["url"]
            if self.fail:
                self.fail=False
                raise RuntimeError("Simulated HA failure after commit")
            return {}
        raise AssertionError(op)
    def close(self):pass


class LiveInstallerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home=Path(temp.name)
        self.root=home/"viomi-manager"
        self.root.mkdir()
        self.card=home/"www"/"viomi-room-map.js"
        self.card.parent.mkdir()
        self.base=(b"class ViomiRoomMap extends HTMLElement {} \n"
                   b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
                   b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        self.card.write_bytes(self.base)
        self.ws=FakeWS(next(iter(install.OLD_URLS)))
        self.patch_globals=[
            mock.patch.object(install,"ROOT",self.root),
            mock.patch.object(install,"CARD",self.card),
            mock.patch.object(install,"LOCK",self.root/"live-tracking-install.lock"),
            mock.patch.object(install,"socket",return_value=self.ws),
            mock.patch.object(install.shutil,"which",return_value=None),
            mock.patch.object(patch,"BASELINE",hashlib.sha256(self.base).hexdigest())
        ]
        for p in self.patch_globals:p.start();self.addCleanup(p.stop)

    def test_installs_exact_card_and_cache_bust_and_idempotent(self):
        install.run()
        updated=self.card.read_bytes()
        self.assertIn(patch.MARKER.encode(),updated)
        self.assertTrue(self.ws.item["url"].endswith(hashlib.sha256(updated).hexdigest()[:16]))
        self.assertEqual(self.ws.item["url"].split("?")[0],install.BASE_URL)
        self.assertEqual(len([v for v in self.ws.commands if v[0]=="lovelace/resources/update"]),1)
        install.run()
        self.assertEqual(updated,self.card.read_bytes())
        self.assertEqual(len([v for v in self.ws.commands if v[0]=="lovelace/resources/update"]),1)

    def test_exact_known_legacy_version_family(self):
        for kind in ("native-preview","native-floors","direct-position-15s","saved-gallery"):
            self.assertTrue(install.known_resource_url(install.BASE_URL+"?v="+kind+"-"+"a"*16))
        for value in (install.BASE_URL,install.BASE_URL+"?v=unknown-"+"a"*16,
                      install.BASE_URL+"?v=native-preview-<script>",
                      install.BASE_URL+"?v=native-preview-"+"f"*16+"&evil=yes"):
            self.assertFalse(install.known_resource_url(value))

    def test_refuses_unrelated_or_concurrent_resource(self):
        self.ws.item["url"]="/local/viomi/viomi-room-map.js?v=unrecognized-foreign-code"
        with self.assertRaisesRegex(RuntimeError,"Unexpected existing"):
            install.run()
        self.assertEqual(self.card.read_bytes(),self.base)

    def test_rollback_after_postcommit_error(self):
        self.ws.fail=True
        with self.assertRaisesRegex(RuntimeError,"Simulated HA"):
            install.run()
        self.assertEqual(self.card.read_bytes(),self.base)
        self.assertIn(self.ws.item["url"],install.OLD_URLS)
        self.assertEqual(len([v for v in self.ws.commands if v[0]=="lovelace/resources/update"]),2)
        self.assertEqual(len(list(self.root.glob("live-tracking-backup-*"))),1)


if __name__=="__main__":
    unittest.main()

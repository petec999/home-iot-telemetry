"""Synthetic exact installation/rollback tests for owner-run Viomi V2->V4."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import install_live_tracking_v4_owner as installer
import patch_live_tracking_card as prior_v1
import patch_live_tracking_v2 as prior_v2


class FakeWS:
    def __init__(self,url):
        self.item={"id":"viomi-test-resource","type":"module","url":url}
        self.saves=[]
        self.refuse=False
        self.fail_once=False
    def call(self,op,**kwargs):
        if op=="lovelace/resources":
            return [self.item.copy()]
        if op=="lovelace/resources/update":
            self.saves.append((op,kwargs))
            if self.refuse:raise RuntimeError("Resource modification refused")
            self.item["url"]=kwargs["url"]
            if self.fail_once:
                self.fail_once=False
                raise RuntimeError("Simulated failure after HA resource change")
            return {}
        raise AssertionError("Unexpected HA operation "+op)


class OwnerV4InstallTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name)
        self.root=home/"viomi-manager"
        self.root.mkdir(mode=0o700)
        self.js=home/"www"/"viomi"/"viomi-room-map.js"
        self.js.parent.mkdir(parents=True)
        self.prefix=(b"class ViomiRoomMap extends HTMLElement {}\n"
                     b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
                     b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        self.v2=self.prefix+prior_v2.upgraded_suffix().encode("utf-8")
        self.v2sha=hashlib.sha256(self.v2).hexdigest()
        self.old_url=installer.RESOURCE+"?v=live-track-v2-"+self.v2sha[:16]
        self.ws=FakeWS(self.old_url)
        self.js.write_bytes(self.v2)
        pins=[
            (installer,"JS",self.js),
            (installer,"ROOT",self.root),
            (installer,"OLD_SHA",self.v2sha),
            (installer,"OLD_URL",self.old_url),
            (installer.shutil,"which",lambda x:None),
            (prior_v1,"BASELINE",hashlib.sha256(self.prefix).hexdigest()),
        ]
        for obj,key,value in pins:
            p=mock.patch.object(obj,key,value)
            p.start();self.addCleanup(p.stop)
        self.patch, self.helper=installer.load_all()
        p=mock.patch.object(self.patch,"INSTALLED_V2_SHA",self.v2sha)
        p.start();self.addCleanup(p.stop)
        # Exact modules are deliberately loaded under python -I, so the
        # reviewed V1 guard used by V4 belongs to that module instance.
        p=mock.patch.object(self.patch.v2.prior,"BASELINE",
                            hashlib.sha256(self.prefix).hexdigest())
        p.start();self.addCleanup(p.stop)

    def test_isolated_python_self_test_loads_verified_companions(self):
        result=subprocess.run([sys.executable,"-I",str(Path(installer.__file__)),
                               "--self-test"],capture_output=True,text=True,
                              timeout=15,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("verified all five source SHAs",result.stdout)

    def test_dry_run_never_edits_asset_or_resource(self):
        before=self.js.read_bytes()
        plan=installer.apply(self.patch,self.ws)
        self.assertEqual(plan["result"],"dry_run")
        self.assertEqual(plan["from_sha256"],self.v2sha)
        self.assertIn("live-track-v4-",plan["target_resource_version"])
        self.assertEqual(self.js.read_bytes(),before)
        self.assertEqual(self.ws.item["url"],self.old_url)
        self.assertEqual(self.ws.saves,[])
        self.assertEqual(list(self.root.glob("live-tracking-v4-backup-*")),[])

    def test_install_backup_idempotence_and_strict_rollback(self):
        result=installer.apply(self.patch,self.ws,yes=True)
        self.assertEqual(result["result"],"installed")
        self.assertTrue(result["asset_verified"])
        self.assertTrue(result["resource_verified"])
        self.assertEqual(len(self.ws.saves),1)
        self.assertEqual(self.ws.item["url"],result["target_resource_version"])
        self.assertIn(self.patch.V4_MARKER.encode(),self.js.read_bytes())
        backup=self.root/result["backup_name"]
        self.assertEqual(backup.stat().st_mode&0o777,0o700)
        self.assertEqual((backup/"metadata.json").stat().st_mode&0o777,0o600)
        self.assertEqual((backup/"viomi-room-map.js").read_bytes(),self.v2)
        self.assertEqual(installer.apply(self.patch,self.ws,yes=True)["result"],
                         "already_installed")
        self.assertEqual(len(self.ws.saves),1)
        rolled=installer.rollback(self.ws,result["backup_name"])
        self.assertEqual(rolled["result"],"rolled_back")
        self.assertEqual(self.js.read_bytes(),self.v2)
        self.assertEqual(self.ws.item["url"],self.old_url)

    def test_unknown_resource_does_not_create_backup_or_edit(self):
        self.ws.item["url"]=installer.RESOURCE+"?v=other-code"
        with self.assertRaisesRegex(ValueError,"not the expected V2 URL"):
            installer.apply(self.patch,self.ws,yes=True)
        self.assertEqual(self.js.read_bytes(),self.v2)
        self.assertEqual(list(self.root.glob("live-tracking-v4-backup-*")),[])

    def test_resource_failure_restores_old_js(self):
        self.ws.fail_once=True
        with self.assertRaisesRegex(RuntimeError,"Simulated failure"):
            installer.apply(self.patch,self.ws,yes=True)
        self.assertEqual(self.js.read_bytes(),self.v2)
        self.assertEqual(self.ws.item["url"],self.old_url)
        self.assertEqual(len(self.ws.saves),2)

    def test_user_change_after_install_blocks_rollback(self):
        result=installer.apply(self.patch,self.ws,yes=True)
        self.ws.item["url"]=installer.RESOURCE+"?v=edited-by-user"
        with self.assertRaisesRegex(ValueError,"rollback would overwrite"):
            installer.rollback(self.ws,result["backup_name"])
        self.assertIn(self.patch.V4_MARKER.encode(),self.js.read_bytes())
        self.assertEqual(self.ws.item["url"],installer.RESOURCE+"?v=edited-by-user")

    def test_bad_backup_name_rejected(self):
        for name in ("../../secrets.yaml","live-tracking-v3-backup-123",
                     "live-tracking-v4-backup-Invalid"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError,"Unrecognized"):
                    installer.rollback(self.ws,name)


if __name__=="__main__":
    unittest.main()

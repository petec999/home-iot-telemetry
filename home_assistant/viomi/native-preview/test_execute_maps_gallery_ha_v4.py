"""Prove the HA Bridge V4 one-shot gallery task is pinned and fail-closed."""
from __future__ import annotations

import contextlib
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

import execute_maps_gallery_ha_v4 as job

HERE=Path(__file__).parent


class FakeModule:
    def __init__(self):
        self.events=[]
        self.refuse=False
        self.already=False
        self.flags_valid=True

    def lock(self):
        return contextlib.nullcontext()

    def upgrade(self,ws,apply=False):
        self.events.append(("upgrade",apply))
        if not apply:
            return {
                "result":"already_installed" if self.already else "dry_run",
                "dashboard":"lovelace",
                "changes_to_robot":False,
                "changes_to_floor_control":False,
                "changes_to_js_card":False,
            }
        if self.refuse:raise ValueError("Incompatible dashboard; no write")
        return {
            "result":"installed",
            "dashboard":"lovelace",
            "updated_view_path":"viomi-archiwum",
            "full_map_subviews":["viomi-mapa-parter","viomi-mapa-pietro"],
            "backup_filename":"viomi-maps-layout-test.json",
            "changes_to_robot":False if self.flags_valid else True,
            "changes_to_floor_control":False,
            "changes_to_js_card":False,
        }


class FakeWS:
    def __enter__(self):return self
    def __exit__(self,exctype,exc,tb):return False


class ApprovedGalleryTask(unittest.TestCase):
    def test_pins_both_reviewed_modules(self):
        for name,expected in ((job.HELPER,job.HELPER_SHA),
                              (job.UPGRADE,job.UPGRADE_SHA)):
            with self.subTest(name=name):
                self.assertEqual(hashlib.sha256((HERE/name).read_bytes()).hexdigest(),
                                 expected)
        mod=job.load()
        self.assertEqual(mod.original.CARD["type"],"markdown")
        self.assertEqual(mod.VPATH,"viomi-archiwum")
        self.assertEqual(mod.SUBVIEWS,
                         {"parter":"viomi-mapa-parter","pietro":"viomi-mapa-pietro"})

    def test_isolated_python_performs_only_offline_preflight(self):
        script=HERE/"execute_maps_gallery_ha_v4.py"
        run=subprocess.run([sys.executable,"-I",str(script),"--self-test"],
                           capture_output=True,text=True,timeout=15,check=False)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertIn("verified, exact SHA",run.stdout)

    def test_tampered_staged_source_is_rejected_under_python_isolated(self):
        with tempfile.TemporaryDirectory(prefix="viomi-bridge-v4-") as work:
            folder=Path(work)
            for name in (job.HELPER,job.UPGRADE,"execute_maps_gallery_ha_v4.py"):
                shutil.copyfile(HERE/name,folder/name)
            with (folder/job.UPGRADE).open("ab") as file:
                file.write(b"\n# modified without approval\n")
            run=subprocess.run(
                [sys.executable,"-I",str(folder/"execute_maps_gallery_ha_v4.py"),
                 "--self-test"],
                capture_output=True,text=True,timeout=15,check=False)
            self.assertEqual(run.returncode,2)
            self.assertIn('"result": "refused"',run.stdout)
            self.assertNotIn("modified without approval",run.stdout)
            self.assertNotIn("Traceback",run.stderr)

    def test_dry_run_then_only_one_save(self):
        fake=FakeModule()
        out=job.update(fake,FakeWS)
        self.assertEqual(fake.events,[("upgrade",False),("upgrade",True)])
        self.assertEqual(out["result"],"installed")
        self.assertEqual(out["backup_filename"],"viomi-maps-layout-test.json")
        self.assertFalse(out["changes_to_robot"])
        self.assertFalse(out["changes_to_floor_control"])
        self.assertFalse(out["changes_to_js_card"])
        self.assertEqual(out["full_map_subviews"],
                         ["viomi-mapa-parter","viomi-mapa-pietro"])

    def test_already_installed_never_rewrites(self):
        fake=FakeModule()
        fake.already=True
        out=job.update(fake,FakeWS)
        self.assertEqual(out["result"],"already_installed")
        self.assertEqual(fake.events,[("upgrade",False)])

    def test_apply_exception_does_not_claim_success(self):
        fake=FakeModule()
        fake.refuse=True
        with self.assertRaisesRegex(ValueError,"Incompatible dashboard"):
            job.update(fake,FakeWS)
        self.assertEqual(fake.events,[("upgrade",False),("upgrade",True)])

    def test_modified_action_flags_refused(self):
        fake=FakeModule()
        fake.flags_valid=False
        with self.assertRaisesRegex(ValueError,"not confirmed"):
            job.update(fake,FakeWS)

    def test_bogus_preflight_never_reaches_apply(self):
        class NoProof(FakeModule):
            def upgrade(self,ws,apply=False):
                self.events.append(("upgrade",apply))
                return {"result":"denied","changes_to_robot":False,
                        "changes_to_floor_control":False,
                        "changes_to_js_card":False}
        fake=NoProof()
        with self.assertRaisesRegex(ValueError,"preflight"):
            job.update(fake,FakeWS)
        self.assertEqual(fake.events,[("upgrade",False)])


if __name__=="__main__":
    unittest.main()

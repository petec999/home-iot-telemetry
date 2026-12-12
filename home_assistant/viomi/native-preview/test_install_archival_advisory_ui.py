"""Synthetic tests: reviewed Viomi archival UI install/rollback; no HA or robot."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import install_archival_advisory_ui as deploy
import patch_archival_advisory_card as patch
import rollback_archival_advisory_ui as restore

ORIGINAL_PATCH=patch.patch


class WebSocket:
    def __init__(self,url):
        self.url=url
        self.id="viomi-resource"
        self.closed=False
        self.fail_once=False
    def call(self,op,**kw):
        if op=="lovelace/resources":
            return [{"id":self.id,"url":self.url,"type":"module"}]
        if op=="lovelace/resources/update":
            if self.fail_once:
                self.fail_once=False
                raise RuntimeError("Simulated Lovelace write failure")
            assert kw["resource_id"]==self.id
            assert kw["res_type"]=="module"
            self.url=kw["url"]
            return {}
        raise RuntimeError("Not a permitted fake WS action")
    def close(self):self.closed=True


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        home=Path(self.temp.name)
        self.base=home/"viomi-map-manager"
        self.base.mkdir(mode=0o700)
        self.card=home/"www"/"viomi"/"viomi-room-map.js"
        self.card.parent.mkdir(parents=True)
        self.old=(b"// SAFE REVIEWED V2 CARD WITH ALL GUARDS\n" * 3800)
        self.card.write_bytes(self.old)
        self.expected=hashlib.sha256(self.old).hexdigest()
        self.ws=WebSocket(deploy.URL+"?v=live-track-v2-"+self.expected[:16])
        self.patches=[
            mock.patch.object(deploy,"BASE",self.base),
            mock.patch.object(deploy,"JS",self.card),
            mock.patch.object(deploy,"LOCK",self.base/"archival-advisory-install.lock"),
            mock.patch.object(deploy,"OLD_URL",self.ws.url),
            mock.patch.object(deploy.patch,"OLD_SHA",self.expected),
            mock.patch.object(deploy.patch,"patch",side_effect=lambda b:
                              b if b.endswith(b"// ADVISORY ONLY") else b+b"// ADVISORY ONLY"),
            mock.patch.object(deploy,"socket",side_effect=lambda:self.ws),
            mock.patch.object(deploy,"check_sensor",return_value=None),
            mock.patch.object(deploy.shutil,"which",return_value=None),
        ]
        for p in self.patches:
            p.start();self.addCleanup(p.stop)

    def test_exact_card_backup_and_reversible_resource_update(self):
        stdout=io.StringIO()
        with contextlib.redirect_stdout(stdout):deploy.run()
        result=json.loads(stdout.getvalue())
        self.assertEqual(result["result"],"success")
        self.assertTrue(self.card.read_bytes().endswith(b"// ADVISORY ONLY"))
        self.assertTrue(self.ws.url.startswith(deploy.URL+"?v=archive-advisory-"))
        self.assertEqual(result["robot_commands"],0)
        self.assertFalse(result["floor_control_changed"])
        backup=self.base/result["backup"]
        self.assertEqual((backup/"viomi-room-map.js").read_bytes(),self.old)
        self.assertEqual((backup/"resource.json").stat().st_mode&0o777,0o600)
        rollback_output=io.StringIO()
        with contextlib.redirect_stdout(rollback_output):restore.run()
        rolled=json.loads(rollback_output.getvalue())
        self.assertEqual(rolled["result"],"rolled_back")
        self.assertEqual(self.card.read_bytes(),self.old)
        self.assertEqual(self.ws.url,deploy.OLD_URL)
        self.assertFalse(rolled["floor_control_changed"])

    def test_resource_mismatch_refuses_before_changing_card(self):
        self.ws.url="not_the_reviewed_resource"
        with self.assertRaisesRegex(RuntimeError,"Unique existing Viomi module"):
            deploy.run()
        self.assertEqual(self.card.read_bytes(),self.old)

    def test_resource_update_failure_automatically_restores_original(self):
        self.ws.fail_once=True
        with self.assertRaisesRegex(RuntimeError,"Simulated Lovelace"):
            deploy.run()
        self.assertEqual(self.card.read_bytes(),self.old)
        self.assertEqual(self.ws.url,deploy.OLD_URL)

    def test_user_change_after_install_blocks_rollback(self):
        with contextlib.redirect_stdout(io.StringIO()):deploy.run()
        self.card.write_bytes(self.card.read_bytes()+b"// USER EDIT")
        current=self.card.read_bytes()
        with self.assertRaisesRegex(RuntimeError,"changed after"):
            restore.run()
        self.assertEqual(self.card.read_bytes(),current)
        self.assertTrue(self.ws.url.startswith(deploy.URL+"?v=archive-advisory-"))

    def test_patch_refuses_foreign_card_and_detects_unsafe_formatter(self):
        # The installer tests use a synthetic safe patch for simulated bytes;
        # independently exercise the actual patch entrypoint here.
        with mock.patch.object(patch,"patch",side_effect=ORIGINAL_PATCH):
            with self.assertRaisesRegex(ValueError,"size"):
                patch.patch(b"foreign")
        original=patch.FORMATTER
        with mock.patch.object(patch,"FORMATTER",self.card):
            with self.assertRaisesRegex(ValueError,"Unreviewed|Formatter bundle"):
                patch.suffix()
        self.assertEqual(original.name,"archival-floor-advisory-ui.js")

    def test_patch_bundle_is_readonly_no_implicit_device_commands(self):
        s=patch.suffix().decode()
        self.assertIn("ViomiArchiveAdvisory",s)
        self.assertIn("ViomiRoomMap.prototype",s)
        self.assertIn("sensor.viomi_archiwalny_kandydat_mapy",s)
        for risk in (".callService(",".call_action(","set_map(","set_resetmap(",
                     "vacuum.start","input_text.set_value","innerHTML", "eval("):
            self.assertNotIn(risk,s)
        self.assertIn("ui.title.textContent",s)
        self.assertIn("ui.note.textContent",s)

if __name__=="__main__":
    unittest.main()

"""V3 dashboard layout regression against synthetic Home Assistant config."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import upgrade_viomi_layout_v3 as mod
from test_install_standard_markdown_dashboard import FakeWS,base


def installed_v2():
    cfg=base()
    cfg["views"].append(mod.v2.gallery_view("/lovelace/robot","lovelace"))
    cfg["views"].append(mod.v2.full_map_subview("parter","lovelace"))
    cfg["views"].append(mod.v2.full_map_subview("pietro","lovelace"))
    return cfg


class GalleryV3Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name)
        root=home/"viomi-map-manager"
        root.mkdir(mode=0o700)
        media=home/"media"
        media.mkdir()
        for filename in mod.v2.SAVED.values():
            (media/filename).write_bytes(
                b"\x89PNG\r\n\x1a\n"+b"test synthetic pixel bytes"*100)
        self.backups=root/"markdown-dashboard-backups"
        self.backups.mkdir(mode=0o700)
        for obj,key,value in (
            (mod.v2,"ROOT",root),
            (mod.v2,"LOCK",root/"viomi-maps-dashboard-upgrade.lock"),
            (mod.v2,"BACKUPS",self.backups),
            (mod,"BACKUPS",self.backups),
            (mod.v2,"MAP_DIR",media),
        ):
            patch=mock.patch.object(obj,key,value)
            patch.start()
            self.addCleanup(patch.stop)
        self.ws=FakeWS(models={"lovelace":installed_v2()})

    def test_panel_gallery_is_one_full_width_card(self):
        layout=mod.overview("lovelace","/lovelace/robot")
        self.assertEqual(layout["path"],"viomi-archiwum")
        self.assertEqual(layout["type"],"panel")
        self.assertEqual(len(layout["cards"]),1)
        stack=layout["cards"][0]
        self.assertEqual(stack["type"],"vertical-stack")
        self.assertEqual(stack["cards"][1]["type"],"grid")
        self.assertEqual(stack["cards"][1]["columns"],2)
        self.assertEqual(stack["cards"][1]["cards"],
                         [mod.v2.picture("parter","lovelace"),
                          mod.v2.picture("pietro","lovelace")])
        self.assertEqual(stack["cards"][2]["type"],"grid")
        self.assertEqual(stack["cards"][2]["cards"][1]["cards"][0],
                         mod.v2.original.CARD)
        # Big stale blue preview moved to source-only subview.
        self.assertNotIn('"image_entity"',json.dumps(layout))
        self.assertNotIn('"type": "button"',json.dumps(layout))
        source=mod.source_view("lovelace")
        self.assertEqual(source["path"],"viomi-mapa-biezaca")
        self.assertTrue(source["subview"])
        self.assertEqual(source["cards"][0]["cards"][1]["image_entity"],
                         mod.v2.LIVE)
        self.assertIn("image.salon_mi_robot_vacuum_mop_p_live_map",
                      source["cards"][0]["cards"][0]["content"])

    def test_v3_dry_run_changes_nothing(self):
        before=copy.deepcopy(self.ws.models)
        result=mod.apply(self.ws)
        self.assertEqual(result["result"],"dry_run")
        self.assertEqual(result["robot_commands"],0)
        self.assertEqual(self.ws.saves,[])
        self.assertEqual(self.ws.models,before)
        self.assertEqual(list(self.backups.iterdir()),[])

    def test_v3_update_only_overview_and_one_new_subview_then_rollback(self):
        original=copy.deepcopy(self.ws.models["lovelace"])
        result=mod.apply(self.ws,approved=True)
        self.assertEqual(result["result"],"installed")
        self.assertEqual(result["map_files_modified"],False)
        self.assertEqual(len(self.ws.saves),1)
        current=self.ws.models["lovelace"]
        self.assertEqual(current["views"][:2],original["views"][:2])
        self.assertEqual(current["views"][3],original["views"][3])
        self.assertEqual(current["views"][4],original["views"][4])
        self.assertEqual(current["views"][2],
                         mod.overview("lovelace","/lovelace/robot"))
        self.assertEqual(current["views"][5],mod.source_view("lovelace"))
        name=result["backup_filename"]
        backup=self.backups/name
        self.assertEqual(backup.stat().st_mode&0o777,0o600)
        record=json.loads(backup.read_bytes())
        self.assertEqual(record["before_sha256"],mod.v2.original.digest(original))
        self.assertEqual(record["after_sha256"],mod.v2.original.digest(current))
        self.assertEqual(mod.apply(self.ws,approved=True)["result"],
                         "already_installed")
        self.assertEqual(len(self.ws.saves),1)
        rollback=mod.rollback(self.ws,name)
        self.assertEqual(rollback["result"],"rolled_back")
        self.assertEqual(self.ws.models["lovelace"],original)
        self.assertEqual(len(self.ws.saves),2)

    def test_existing_personal_edits_are_never_overwritten(self):
        self.ws.models["lovelace"]["views"][2]["cards"].append({
            "type":"markdown","content":"Personal edits"})
        before=copy.deepcopy(self.ws.models)
        with self.assertRaisesRegex(ValueError,"modified"):
            mod.apply(self.ws,approved=True)
        self.assertEqual(self.ws.saves,[])
        self.assertEqual(self.ws.models,before)

    def test_conflicting_image_subview_is_refused(self):
        self.ws.models["lovelace"]["views"].append({
            "title":"My picture","path":"viomi-mapa-biezaca",
            "cards":[{"type":"markdown","content":"Custom"}]})
        with self.assertRaisesRegex(ValueError,"occupied"):
            mod.apply(self.ws,approved=True)
        self.assertEqual(self.ws.saves,[])

    def test_edited_floor_subview_blocks_changes(self):
        self.ws.models["lovelace"]["views"][3]["title"]="custom"
        with self.assertRaisesRegex(ValueError,"floor subview changed"):
            mod.apply(self.ws,approved=True)
        self.assertEqual(self.ws.saves,[])

    def test_after_install_other_dashboard_edits_block_rollback(self):
        result=mod.apply(self.ws,approved=True)
        self.ws.models["lovelace"]["views"][0]["title"]="Changed"
        current=copy.deepcopy(self.ws.models)
        with self.assertRaisesRegex(ValueError,"modified after V3"):
            mod.rollback(self.ws,result["backup_filename"])
        self.assertEqual(self.ws.models,current)

    def test_missing_source_png_blocks_before_backup_and_save(self):
        with mock.patch.object(mod.v2,"validate_media",
                               side_effect=ValueError("Bad PNG")):
            with self.assertRaisesRegex(ValueError,"Bad PNG"):
                mod.apply(self.ws,approved=True)
        self.assertEqual(self.ws.saves,[])
        self.assertEqual(list(self.backups.iterdir()),[])

    def test_isolated_python_real_import(self):
        script=Path(mod.__file__)
        result=subprocess.run([sys.executable,"-I",str(script),"--self-test"],
                              capture_output=True,text=True,timeout=15,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("PASS: verified, pinned V2",result.stdout)

    def test_isolated_python_rejects_tampered_v2(self):
        with tempfile.TemporaryDirectory(prefix="viomi-v3-import-") as work:
            folder=Path(work)
            for name in ("upgrade_viomi_layout_v3.py",
                         "upgrade_viomi_maps_dashboard.py",
                         "install_standard_markdown_dashboard.py"):
                shutil.copyfile(Path(mod.__file__).parent/name,folder/name)
            with (folder/"upgrade_viomi_maps_dashboard.py").open("ab") as stream:
                stream.write(b"\n# modified without approval\n")
            result=subprocess.run([
                sys.executable,"-I",str(folder/"upgrade_viomi_layout_v3.py"),
                "--self-test"],capture_output=True,text=True,timeout=15,
                check=False)
            self.assertNotEqual(result.returncode,0)
            self.assertIn("Pinned V2 companion SHA-256 mismatch",result.stderr)

    def test_no_vacuum_write_actions_anywhere(self):
        view=json.dumps(mod.overview("lovelace","/lovelace/robot"))
        picture=json.dumps(mod.source_view("lovelace"))
        for raw in (view,picture):
            for bad in ('"action": "perform-action"',
                        '"action": "call-service"','"service": "vacuum.',
                        '"type": "custom:', '"command_topic"'):
                self.assertNotIn(bad,raw)
        self.assertIn('"action": "navigate"',view)
        self.assertIn('"action": "none"',picture)

if __name__=="__main__":
    unittest.main()

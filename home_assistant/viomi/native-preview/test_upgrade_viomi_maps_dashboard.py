"""Offline regression for visual Viomi dashboard upgrade and exact rollback."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import install_standard_markdown_dashboard as old
import upgrade_viomi_maps_dashboard as mod
from test_install_standard_markdown_dashboard import FakeWS,base


class VerifiedCompanionWS(FakeWS):
    """Raise the verified companion's error type, as real HA would do.

    Python -I loads its trusted helper as an explicitly SHA-checked module,
    separate from the ordinary test fixture's module instance.
    """
    def call(self,kind,**kwargs):
        try:
            return super().call(kind,**kwargs)
        except old.RemoteError as error:
            raise mod.original.RemoteError(error.code) from None


def installed():
    config=base()
    config["views"].append(old.new_view())
    return config


class VisualGalleryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home=Path(temp.name)
        root=home/"viomi-map-manager"
        root.mkdir(mode=0o700)
        media=home/"media"
        media.mkdir()
        for filename in mod.SAVED.values():
            (media/filename).write_bytes(
                b"\x89PNG\r\n\x1a\n"+b"test synthetic pixel bytes"*100)
        self.root=root
        self.media=media
        self.ws=VerifiedCompanionWS(models={"lovelace":installed()})
        patches=[
            mock.patch.object(mod,"ROOT",root),
            mock.patch.object(mod,"LOCK",root/"viomi-maps-dashboard-upgrade.lock"),
            mock.patch.object(mod,"BACKUPS",root/"markdown-dashboard-backups"),
            mock.patch.object(mod,"MAP_DIR",media),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_gallery_is_native_real_images_and_never_issues_vacuum_actions(self):
        view=mod.gallery_view("/lovelace/robot","lovelace")
        self.assertEqual(view["path"],"viomi-archiwum")
        self.assertEqual(view["title"],"Viomi — mapy")
        self.assertEqual(view["cards"][1]["type"],"grid")
        self.assertEqual(view["cards"][1]["columns"],2)
        images=[]
        for stack in view["cards"][1]["cards"]:
            self.assertEqual(stack["type"],"vertical-stack")
            self.assertEqual(stack["cards"][-1]["type"],"picture")
            images.append(stack["cards"][-1]["image"])
        self.assertEqual(images,[
            mod.MAP_BASE+"saved-parter-named.png",
            mod.MAP_BASE+"saved-pietro-named.png",
        ])
        self.assertEqual(
            [x["cards"][-1]["tap_action"]["navigation_path"]
             for x in view["cards"][1]["cards"]],
            ["/lovelace/viomi-mapa-parter","/lovelace/viomi-mapa-pietro"])
        for floor in ("parter","pietro"):
            detail=mod.full_map_subview(floor,"lovelace")
            self.assertTrue(detail["subview"])
            self.assertEqual(detail["type"],"panel")
            self.assertEqual(detail["back_path"],"/lovelace/viomi-archiwum")
            self.assertEqual(detail["cards"][0]["cards"][1]["type"],"picture")
            self.assertEqual(detail["cards"][0]["cards"][1]["tap_action"]["action"],"none")
        self.assertEqual(view["cards"][4]["image_entity"],mod.LIVE)
        self.assertEqual(view["cards"][5],old.CARD)
        self.assertEqual(view["cards"][-1]["tap_action"]["action"],"navigate")
        self.assertEqual(view["cards"][-1]["tap_action"]["navigation_path"],"/lovelace/robot")

        def walk(data):
            if type(data) is dict:
                for key,value in data.items():
                    if key in ("tap_action","hold_action","double_tap_action"):
                        self.assertIn(value["action"],("none","navigate"))
                    if key in ("entity","image_entity"):
                        self.assertNotEqual(value,"vacuum.start")
                    walk(value)
            elif type(data) is list:
                for value in data:walk(value)
        walk(view)
        self.assertFalse(any("command_topic" in str(c) for c in view["cards"]))

    def test_dry_run_never_changes_dashboard_or_files(self):
        before=copy.deepcopy(self.ws.models)
        result=mod.upgrade(self.ws)
        self.assertEqual(result["result"],"dry_run")
        self.assertEqual(result["updated_view_path"],"viomi-archiwum")
        self.assertEqual(result["named_maps"],["parter","pietro"])
        self.assertEqual(self.ws.models,before)
        self.assertEqual(self.ws.saves,[])
        self.assertFalse(mod.BACKUPS.exists())

    def test_apply_backups_and_preserves_original_vacuum_view(self):
        before=copy.deepcopy(self.ws.models["lovelace"])
        result=mod.upgrade(self.ws,apply=True)
        self.assertEqual(result["result"],"installed")
        self.assertEqual(len(self.ws.saves),1)
        after=self.ws.models["lovelace"]
        self.assertEqual(after["views"][:2],before["views"][:2])
        self.assertEqual(after["views"][2],
                         mod.gallery_view("/lovelace/robot","lovelace"))
        self.assertEqual(after["views"][3],mod.full_map_subview("parter","lovelace"))
        self.assertEqual(after["views"][4],mod.full_map_subview("pietro","lovelace"))
        self.assertEqual(len(after["views"]),len(before["views"])+2)
        self.assertEqual(result["subviews_added"],2)
        file=mod.BACKUPS/result["backup_filename"]
        self.assertTrue(file.is_file())
        self.assertEqual(file.stat().st_mode&0o777,0o600)
        metadata=json.loads(file.read_bytes())
        self.assertEqual(metadata["before_sha256"],old.digest(before))
        self.assertEqual(metadata["after_sha256"],old.digest(after))
        self.assertEqual(mod.upgrade(self.ws,apply=True)["result"],"already_installed")
        self.assertEqual(len(self.ws.saves),1)
        result2=mod.rollback(self.ws,result["backup_filename"])
        self.assertEqual(result2["result"],"rolled_back")
        self.assertEqual(self.ws.models["lovelace"],before)
        self.assertEqual(len(self.ws.saves),2)

    def test_missing_map_png_fails_before_backup_and_update(self):
        (self.media/mod.SAVED["pietro"]).unlink()
        before=copy.deepcopy(self.ws.models)
        with self.assertRaisesRegex(ValueError,"PNG missing"):
            mod.upgrade(self.ws,apply=True)
        self.assertEqual(self.ws.models,before)
        self.assertEqual(self.ws.saves,[])
        self.assertFalse(mod.BACKUPS.exists())

    def test_do_not_overwrite_modified_archive_tab(self):
        self.ws.models["lovelace"]["views"][-1]["cards"].append({
            "type":"markdown","content":"User changed it"})
        before=copy.deepcopy(self.ws.models)
        with self.assertRaisesRegex(ValueError,"manually altered"):
            mod.upgrade(self.ws,apply=True)
        self.assertEqual(self.ws.models,before)
        self.assertEqual(self.ws.saves,[])

    def test_duplicate_or_conflicting_tab_fails(self):
        self.ws.models["lovelace"]["views"].append({
            "title":"Viomi — mapy","path":"other","cards":[]})
        with self.assertRaisesRegex(ValueError,"exactly one"):
            mod.upgrade(self.ws,apply=True)
        self.assertEqual(self.ws.saves,[])

    def test_existing_full_map_subview_path_never_overwritten(self):
        self.ws.models["lovelace"]["views"].append({
            "title":"Someones custom map","path":"viomi-mapa-parter",
            "cards":[{"type":"markdown","content":"Do not touch"}]})
        before=copy.deepcopy(self.ws.models)
        with self.assertRaisesRegex(ValueError,"occupied"):
            mod.upgrade(self.ws,apply=True)
        self.assertEqual(self.ws.models,before)
        self.assertEqual(self.ws.saves,[])

    def test_two_dashboards_require_explicit_choice(self):
        ws=VerifiedCompanionWS(models={"one":installed(),"two":installed()},aliases=False)
        with self.assertRaisesRegex(ValueError,"one original"):
            mod.upgrade(ws,apply=True)
        result=mod.upgrade(ws,dashboard="one",apply=False)
        self.assertEqual(result["dashboard"],"one")
        self.assertEqual(ws.saves,[])

    def test_rollback_refuses_concurrent_dashboard_changes(self):
        result=mod.upgrade(self.ws,apply=True)
        self.ws.models["lovelace"]["views"][1]["title"]="Someone edited this view"
        current=copy.deepcopy(self.ws.models["lovelace"])
        with self.assertRaisesRegex(ValueError,"changed after install"):
            mod.rollback(self.ws,result["backup_filename"])
        self.assertEqual(self.ws.models["lovelace"],current)

    def test_pre_save_concurrent_edit_refuses_without_backup(self):
        class Concurrent(VerifiedCompanionWS):
            def __init__(self):super().__init__(models={"lovelace":installed()})
            def call(self,kind,**kwargs):
                if kind=="lovelace/config":
                    self.reads=getattr(self,"reads",0)+1
                    if self.reads==2:
                        self.models["lovelace"]["views"][0]["title"]="Concurrent"
                return super().call(kind,**kwargs)
        ws=Concurrent()
        with self.assertRaisesRegex(ValueError,"changed while preparing"):
            mod.upgrade(ws,dashboard="lovelace",apply=True)
        self.assertEqual(ws.saves,[])
        self.assertFalse(mod.BACKUPS.exists())

    def test_navigation_only_if_original_path_is_safe(self):
        cfg=installed()
        self.assertEqual(mod.navigation(cfg,0,"lovelace"),"/lovelace/robot")
        cfg["views"][0]["path"]="admin?command=vacuum.start"
        self.assertIsNone(mod.navigation(cfg,0,"lovelace"))
        self.assertIsNone(mod.navigation(cfg,0,"unsafe/dashboard"))

    def test_unsafe_backup_name_rejected(self):
        for name in ("../secrets.yaml","invalid.json",
                     "viomi-markdown-1796713344-fffbef1bbade.json"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError,"Invalid backup name"):
                    mod.rollback(self.ws,name)


if __name__=="__main__":
    unittest.main()

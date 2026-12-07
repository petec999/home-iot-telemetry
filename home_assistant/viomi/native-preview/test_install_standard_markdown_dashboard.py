"""Synthetic tests for the owner-run, stdlib-only native HA dashboard installer."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import install_standard_markdown_dashboard as mod

HOME=Path(__file__).parent

def base():
    return {"title":"Viomi","views":[
        {"title":"Robot","path":"robot","cards":[
            {"type":"custom:viomi-room-map","entity":"vacuum.viomi_v8_local",
             "map_entity":"image.salon_mi_robot_vacuum_mop_p_live_map"},
        ]},
        {"title":"Other","path":"another","cards":[
            {"type":"markdown","content":"Other unrelated card"},
        ]},
    ]}

class FakeWS:
    def __init__(self,models=None,aliases=True):
        self.models=copy.deepcopy(models if models is not None else {"lovelace":base()})
        self.aliases=aliases
        self.saves=[]
        self.refuse=False
        self.tamper=False

    def call(self,kind,**args):
        if kind=="lovelace/dashboards/list":
            return [{"url_path":p,"title":"Fake dashboard","mode":"storage"}
                    for p in self.models]
        if kind=="get_panels":
            return {p:{"component_name":"lovelace","config":{"mode":"storage"}}
                    for p in self.models}
        path=args.get("url_path")
        if path is None and self.aliases and "lovelace" in self.models:
            path="lovelace"
        if path not in self.models:
            raise mod.RemoteError("config_not_found")
        if kind=="lovelace/config":
            if self.tamper:
                self.models[path]["views"][0]["title"]="CONCURRENT EDIT"
                self.tamper=False
            return copy.deepcopy(self.models[path])
        if kind=="lovelace/config/save":
            if self.refuse:
                raise mod.RemoteError("permission_denied")
            data=copy.deepcopy(args["config"])
            self.models[path]=data
            self.saves.append((path,data))
            return None
        raise AssertionError("Unexpected ws method: "+str(kind))


class InstallerTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)/"project"
        self.root.mkdir()
        self.backups=self.root/"markdown-dashboard-backups"
        p=mock.patch.object(mod,"BACKUP_DIR",self.backups)
        p.start()
        self.addCleanup(p.stop)

    def test_embedded_card_matches_the_reviewed_yaml_source(self):
        y=(HOME/"archival-floor-standard-markdown-card.yaml").read_text(
            encoding="utf-8")
        self.assertIn("\ncontent: |\n",y)
        content="\n".join((x[2:] if x.startswith("  ") else x)
                          for x in y.split("\ncontent: |\n",1)[1].split("\n"))
        self.assertEqual(mod.CARD["content"],content)
        self.assertEqual(mod.CARD["type"],"markdown")
        self.assertEqual(mod.CARD["title"],"Viomi — archiwalny status mapy")
        self.assertEqual(mod.CARD["entity_id"],[
            "sensor.viomi_archiwalny_kandydat_mapy",
            "input_text.viomi_floor_status","vacuum.viomi_v8_local"])
        for bad in ("callService","tap_action","hold_action","set_map(",
                    "mqtt.publish","shell_command","input_text.set_value"):
            self.assertNotIn(bad,mod.CARD["content"])

    def test_default_and_lovelace_alias_are_not_double_counted(self):
        ws=FakeWS()
        choice,index,config=mod.target(ws)
        self.assertEqual(choice,"lovelace")
        self.assertEqual(index,0)
        self.assertEqual(config,base())

    def test_explicit_default_dashboard_is_not_auto_discovered(self):
        ws=FakeWS(models={"lovelace":base(),
                          "second-dashboard":base()},aliases=True)
        choice,index,config=mod.target(ws,"default","robot")
        self.assertIsNone(choice)
        self.assertEqual(index,0)
        self.assertEqual(config,base())

    def test_dry_run_never_writes_or_backs_up(self):
        ws=FakeWS()
        output=mod.install(ws)
        self.assertEqual(output["result"],"dry_run")
        self.assertFalse(output["dashboard_change_applied"])
        self.assertEqual(ws.saves,[])
        self.assertFalse(self.backups.exists())

    def test_apply_adds_exactly_one_independent_view_and_rollback(self):
        ws=FakeWS()
        original=copy.deepcopy(ws.models["lovelace"])
        result=mod.install(ws,apply=True)
        self.assertEqual(result["result"],"installed")
        self.assertEqual(len(ws.saves),1)
        after=ws.models["lovelace"]
        self.assertEqual(after["views"][:2],original["views"])
        self.assertEqual(after["views"][-1],mod.new_view())
        self.assertEqual(after["views"][-1]["path"],"viomi-archiwum")
        self.assertFalse(mod.references_vacuum({"type":"markdown",
            "content":"vacuum.viomi_v8_local"}))
        self.assertTrue(self.backups.is_dir())
        record=self.backups/result["backup_filename"]
        self.assertTrue(record.is_file())
        self.assertEqual(record.stat().st_mode&0o777,0o600)
        # Re-run must be idempotent and avoid any dashboard save.
        again=mod.install(ws,apply=True)
        self.assertEqual(again["result"],"already_installed")
        self.assertEqual(len(ws.saves),1)
        rolled=mod.rollback(ws,result["backup_filename"])
        self.assertEqual(rolled["result"],"rolled_back")
        self.assertEqual(ws.models["lovelace"],original)
        self.assertEqual(len(ws.saves),2)

    def test_unrelated_dashboard_edits_block_rollback(self):
        ws=FakeWS()
        result=mod.install(ws,apply=True)
        ws.models["lovelace"]["views"][1]["title"]="Someone edited another card"
        current=copy.deepcopy(ws.models["lovelace"])
        with self.assertRaisesRegex(ValueError,"changed since install"):
            mod.rollback(ws,result["backup_filename"])
        self.assertEqual(ws.models["lovelace"],current)

    def test_dashboard_conflict_never_overwrites_occupied_view(self):
        ws=FakeWS()
        ws.models["lovelace"]["views"].append({
            "path":mod.CARD_ID,"title":"Other dashboard tab","cards":[]})
        with self.assertRaisesRegex(ValueError,"already occupied"):
            mod.install(ws,apply=True)
        self.assertEqual(ws.saves,[])

    def test_ambiguous_dashboard_or_view_refused(self):
        ws=FakeWS(models={"dashboard-one":base(),
                          "dashboard-two":base()},aliases=False)
        with self.assertRaisesRegex(ValueError,"exactly one"):
            mod.install(ws,apply=True)
        self.assertEqual(ws.saves,[])
        result=mod.install(ws,choice="dashboard-one")
        self.assertEqual(result["dashboard"],"dashboard-one")
        # A dashboard with two different robot views requires --view too.
        ws2=FakeWS(models={"robot-dashboard":base()},aliases=False)
        another={"title":"Another Viomi view","path":"alternative",
                 "cards":[{"type":"tile","entity":mod.VACUUM}]}
        ws2.models["robot-dashboard"]["views"].append(another)
        with self.assertRaisesRegex(ValueError,"exactly one"):
            mod.install(ws2,choice="robot-dashboard")
        result=mod.install(ws2,choice="robot-dashboard",view="robot")
        self.assertEqual(result["detected_view_title"],"Robot")

    def test_yaml_strategy_is_refused(self):
        ws=FakeWS(models={"viomi-view":{"strategy":{"type":"original-states"},
                                        "views":[]}},aliases=False)
        with self.assertRaisesRegex(ValueError,"exactly one"):
            mod.install(ws,apply=True)
        self.assertEqual(ws.saves,[])

    def test_concurrent_dashboard_change_aborts_before_backup_and_save(self):
        ws=FakeWS()
        ws.tamper=True
        # Tamper on first fetch might change source before selection;
        # use a subclass changing it only on second (pre-save) fetch.
        class Concurrent(FakeWS):
            def __init__(self):super().__init__()
            def call(self,kind,**kwargs):
                if kind=="lovelace/config":
                    self.reads=getattr(self,"reads",0)+1
                    if self.reads==3:
                        self.models["lovelace"]["views"][0]["title"]="CONCURRENT"
                return super().call(kind,**kwargs)
        ws=Concurrent()
        with self.assertRaisesRegex(ValueError,"changed since inspection"):
            mod.install(ws,apply=True)
        self.assertEqual(ws.saves,[])
        self.assertFalse(self.backups.exists())

    def test_failed_write_never_adds_new_view(self):
        ws=FakeWS()
        before=copy.deepcopy(ws.models)
        ws.refuse=True
        with self.assertRaises(mod.RemoteError):
            mod.install(ws,apply=True)
        self.assertEqual(ws.models,before)
        self.assertEqual(ws.saves,[])

    def test_invalid_backup_file_identifier_rejected(self):
        ws=FakeWS()
        with self.assertRaisesRegex(ValueError,"Invalid backup"):
            mod.rollback(ws,"../../config/.storage/lovelace")
        with self.assertRaisesRegex(ValueError,"Invalid backup"):
            mod.rollback(ws,"viomi-markdown-BAD.json")

if __name__=="__main__":
    unittest.main()

"""Offline tests: one isolated Viomi sidebar proposal; never change existing cards."""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parent))
import plan_viomi_sidebar as p


class MenuPlanTests(unittest.TestCase):
    def setUp(self):
        self.data={
            "resource_urls":[
                "/local/viomi/viomi-room-map.js?v=live-track-v4-abcdef",
                p.EDITOR_RESOURCE
            ],
            "dashboards":[
                {"path":"lovelace","title":"Przegląd","sidebar":True},
                {"path":"energy-summary","title":"Energia","sidebar":True}],
            "source_views":{
                "archive":{"dashboard":"lovelace","view":"viomi-archiwum"},
                "cleaning":{"dashboard":"lovelace","view":"odkurzacz"}},
            "dashboard_views":{"lovelace":["viomi-archiwum","odkurzacz"],
                               "energy-summary":["energia"]},
            "robot_floor_unverified":True
        }

    def test_creates_only_new_sidebar_proposal(self):
        before=copy.deepcopy(self.data)
        output=p.plan(self.data)
        self.assertEqual(self.data,before)
        self.assertEqual(output["status"],"proposal_only")
        self.assertTrue(output["show_in_sidebar"])
        self.assertFalse(output["would_modify_existing_cards"])
        self.assertEqual(output["robot_commands"],0)
        self.assertFalse(output["map_files_modified"])
        proposed=output["dashboard"]
        self.assertEqual(proposed["url_path"],"viomi-v8")
        self.assertEqual(proposed["mode"],"storage")
        self.assertEqual(proposed["icon"],"mdi:robot-vacuum")
        views=proposed["config"]["views"]
        self.assertEqual([v["path"] for v in views],["mapy","edytor","sprzatanie"])
        self.assertEqual(views[1]["cards"],[{"type":"custom:viomi-visual-editor"}])
        cards=views[0]["cards"][0]["cards"]
        self.assertEqual(cards[1]["cards"][0]["type"],"picture")
        self.assertEqual(cards[1]["cards"][0]["tap_action"]["action"],"none")
        self.assertEqual(cards[2]["tap_action"]["navigation_path"],"/lovelace/viomi-archiwum")
        cleaning=views[2]["cards"][0]["cards"]
        self.assertEqual(cleaning[2]["tap_action"]["navigation_path"],"/lovelace/odkurzacz")

    def test_missing_source_links_are_not_invented(self):
        self.data["source_views"]={"archive":None,"cleaning":None}
        out=p.plan(self.data)
        self.assertEqual(out["source_navigation_available"],[False,False])
        cards=out["dashboard"]["config"]["views"]
        self.assertEqual(len(cards[0]["cards"][0]["cards"]),2)
        self.assertEqual(len(cards[2]["cards"][0]["cards"]),2)

    def test_refuses_duplicate_sidebar_or_existing_dashboard(self):
        self.data["dashboards"].append(
            {"path":"viomi-archiwum","title":"Viomi — archiwum","sidebar":True})
        with self.assertRaisesRegex(ValueError,"Viomi sidebar"):
            p.plan(self.data)
        self.data["dashboards"].pop()
        self.data["dashboards"].append(
            {"path":"viomi-v8","title":"Inny pulpit","sidebar":False})
        with self.assertRaisesRegex(ValueError,"already exists"):
            p.plan(self.data)

    def test_rejects_stale_or_duplicate_resource(self):
        self.data["resource_urls"][-1]=p.RESOURCE_BASE+"?v=visual-editor-oldsha"
        with self.assertRaisesRegex(ValueError,"version"):
            p.plan(self.data)
        self.data["resource_urls"][-1]=p.EDITOR_RESOURCE
        self.data["resource_urls"].append(p.EDITOR_RESOURCE)
        with self.assertRaisesRegex(ValueError,"duplicated"):
            p.plan(self.data)

    def test_unverified_source_dashboard_or_slug_rejected(self):
        self.data["source_views"]["cleaning"]["dashboard"]="guessed"
        with self.assertRaisesRegex(ValueError,"source view"):
            p.plan(self.data)
        self.data["source_views"]["cleaning"]={"dashboard":"lovelace","view":"../api"}
        with self.assertRaisesRegex(ValueError,"source view"):
            p.plan(self.data)
        self.data["source_views"]["cleaning"]=None
        self.data["dashboards"].append(
            {"path":"lovelace","title":"Duplikat","sidebar":False})
        with self.assertRaisesRegex(ValueError,"Duplicate dashboard"):
            p.plan(self.data)

    def test_refuses_unconfirmed_view_path_even_if_slug_is_well_formed(self):
        self.data["source_views"]["cleaning"]["view"]="odkurzacz-nieistniejacy"
        with self.assertRaisesRegex(ValueError,"source view"):
            p.plan(self.data)

    def test_floor_review_change_forces_manual_review(self):
        self.data["robot_floor_unverified"]=False
        with self.assertRaisesRegex(ValueError,"Navigation proof changed"):
            p.plan(self.data)

    def test_all_new_cards_are_display_or_navigation_only(self):
        plan=p.plan(self.data)
        import json
        ui=json.dumps(plan["dashboard"],sort_keys=True,ensure_ascii=False)
        for keyword in (
            "perform-action","call-service","vacuum.start",
            "vacuum.send_command","shell_command","input_text.set_value",
            "map_restore","mqtt.publish","custom:viomi-room-map"
        ):
            self.assertNotIn(keyword,ui)
        self.assertIn("image.salon_mi_robot_vacuum_mop_p_live_map",ui)
        self.assertIn("saved-pietro-named.png",ui)
        self.assertIn("To kopie parteru i piętra",ui)
        self.assertNotIn('"navigation_actions_allowed": true',ui)

    def test_no_runtime_integration_or_filesystem_writes(self):
        source=Path(p.__file__).read_text()
        for forbidden in ("import socket","import requests","import urllib",
                          "ws.call(","os.system(","subprocess.","open(",
                          "lovelace/config/save","lovelace/dashboards/create"):
            self.assertNotIn(forbidden,source)


if __name__=="__main__":
    unittest.main()

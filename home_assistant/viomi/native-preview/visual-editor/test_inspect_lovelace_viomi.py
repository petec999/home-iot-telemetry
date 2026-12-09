"""Read-only Viomi Lovelace inspector regression; no real Home Assistant network."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

class FakeRemoteError(Exception):
    pass

helper=types.ModuleType("install_standard_markdown_dashboard")
helper.HASocket=object
helper.RemoteError=FakeRemoteError
HERE=Path(__file__).parent
with patch.dict(sys.modules,{"install_standard_markdown_dashboard":helper}):
    spec=importlib.util.spec_from_file_location(
        "viomi_lovelace_inspector",HERE/"inspect_lovelace_viomi.py")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

class FakeWs:
    def __init__(self):
        self.calls=[]
        self.data={
            "lovelace/dashboards/list":[
                {"url_path":"lovelace","mode":"storage","show_in_sidebar":True},
                {"url_path":"private-panel","mode":"storage","show_in_sidebar":False}],
            "get_panels":{
                "lovelace":{"component_name":"lovelace","show_in_sidebar":True},
                "private-panel":{"component_name":"lovelace","show_in_sidebar":False}},
            "lovelace/resources":[
                {"url":"/local/viomi/viomi-visual-editor.js?v=old-version","type":"module"},
                {"url":"/local/viomi/viomi-room-map.js?v=live-track-v4-abcdef","type":"module"}],
        }
        self.config={
            None:{"views":[{"path":"viomi-archiwum","cards":[{"type":"markdown",
                    "content":"SUPER SECRET ROOM LAYOUT"}]},
                    {"path":"viomi-edytor","cards":[{"type":"custom:viomi-visual-editor",
                    "label":"PRIVATE HOME OWNER LABEL"}]}]},
            "lovelace":{"views":[{"path":"viomi-archiwum","cards":[{"type":"markdown",
                    "content":"SUPER SECRET ROOM LAYOUT"}]},
                    {"path":"viomi-edytor","cards":[{"type":"custom:viomi-visual-editor",
                    "label":"PRIVATE HOME OWNER LABEL"}]}]},
            "private-panel":{"views":[{"path":"other","cards":[{"type":"entities",
                    "entity":"sensor.private_temperature"}]}]}
        }
    def call(self,kind,**args):
        self.calls.append((kind,args))
        if kind=="lovelace/config":
            return self.config[args.get("url_path")]
        return self.data[kind]

class InspectorTests(unittest.TestCase):
    def test_inventory_read_only_and_redacted(self):
        ws=FakeWs()
        result=mod.inspect(ws)
        self.assertTrue(result["read_only"])
        self.assertEqual(result["robot_commands"],0)
        self.assertEqual(result["dashboard_writes"],0)
        self.assertEqual(result["resources"]["editor"]["version"],"v=old-version")
        self.assertEqual(result["viomi_dashboard_count"],1)
        self.assertEqual(result["dashboards"][0]["dashboard"],"lovelace")
        self.assertTrue(result["dashboards"][0]["sidebar"])
        self.assertTrue(any(x["contains_editor_card"] for x in result["dashboards"][0]["viomi_views"]))
        self.assertNotIn("SECRET",str(result))
        self.assertNotIn("PRIVATE HOME OWNER LABEL",str(result))
        self.assertTrue(all(kind in {"lovelace/dashboards/list","get_panels","lovelace/resources","lovelace/config"}
                            for kind,_ in ws.calls))
    def test_missing_optional_metadata_still_safe(self):
        ws=FakeWs()
        ws.data["lovelace/dashboards/list"]=[]
        ws.data["get_panels"]={}
        result=mod.inspect(ws)
        self.assertTrue(result["read_only"])
        self.assertTrue(result["viomi_dashboard_count"]>=1)
    def test_unknown_resource_type_and_duplicate(self):
        ws=FakeWs()
        ws.data["lovelace/resources"].append(
            {"url":"/local/viomi/viomi-visual-editor.js?v=extra","type":"module"})
        result=mod.inspect(ws)
        self.assertEqual(result["resources"]["editor"]["count"],2)
        self.assertFalse(result["resources"]["editor"]["module"])
    def test_no_write_actions_encoded(self):
        text=(HERE/"inspect_lovelace_viomi.py").read_text()
        for forbidden in ('ws.call("lovelace/config/save"',
                          'ws.call("lovelace/dashboards/create"',
                          'ws.call("lovelace/resources/update"',
                          'vacuum.start','shell_command',
                          'ha core restart'):
            self.assertNotIn(forbidden,text)

if __name__=="__main__":
    unittest.main()

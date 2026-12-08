"""Synthetic tests for registering a new standalone, read-only Viomi Lovelace resource."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

HERE=Path(__file__).parent
spec=importlib.util.spec_from_file_location("viomi_register_visual_editor",HERE/"register_visual_editor_resource.py")
reg=importlib.util.module_from_spec(spec)
spec.loader.exec_module(reg)


class FakeWS:
    def __init__(self):
        self.items=[]
        self.calls=[]
    def call(self,op,**kwargs):
        self.calls.append((op,kwargs))
        if op=="lovelace/resources": return [dict(x) for x in self.items]
        if op=="lovelace/resources/create":
            self.items.append({"id":"resource-1","url":kwargs["url"],"type":kwargs["res_type"]})
            return None
        if op=="lovelace/resources/delete":
            self.items=[x for x in self.items if x["id"]!=kwargs["resource_id"]]
            return None
        raise AssertionError("Unexpected WebSocket action "+op)


class ResourceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        jsdir=root/"www"/"viomi"
        jsdir.mkdir(parents=True)
        self.file=jsdir/"viomi-visual-editor.js"
        self.file.write_bytes(b"/* harmless JS fixture */")
        media=root/"media"
        media.mkdir()
        self.gallery=media/"saved-map-gallery-v1.json"
        manifest={"format":"viomi-saved-map-gallery-v1","snapshot_only":True,
                  "navigation_actions_allowed":False,"robot_current_floor_verified":False,
                  "floors":{"parter":{},"pietro":{}}}
        self.gallery.write_text(json.dumps(manifest),encoding="utf-8")
        self.images=[media/"saved-parter-named.png",media/"saved-pietro-named.png"]
        for image in self.images:image.write_bytes(b"PNG fixture")
        self.priv=root/"config"
        self.priv.mkdir()
        overrides={
            "FILE":self.file,"SHA":hashlib.sha256(self.file.read_bytes()).hexdigest(),
            "URL":"/local/viomi/viomi-visual-editor.js?v=fixture",
            "ROOT":self.priv,"RECEIPT":self.priv/"visual-editor-resource-v1.json",
            "GALLERY":self.gallery,"IMAGES":tuple(self.images),
        }
        self.patch=mock.patch.multiple(reg,**overrides)
        self.patch.start();self.addCleanup(self.patch.stop)
        self.ws=FakeWS()

    def test_dry_run_does_not_change_file_resource_or_receipt(self):
        result=reg.run(self.ws)
        self.assertEqual(result["result"],"dry_run")
        self.assertFalse(reg.RECEIPT.exists())
        self.assertEqual(self.ws.items,[])
        self.assertEqual([x[0] for x in self.ws.calls],["lovelace/resources"])

    def test_new_registration_exact_and_rollback(self):
        out=reg.run(self.ws,True)
        self.assertEqual(out["result"],"registered")
        self.assertTrue(reg.RECEIPT.is_file())
        self.assertEqual(reg.RECEIPT.stat().st_mode & 0o777,0o600)
        self.assertEqual(len(self.ws.items),1)
        again=reg.run(self.ws,True)
        self.assertEqual(again["result"],"already_registered")
        undone=reg.rollback(self.ws)
        self.assertEqual(undone["result"],"resource_rolled_back")
        self.assertEqual(self.ws.items,[])
        self.assertTrue(reg.FILE.exists())
        self.assertFalse(reg.RECEIPT.exists())

    def test_refuses_modified_js_unknown_resource_and_wrong_index(self):
        self.file.write_bytes(b"tampered code")
        with self.assertRaisesRegex(ValueError,"JS differs"):
            reg.run(self.ws,True)
        self.file.write_bytes(b"/* harmless JS fixture */")
        self.ws.items.append({"id":"other","url":reg.RESOURCE+"?v=modified","type":"module"})
        with self.assertRaisesRegex(ValueError,"differs"):
            reg.run(self.ws,True)
        self.ws.items.clear()
        d=json.loads(self.gallery.read_text())
        d["navigation_actions_allowed"]=True
        self.gallery.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,"gallery"):
            reg.run(self.ws,True)

    def test_rollback_refuses_changed_identity(self):
        reg.run(self.ws,True)
        self.ws.items[0]["url"]+="tampered"
        with self.assertRaises(ValueError):
            reg.rollback(self.ws)
        self.assertTrue(reg.RECEIPT.exists())

    def test_unsafe_symlinks_rejected(self):
        self.file.unlink()
        self.file.symlink_to(self.gallery)
        with self.assertRaises(ValueError):
            reg.run(self.ws)

    def test_no_device_or_floor_actions(self):
        s=(HERE/"register_visual_editor_resource.py").read_text()
        for bad in ("vacuum.start","input_text.set_value","set_map(",
                    "ha core restart","lovelace/config/save","shell_command"):
            self.assertNotIn(bad,s)


if __name__=="__main__":
    unittest.main()

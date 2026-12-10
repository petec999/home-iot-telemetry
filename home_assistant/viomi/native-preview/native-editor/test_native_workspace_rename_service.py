#!/usr/bin/env python3
"""Real synthetic archive integration test, with no household data."""
import json
import os
from pathlib import Path
import tempfile
import unittest

import native_workspace_rename_service as service
from test_native_workspace_rename_intent import WorkspaceIntentTests
from test_native_area_codec import load_pinned

class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def setup_files(self,root):
        doc,archive,png,pins,_,_=WorkspaceIntentTests().fixture()
        config=root/"config";media=root/"media"
        base=config/"viomi-map-manager";floor=base/"floor-control"
        floor.mkdir(parents=True);media.mkdir()
        a=floor/"parter.zip";p=media/"saved-parter-native-workspace-v1.png"
        a.write_bytes(archive);p.write_bytes(png)
        s=base/"native-rename-source-pins-v1.json"
        s.write_text(json.dumps({"format":service.PINS_FORMAT,"sources":{
            "parter":{"archive_sha256":pins["expected_archive_sha256"],
                      "workspace_png_sha256":pins["expected_workspace_sha256"]},
            "pietro":{"archive_sha256":"a"*64,"workspace_png_sha256":"b"*64}}}))
        s.chmod(0o600)
        return doc,s,a,p,dict(config_dir=str(config),media_dir=str(media))

    def test_validate_only_and_private_result(self):
        with tempfile.TemporaryDirectory() as d:
            doc,pins,a,p,kw=self.setup_files(Path(d))
            before=[x.read_bytes() for x in (pins,a,p)]
            for mirror in (False,True):
                r=service.safe_validate(json.dumps({**doc,"update_exact_plan_name_mirrors":mirror}),self.mrpt,**kw)
                self.assertEqual(r["exact_plan_name_mirrors_previewed"],int(mirror))
                self.assertTrue(r["hypothetical_native_delta_verified"])
                self.assertFalse(r["firmware_map_write_authorized"])
                self.assertFalse(r["navigation_authorized"])
                self.assertFalse(r["persistence_verified"])
                self.assertNotIn(doc["requested_name"],repr(r))
                self.assertNotIn(doc["archive_sha256"],repr(r))
            self.assertEqual(before,[x.read_bytes() for x in (pins,a,p)])

    def test_refuse_arbitrary_paths_pins_and_source_changes(self):
        with tempfile.TemporaryDirectory() as d:
            doc,pins,a,p,kw=self.setup_files(Path(d))
            def run(x):return service.safe_validate(json.dumps(x),self.mrpt,**kw)
            for change in ({"archive_label":"../parter"},{"path":str(a)},
                           {"archive_sha256":"0"*64},{"workspace_png_sha256":"0"*64},
                           {"firmware_map_write_authorized":True},{"room_ordinal":True}):
                self.assertIsNone(run({**doc,**change}))
            pins.chmod(0o644)
            self.assertIsNone(run(doc))
            pins.chmod(0o600)
            saved=a.read_bytes();a.write_bytes(saved+b"x")
            self.assertIsNone(run(doc))
            a.write_bytes(saved)
            original=p.with_suffix(".original")
            p.rename(original);p.symlink_to(original)
            self.assertIsNone(run(doc))
            p.unlink();original.rename(p)
            self.assertIsNotNone(run(doc))

if __name__=="__main__":
    unittest.main()

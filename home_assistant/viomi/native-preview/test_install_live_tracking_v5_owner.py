"""Offline regression for the owner-operated fail-closed V4 -> V5 transition."""
from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("viomi_owner_v5_test", HERE / "install_live_tracking_v5_owner.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class FakeV4Helper:
    MAX_BACKUP = 500000

    def __init__(self, path, original):
        self.ROOT = path / "private"
        self.ROOT.mkdir(mode=0o700)
        self.JS = path / "viomi-room-map.js"
        self.JS.write_bytes(original)
        self.failed_update = False

    def read_js(self):
        return self.JS.read_bytes()

    def mode(self):
        return 0o644

    def atomic_write(self, path, content, permissions):
        path.write_bytes(content)
        os.chmod(path, permissions)

    def verify_js(self, content):
        if not content.endswith(b"// VIOMI_LIVE_CLEANING_VIEW_V5\n"):
            raise ValueError("not V5")

    def resource(self, ws):
        return {"id": "safe-resource-id", "type": "module", "url": ws["url"]}

    def update_resource(self, ws, item, url):
        if self.failed_update:
            self.failed_update = False
            raise OSError("Fake HA resource update failure")
        ws["url"] = url


class FakePatch:
    MARKER = "// VIOMI_LIVE_CLEANING_VIEW_V5"
    OLD_MARKER = "// VIOMI_LIVE_CLEANING_VIEW_V4"

    def patch(self, source):
        old = self.OLD_MARKER.encode()
        if source.count(old) != 1:
            raise ValueError("Unexpected input")
        return source.replace(old, self.MARKER.encode())


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.original = b"// safe-viewer-prefix\n" + b"X" * 140 + b"\n// VIOMI_LIVE_CLEANING_VIEW_V4\n"
        self.helper = FakeV4Helper(self.root, self.original)
        self.patch = FakePatch()
        self.ws = {"url": installer.RESOURCE + "?v=live-track-v4-" +
                   hashlib.sha256(self.original).hexdigest()[:16]}
        old_sha = hashlib.sha256(self.original).hexdigest()
        self.old = mock.patch.object(installer, "OLD_SHA", old_sha)
        self.url = mock.patch.object(installer, "OLD_URL", self.ws["url"])
        self.old.start()
        self.url.start()
        self.addCleanup(self.old.stop)
        self.addCleanup(self.url.stop)

    def test_dry_run_changes_nothing(self):
        result = installer.apply(self.helper, self.patch, self.ws)
        self.assertEqual(result["result"], "dry_run")
        self.assertEqual(self.helper.read_js(), self.original)
        self.assertFalse(list(self.helper.ROOT.iterdir()))
        self.assertTrue(result["target_resource"].startswith(
            installer.RESOURCE + "?v=live-track-v5-"))

    def test_apply_and_exact_rollback(self):
        installed = installer.apply(self.helper, self.patch, self.ws, yes=True)
        self.assertEqual(installed["result"], "installed")
        self.assertEqual(self.ws["url"], installed["target_resource"])
        self.assertNotEqual(self.helper.read_js(), self.original)
        folder = self.helper.ROOT / installed["backup_name"]
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        for f in folder.iterdir():
            self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        reverted = installer.rollback(self.helper, self.ws, installed["backup_name"])
        self.assertEqual(reverted["result"], "rolled_back")
        self.assertEqual(self.helper.read_js(), self.original)
        self.assertEqual(self.ws["url"], installer.OLD_URL)

    def test_wrong_version_and_unknown_asset_rejected(self):
        self.ws["url"] += "-tampered"
        with self.assertRaisesRegex(ValueError, "resource"):
            installer.apply(self.helper, self.patch, self.ws, yes=True)
        self.ws["url"] = installer.OLD_URL
        self.helper.JS.write_bytes(self.original + b"\nunknown")
        with self.assertRaisesRegex(ValueError, "SHA"):
            installer.apply(self.helper, self.patch, self.ws, yes=True)
        self.assertEqual(len(list(self.helper.ROOT.iterdir())), 0)

    def test_partial_lovelace_failure_restores_original(self):
        self.helper.failed_update = True
        with self.assertRaises(OSError):
            installer.apply(self.helper, self.patch, self.ws, yes=True)
        self.assertEqual(self.helper.read_js(), self.original)
        self.assertEqual(self.ws["url"], installer.OLD_URL)
        self.assertEqual(len(list(self.helper.ROOT.iterdir())), 1)

    def test_rollback_refuses_concurrent_edits(self):
        installed = installer.apply(self.helper, self.patch, self.ws, yes=True)
        self.helper.JS.write_bytes(self.helper.read_js() + b"tampered")
        with self.assertRaisesRegex(ValueError, "changed"):
            installer.rollback(self.helper, self.ws, installed["backup_name"])
        self.assertEqual(self.ws["url"], installed["target_resource"])

    def test_rollback_refuses_changed_resource(self):
        installed = installer.apply(self.helper, self.patch, self.ws, yes=True)
        self.ws["url"] += "-other"
        with self.assertRaisesRegex(ValueError, "changed"):
            installer.rollback(self.helper, self.ws, installed["backup_name"])

    def test_no_unsafe_calls_in_owner_installer(self):
        source = (HERE / "install_live_tracking_v5_owner.py").read_text()
        for dangerous in ("vacuum.start", "vacuum.return_to_base",
                          "set_map(", "input_text.set_value", "ha core restart"):
            self.assertNotIn(dangerous, source)


if __name__ == "__main__":
    unittest.main()

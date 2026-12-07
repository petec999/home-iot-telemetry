"""Tests for the legacy HaierPi entrypoint; actual merge tests live separately.

All network calls are mocked. No Home Assistant dashboard is modified.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "home_assistant" / "add-haierpi-views.py"


class FakeResponse:
    def __init__(self, source):
        self.source = source

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.source


class CompatibilityLauncherTests(unittest.TestCase):
    def test_import_never_accesses_network(self):
        spec = importlib.util.spec_from_file_location("haierpi_legacy_launcher", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        with patch("urllib.request.urlopen", side_effect=AssertionError("network on import")):
            spec.loader.exec_module(module)
        self.assertIn("merge-haierpi-panel.py", module.URL)
        self.assertTrue(module.URL.startswith("https://raw.githubusercontent.com/"))

    def test_direct_invocation_fetches_and_executes_new_installer(self):
        # The sentinel proves that downloaded source was actually executed;
        # it cannot touch a real HA instance.
        source = b"raise RuntimeError('mock installer executed')"
        with patch("urllib.request.urlopen", return_value=FakeResponse(source)) as fetch:
            with self.assertRaisesRegex(RuntimeError, "mock installer executed"):
                runpy.run_path(str(SCRIPT), run_name="__main__")
        fetch.assert_called_once()
        args, kwargs = fetch.call_args
        self.assertIn("merge-haierpi-panel.py", args[0])
        self.assertEqual(kwargs.get("timeout"), 25)

    def test_download_failure_propagates_safely(self):
        with patch("urllib.request.urlopen", side_effect=OSError("download failed")) as fetch:
            with self.assertRaisesRegex(OSError, "download failed"):
                runpy.run_path(str(SCRIPT), run_name="__main__")
        fetch.assert_called_once()


if __name__ == "__main__":
    unittest.main()

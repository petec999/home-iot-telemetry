"""Synthetic tests: no live HA, device, filesystem writes beyond fixtures."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import full_clean_native_preflight as check


class BridgeMarkerTests(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        self.status = dict(a="pietro", v=2, t=self.now-2, b=0, p=0, r=1,
                           h="a"*64, k="synthetic001")
        self.data = dict(now=self.now, reported=self.now-3, state="idle",
                         firmware="3.5.3_0017", charging="off", has_map="on",
                         battery=88, error=0)
        self.device = Mock()
        self.device.ha.side_effect = lambda *a: {
            **self.data, "bridge": json.dumps(self.status, separators=(",", ":"))}
        p = patch.object(check.time, "time", return_value=self.now)
        p.start()
        self.addCleanup(p.stop)

    def test_native_marker_with_review_retained_and_no_image(self):
        self.assertEqual(check.bridge_marker(self.device, "pietro"),
                         ("pietro", 1, "a"*64, "synthetic001"))
        self.device.ha.assert_called_once_with("/template", {"template": check.TEMPLATE})
        self.assertNotIn("image.", check.TEMPLATE)

    def test_stale_pending_busy_other_floor_or_unknown_review_refused(self):
        for key, value in [("t", self.now-21), ("t", self.now+3), ("p", 1),
                           ("b", 1), ("a", "parter"), ("r", 2), ("v", 1),
                           ("h", ""), ("k", ""), ("p", False)]:
            with self.subTest(key=key, value=value):
                old = self.status[key]
                self.status[key] = value
                with self.assertRaises(ValueError):
                    check.bridge_marker(self.device, "pietro")
                self.status[key] = old

    def test_error_low_battery_stale_motion_or_missing_map_refused(self):
        for key, value in [("reported", self.now-151), ("state", "cleaning"),
                           ("battery", 49), ("battery", 101), ("error", 2103),
                           ("charging", "on"), ("has_map", "off"),
                           ("firmware", "other")]:
            with self.subTest(key=key, value=value):
                old = self.data[key]
                self.data[key] = value
                with self.assertRaises(ValueError):
                    check.bridge_marker(self.device, "pietro")
                self.data[key] = old

    def test_ground_requires_docked_and_charging(self):
        self.status["a"] = "parter"
        with self.assertRaises(ValueError):
            check.bridge_marker(self.device, "parter")
        self.data.update(state="docked", charging="on")
        self.assertEqual(check.bridge_marker(self.device, "parter")[0], "parter")


class CompletedNativeEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.life = Mock()
        self.life.journal.LABELS = {"parter", "pietro"}
        self.j = Mock()
        self.j.root = Path(self.temp.name)
        self.checked = {"plan": {"id": "fixture", "target_label": "pietro"},
                        "plan_sha256": "digest", "target": {"one": b"target"}}
        self.j.verify.return_value = self.checked
        self.receipts = {
            "origin": {"boot": "old"},
            "isolated": {"boot": "isolated"},
            "boot-intent": {"boot": "isolated", "issued_at": 42},
            "completed": {"boot": "new", "target_verified": True},
        }
        self.life.receipt.side_effect = lambda j, c, k: self.receipts[k]
        self.device = Mock()
        self.probe = dict(boot="new", enabled=True, normal=True, quiet=False)
        self.device.probe.return_value = self.probe
        self.device.capture.return_value = ({}, b"", self.checked["target"])
        self.kw = dict(references_raw={}, pins={"pietro": "pin"},
                       source_label="parter", target_label="pietro", mrpt=object())
        self.report = {}
        self.marker = ("pietro", 1, "a"*64, "synthetic001")
        p = patch.object(check, "bridge_marker", return_value=self.marker)
        self.mock_marker = p.start()
        self.addCleanup(p.stop)

    def execute(self):
        return check.check(self.life, self.j, self.device, self.kw,
                           txid="fixture", digest="digest", floor="pietro",
                           report=self.report)

    def test_readonly_success(self):
        r = self.execute()
        self.assertEqual(r["outcome"], "qualified_native_evidence")
        self.assertTrue(r["completed_receipt_verified"])
        self.assertTrue(r["review_unchanged"])
        self.assertEqual(r["fresh_stationary_guards_passed"], 2)
        self.device.capture.assert_called_once_with("pietro", strict=True)
        self.assertEqual(self.device.wall_guard.call_count, 2)
        self.assertEqual(self.j.verify.call_count, 2)
        for name in ("set_autostart", "reboot", "transfer", "ha"):
            getattr(self.device, name).assert_not_called()
        for name in ("clear_completed", "advance", "start"):
            getattr(self.life, name).assert_not_called()
        for name in ("prepare", "arm"):
            getattr(self.j, name).assert_not_called()

    def test_pending_or_symlink_refused_before_capture(self):
        p = self.j.root / "pending.json"
        p.write_text("{}")
        with self.assertRaises(ValueError):
            self.execute()
        p.unlink()
        p.symlink_to(self.j.root / "missing")
        with self.assertRaises(ValueError):
            self.execute()
        self.device.capture.assert_not_called()

    def test_missing_receipt_or_wrong_digest_refused(self):
        saved = self.receipts["completed"]
        self.receipts["completed"] = None
        with self.assertRaises(ValueError):
            self.execute()
        self.receipts["completed"] = saved
        self.checked["plan_sha256"] = "different"
        with self.assertRaises(ValueError):
            self.execute()
        self.device.capture.assert_not_called()

    def test_map_bytes_or_boot_drift_refused(self):
        self.device.capture.return_value = ({}, b"", {"one": b"wrong"})
        with self.assertRaises(ValueError):
            self.execute()
        self.device.capture.return_value = ({}, b"", self.checked["target"])
        self.device.probe.side_effect = [self.probe, {**self.probe, "boot": "changed"}]
        with self.assertRaises(ValueError):
            self.execute()

    def test_review_or_request_change_refused(self):
        for other in (("pietro", 0, "a"*64, "synthetic001"),
                      ("pietro", 1, "a"*64, "newrequest")):
            self.mock_marker.side_effect = [self.marker, other]
            with self.assertRaises(ValueError):
                self.execute()

    def test_pending_reappears_or_archive_changes_refused(self):
        p = self.j.root / "pending.json"
        def create_pending(*a, **kw):
            p.write_text("{}")
            return {}, b"", self.checked["target"]
        self.device.capture.side_effect = create_pending
        with self.assertRaises(ValueError):
            self.execute()
        p.unlink()
        self.device.capture.side_effect = None
        self.device.references_unchanged.side_effect = ValueError()
        with self.assertRaises(ValueError):
            self.execute()


if __name__ == "__main__":
    unittest.main()

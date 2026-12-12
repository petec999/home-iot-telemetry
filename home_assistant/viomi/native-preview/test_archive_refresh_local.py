#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline synthetic coverage of the fixed owner CLI; no HA or robot calls."""
import fcntl
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import archive_refresh_local as refresh


def report(epoch=1000):
    return {
        "outcome": "completed",
        "identity_evidence_method": "exact_non_pose_sections_v2",
        "published": True,
        "archive_content_candidate": "parter",
        "physical_floor_confirmed": False,
        "firmware_map_write_authorized": False,
        "navigation_authorized": False,
        "floor_control_changed": False,
        "robot_commands": 0, "robot_file_writes": 0, "ha_config_writes": 0,
        "scheme_vs_finished_changed_cells": 9965,
        "checkpoint_reference_gate_passed": False,
        "publisher_result": {
            "result": "published_readonly_advisory",
            "entity_id": "sensor.viomi_archiwalny_kandydat_mapy",
            "archive_content_candidate": "parter",
            "ttl_seconds": 180, "state_retained": False,
            "navigation_authorized": False, "floor_control_changed": False,
            "observed_at_epoch": epoch, "robot_commands": 0,
            "robot_map_file_writes": 0,
        },
        "private_unexpected_field": "synthetic-private-data",
    }


class RefreshLocalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "source"
        self.source.mkdir(mode=0o700)
        self.entry = self.source / refresh.INSTALL_NAME
        self.entry.write_bytes(b"# synthetic installer")
        self.module = "synthetic.py"
        self.raw = b"# synthetic module"
        (self.source / self.module).write_bytes(self.raw)
        self.pins = {self.module: refresh.sha(self.raw)}
        self.destination = self.root / "release"

    def install(self):
        return refresh.install(self.entry, self.destination, pins=self.pins)

    def test_install_idempotence_and_permissions(self):
        self.assertEqual(self.install(), "installed")
        self.assertEqual(self.install(), "already_installed")
        self.assertEqual((self.destination / refresh.RUN_NAME).read_bytes(), self.entry.read_bytes())
        self.assertEqual((self.destination / "bundle" / self.module).read_bytes(), self.raw)
        self.assertEqual(self.destination.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.destination / "bundle" / self.module).stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.destination / "last-attempt.json").exists())

    def test_tampered_source_and_installed_bundle(self):
        path = self.source / self.module
        path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse(self.destination.exists())
        path.write_bytes(self.raw)
        self.install()
        target = self.destination / "bundle" / self.module
        target.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.install()
        with self.assertRaises(ValueError):
            refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1000,
                            job=lambda _: self.fail("unexpected execution"))

    def test_extra_bundle_file_and_symlink_refused(self):
        self.install()
        extra = self.destination / "bundle" / "extra.py"
        extra.write_bytes(b"extra")
        with self.assertRaises(ValueError):
            refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1000,
                            job=lambda _: self.fail("unexpected execution"))
        extra.unlink()
        target = self.destination / "bundle" / self.module
        target.unlink()
        target.symlink_to(self.source / self.module)
        with self.assertRaises(OSError):
            refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1000,
                            job=lambda _: self.fail("unexpected execution"))

    def test_refresh_verified_copy_cooldown_and_clock_rollback(self):
        self.install()
        calls = []
        def job(work):
            calls.append(work)
            self.assertNotEqual(work, self.destination / "bundle")
            self.assertEqual((work / self.module).read_bytes(), self.raw)
            return report()
        result = refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1000, job=job)
        self.assertEqual(result["archive_content_candidate"], "parter")
        self.assertTrue(result["mqtt_observation_published"])
        self.assertNotIn("synthetic-private-data", json.dumps(result))
        self.assertEqual(refresh.last_attempt(self.destination), 1000)
        self.assertFalse(calls[0].exists())
        blocked = refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1030, job=job)
        self.assertEqual(blocked, {"outcome": "cooldown", "retry_after_seconds": 30,
                                  "mqtt_observation_published": False})
        self.assertEqual(len(calls), 1)
        with self.assertRaises(ValueError):
            refresh.refresh(self.destination, pins=self.pins, clock=lambda: 999, job=job)
        self.assertEqual(len(calls), 1)
        refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1060, job=job)
        self.assertEqual(len(calls), 2)

    def test_concurrent_refresh_refused(self):
        self.install()
        fd = os.open(self.destination / "refresh.lock", os.O_CREAT | os.O_RDWR, 0o600)
        with os.fdopen(fd, "r+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1000,
                                     job=lambda _: self.fail("unexpected execution"))
        self.assertEqual(result, {"outcome": "busy", "mqtt_observation_published": False})
        self.assertIsNone(refresh.last_attempt(self.destination))

    def test_stale_future_or_failed_refresh_retains_attempt_limit(self):
        self.install()
        for start, observed in ((1000, 820), (1060, 1061)):
            with self.assertRaises(ValueError):
                refresh.refresh(self.destination, pins=self.pins, clock=lambda: start,
                                job=lambda _: report(observed))
            self.assertEqual(refresh.last_attempt(self.destination), start)
        def fail(_):
            raise TimeoutError("synthetic timeout")
        with self.assertRaises(TimeoutError):
            refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1120, job=fail)
        self.assertEqual(refresh.last_attempt(self.destination), 1120)
        result = refresh.refresh(self.destination, pins=self.pins, clock=lambda: 1121,
                                 job=lambda _: self.fail("unexpected execution"))
        self.assertEqual(result["outcome"], "cooldown")

    def test_bad_output_contracts(self):
        for key, value in (("navigation_authorized", True),
                           ("physical_floor_confirmed", True),
                           ("firmware_map_write_authorized", True),
                           ("robot_commands", 1), ("robot_file_writes", 1),
                           ("ha_config_writes", True), ("published", False),
                           ("checkpoint_reference_gate_passed", True),
                           ("scheme_vs_finished_changed_cells", -1)):
            with self.subTest(key=key):
                bad = report()
                bad[key] = value
                with self.assertRaises(ValueError):
                    refresh.safe_result(bad)
        for key, value in (("ttl_seconds", 181), ("state_retained", True),
                           ("archive_content_candidate", "pietro"),
                           ("entity_id", "sensor.other"), ("robot_map_file_writes", 1)):
            with self.subTest(key=key):
                bad = report()
                bad["publisher_result"][key] = value
                with self.assertRaises(ValueError):
                    refresh.safe_result(bad)


    def test_bounded_subprocess_success_and_refusal(self):
        # The worker is a tiny synthetic file, never the actual observer.
        entry = self.source / refresh.ENTRY
        with patch.dict(os.environ, {"SUPERVISOR_TOKEN": "synthetic-token"}, clear=True):
            entry.write_text("import json; print(json.dumps({'synthetic': True}))")
            self.assertEqual(refresh.bounded_job(self.source, timeout=5), {"synthetic": True})
            entry.write_text("raise SystemExit(4)")
            with self.assertRaises(ValueError):
                refresh.bounded_job(self.source, timeout=5)
            entry.write_text("print('x' * 20000)")
            with self.assertRaises(ValueError):
                refresh.bounded_job(self.source, timeout=5)
            entry.write_text("import time; time.sleep(20)")
            with self.assertRaises(TimeoutError):
                refresh.bounded_job(self.source, timeout=0.25)

    def test_worker_requires_existing_supervisor_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                refresh.bounded_job(self.source, timeout=1)

if __name__ == "__main__":
    unittest.main()

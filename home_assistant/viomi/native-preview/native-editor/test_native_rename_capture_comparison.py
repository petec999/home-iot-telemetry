#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Synthetic coverage for exact capture comparison, not live qualification."""
from dataclasses import replace
import unittest

import native_map_catalogue as cat
import native_rename_transaction as transaction
import native_rename_capture_comparison as compare
import test_native_rename_transaction as fixture_module


class CaptureComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture_module.TransactionTests.setUpClass()

    def test_exact_and_unexpected_capture_pairs(self):
        for mirror in (False, True):
            req, raw, png, mrpt, pins, files, doc = fixture_module.TransactionTests().fixture(mirror)
            args = (req, raw, png, mrpt)
            candidate = transaction.prepare(*args, **pins)
            proposed = {**files, cat.NAME: candidate.proposed_catalogue}
            cases = (
                (files, files, "exact_original"),
                (proposed, proposed, "exact_proposed"),
                (files, proposed, "captures_differ"),
                ({**files, "log/extra": b"x"}, {**files, "log/extra": b"x"}, "unexpected_member_inventory"),
                ({**proposed, cat.SLAM: files[cat.SLAM] + b"x"},
                 {**proposed, cat.SLAM: files[cat.SLAM] + b"x"}, "unexpected_non_catalogue_bytes"),
                ({**files, cat.NAME: b"unexpected"},
                 {**files, cat.NAME: b"unexpected"}, "unexpected_catalogue_bytes"),
                ({}, {}, "invalid_capture"),
            )
            for first, second, expected in cases:
                with self.subTest(mirror=mirror, expected=expected):
                    report = compare.classify(candidate, first, second, *args, **pins)
                    self.assertEqual(report["observed_snapshot_relation"], expected)
                    self.assertEqual(report["capture_pair_byte_identical"], expected not in ("captures_differ", "invalid_capture"))
                    self.assertEqual(report["exact_original_snapshot_observed"], expected == "exact_original")
                    self.assertEqual(report["exact_proposed_snapshot_observed"], expected == "exact_proposed")
                    for key in ("capture_provenance_verified", "capture_freshness_verified",
                                "physical_floor_verified", "writer_isolation_verified",
                                "persistence_verified", "firmware_map_write_authorized",
                                "rollback_authorized", "navigation_authorized"):
                        self.assertIs(report[key], False)
                    self.assertEqual(report["robot_commands"], 0)
                    self.assertEqual(report["filesystem_writes"], 0)
                    self.assertNotIn(doc["requested_name"], repr(report))
                    self.assertNotIn(doc["archive_sha256"], repr(report))

    def test_reject_forged_candidate(self):
        req, raw, png, mrpt, pins, files, _ = fixture_module.TransactionTests().fixture()
        args = (req, raw, png, mrpt)
        c = transaction.prepare(*args, **pins)
        with self.assertRaises(ValueError):
            compare.classify(replace(c, proposed_catalogue=c.original_catalogue),
                             files, files, *args, **pins)


if __name__ == "__main__":
    unittest.main()

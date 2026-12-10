#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Synthetic ELF and ZIP fixtures only; no firmware or robot access."""
import io
import json
from unittest.mock import patch
import struct
import unittest
import warnings
import zipfile

import arm_checkpoint_calls as audit
import test_trace_stock_room_dispatch as fixtures


def synthetic():
    data = bytearray(fixtures.synthetic_elf())
    # Replace original strings with an exact finished grid and distinct
    # unfinished grid. The latter must not count as a finished literal.
    data[0x200:0x280] = bytes(0x80)
    for offset, raw in ((0x200, b"carto_slam.data\0"),
                        (0x230, b"unfinished_carto_slam.data\0")):
        data[offset:offset+len(raw)] = raw
    # Existing LDR at 0x1008 reads pointer 0x2000, BL at 0x100c -> 0x1030.
    # Retarget second LDR to the distinct unfinished literal.
    struct.pack_into("<I", data, 0x12c, 0x2030)
    # MOVW/MOVT r1, #0x2030 at 0x1034/0x1038.
    struct.pack_into("<II", data, 0x134, 0xe3021030, 0xe3401000)
    return bytes(data)


def archive(binary, duplicate=False):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(audit.MEMBER, binary)
        if duplicate:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                z.writestr(audit.MEMBER, binary)
    return out.getvalue()


class CheckpointCallsTests(unittest.TestCase):
    def test_exact_member_and_sha(self):
        blob = synthetic()
        self.assertEqual(audit.verified_binary(archive(blob), expected=audit.sha(blob)), blob)
        with self.assertRaises(ValueError):
            audit.verified_binary(archive(blob+b"x"), expected=audit.sha(blob))
        with self.assertRaises(ValueError):
            audit.verified_binary(archive(blob, True), expected=audit.sha(blob))

    def test_disjoint_literal_categories_and_direct_calls(self):
        elf = audit.ELF32ARM(synthetic())
        rows = audit.scan(elf, windows={"caller": (0x1000, 0x1030),
                                       "callee": (0x1030, 0x1050)})
        refs = rows["literal_evidence"]
        self.assertEqual(refs["finished_grid"]["exact_literal_count"], 1)
        self.assertEqual(refs["unfinished_grid"]["exact_literal_count"], 1)
        self.assertIn("0x1008", [r["site"] for r in refs["finished_grid"]["a32_reference_candidates"]])
        self.assertNotIn("0x1034", [r["site"] for r in refs["finished_grid"]["a32_reference_candidates"]])
        self.assertIn("0x1024", [r["site"] for r in refs["unfinished_grid"]["a32_reference_candidates"]])
        self.assertIn("0x1034", [r["site"] for r in refs["unfinished_grid"]["a32_reference_candidates"]])
        self.assertEqual(rows["direct_entry_references"]["callee"]["sites"][0],
                         {"site": "0x100c", "kind": "BL", "condition": 14,
                          "within_candidate_window": "caller"})
        self.assertFalse(rows["all_indirect_or_thumb_paths_resolved"])

    def test_exact_executable_windows_only(self):
        blob = synthetic()
        elf = audit.ELF32ARM(blob)
        r = audit.window(elf, 0x1000, 0x1030)
        self.assertEqual(r["words_le_hex"], blob[0x100:0x130].hex())
        self.assertFalse(r["exact_function_bounds_verified"])
        for a,b in ((0x1001, 0x1030), (0x1000, 0x1100), (0x2000, 0x2020)):
            with self.assertRaises(ValueError):
                audit.window(elf, a, b)
        with self.assertRaises(ValueError):
            audit.analyze(blob)



    def test_refusal_reports_stage_without_exception_details(self):
        with patch.object(audit, "read_archive", side_effect=FileNotFoundError("sensitive path")):
            code, encoded = audit.run()
        self.assertEqual(code, 2)
        report = json.loads(encoded)
        self.assertEqual(report["failed_stage"], "archive_first_read")
        self.assertEqual(report["error_type"], "FileNotFoundError")
        self.assertNotIn("sensitive path", encoded)
        self.assertFalse(report["firmware_map_write_authorized"])
        with patch.object(audit, "read_archive", return_value=archive(synthetic())):
            code, encoded = audit.run()
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(encoded)["reason"], "pinned_member_sha256_mismatch")
        self.assertEqual(json.loads(encoded)["failed_stage"], "verify_zip_and_pinned_member")

    def test_report_limit_keeps_raw_windows_and_counts(self):
        result = {
            "candidate_windows": {"example": {"words_le_hex": "00"*2000}},
            "literal_evidence": {"finished": {"a32_reference_candidates": [
                {"site": "0x1000", "kind": "x"*6000} for _ in range(12)],
                "reference_count": 12, "truncated": False}},
            "direct_entry_references": {"writer": {"sites": [
                {"site": "0x1000", "kind": "x"*6000} for _ in range(12)],
                "count": 12, "truncated": False}},
        }
        encoded = audit.bounded_report(result)
        output = json.loads(encoded)
        self.assertLessEqual(len(encoded.encode()), audit.MAX_REPORT)
        self.assertTrue(output["sample_lists_reduced_for_output_limit"])
        self.assertEqual(output["candidate_windows"]["example"]["words_le_hex"], "00"*2000)
        self.assertEqual(output["literal_evidence"]["finished"]["reference_count"], 12)
        self.assertTrue(output["literal_evidence"]["finished"]["truncated"])
        self.assertEqual(output["direct_entry_references"]["writer"]["count"], 12)

if __name__ == "__main__":
    unittest.main()

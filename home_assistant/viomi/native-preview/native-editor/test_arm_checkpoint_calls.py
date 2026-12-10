#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Synthetic ELF and ZIP fixtures only; no firmware or robot access."""
import io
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


if __name__ == "__main__":
    unittest.main()

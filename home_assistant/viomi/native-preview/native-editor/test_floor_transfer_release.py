#!/usr/bin/env python3
"""Verify the exact packaged source set without accessing HA or a device."""
import hashlib
from pathlib import Path
import sys
import unittest

import run_upper_floor_transfer_release as release


class FloorTransferReleaseTests(unittest.TestCase):
    def test_exact_package_and_import(self):
        members=release.verified_payload()
        self.assertEqual(len(members),15)
        root=Path(__file__).parent
        for name,raw in members.items():
            if name=="native_mrpt.py":
                self.assertEqual(hashlib.sha256(raw).hexdigest(),release.MRPT_SHA)
            else:
                self.assertEqual(raw,(root/name).read_bytes(),name)
        with release.packaged() as lifecycle:
            self.assertTrue(callable(lifecycle.run))
            self.assertTrue(callable(lifecycle.advance))
            self.assertTrue(callable(lifecycle.start))
            self.assertNotEqual(Path(lifecycle.__file__).parent,root)
        self.assertNotIn("native_floor_transfer_lifecycle",sys.modules)

    def test_tampered_payload_refused_before_import(self):
        original=release.a.MEMBERS["native_floor_transfer_lifecycle.py"]
        try:
            release.a.MEMBERS["native_floor_transfer_lifecycle.py"]=(original[0],original[1]+"# changed")
            with self.assertRaises(ValueError):
                release.verified_payload()
        finally:
            release.a.MEMBERS["native_floor_transfer_lifecycle.py"]=original


if __name__=="__main__":
    unittest.main()

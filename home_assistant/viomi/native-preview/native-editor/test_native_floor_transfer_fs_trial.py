#!/usr/bin/env python3
"""Real local filesystem tests with small synthetic floor contents."""
import tempfile
from pathlib import Path
import unittest

import native_floor_transfer_fs_trial as fs


class FilesystemTransferTrialTests(unittest.TestCase):
    def fixture(self):
        src={fs.MARKER:b"",fs.CATALOGUE:b"old-map",
             "log/carto_slam.data":b"old-grid","log/resume_data.info":b"old-resume",
             "log/scheme_data.info111":b"old-scheme",
             "log/unfinished_carto_slam.data":b"unfinished-grid",
             "log/unfinished_data.info":b"unfinished-resume"}
        dst={fs.MARKER:b"",fs.CATALOGUE:b"new-map",
             "log/carto_slam.data":b"new-grid","log/resume_data.info":b"new-resume",
             "log/scheme_data.info222":b"new-scheme"}
        return src,dst

    def test_all_rename_boundaries_recovered(self):
        src,dst=self.fixture()
        before=(dict(src),dict(dst))
        result=fs.simulate(src,dst)
        self.assertEqual(result["actual_local_rename_steps"],10)
        self.assertEqual(result["abrupt_process_exit_boundaries_recovered"],11)
        self.assertEqual(result["independent_process_runs"],22)
        self.assertEqual(result["invalid_filesystem_states_refused"],7)
        self.assertTrue(result["source_backup_byte_exact"])
        self.assertTrue(result["target_byte_exact"])
        self.assertFalse(result["device_filesystem_tested"])
        self.assertFalse(result["power_loss_durability_verified"])
        self.assertEqual((src,dst),before)

    def test_prefix_order_and_immutable_marker(self):
        src,dst=self.fixture()
        moves,rows=fs.expected_states(src,dst)
        self.assertEqual(moves[-1],("staged","live",fs.CATALOGUE))
        self.assertEqual(moves[-2],("live","old",fs.CATALOGUE))
        self.assertTrue(all(x["backup"]==src and x["live"][fs.MARKER]==b"" for x in rows))
        self.assertEqual(rows[-1]["live"],dst)
        self.assertEqual(rows[-1]["old"],{k:v for k,v in src.items() if k!=fs.MARKER})
        self.assertEqual(rows[-1]["staged"],{})

    def test_unknown_name_and_path_escape_refused(self):
        src,dst=self.fixture()
        for name in ("log/../config/secret","/tmp/unsafe","log/unexpected","../bad","log/scheme_data.info-1"):
            with self.subTest(name=name),self.assertRaises(ValueError):
                fs.operations({**src,name:b"x"},dst)

    def test_corrupted_partial_state_refused(self):
        src,dst=self.fixture()
        moves,rows=fs.expected_states(src,dst)
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            fs.prepare(root,src,dst,rows[0])
            fs.child_until(root,src,dst,moves,rows,4)
            self.assertEqual(fs.position(root,src,dst,rows),4)
            p=root/"old/log/carto_slam.data"
            p.write_bytes(b"corrupt")
            self.assertTrue(fs.refused(root,src,dst,rows))
            self.assertEqual((root/"backup/log/carto_slam.data").read_bytes(),
                             src["log/carto_slam.data"])


if __name__=="__main__":
    unittest.main()

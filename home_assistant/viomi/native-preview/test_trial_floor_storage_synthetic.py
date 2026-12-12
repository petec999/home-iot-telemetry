#!/usr/bin/env python3
"""Exercise fixed shell scripts only within fresh local scratch directories."""
import io
from pathlib import Path
import shlex
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import trial_floor_storage_synthetic as trial


class SyntheticStorageTrialTests(unittest.TestCase):
    def setUp(self):
        self.mac="00:11:22:33:44:55"
        self.nonce="1"*24

    def execute(self,script,raw=None):
        return subprocess.run(["sh","-c",script],input=raw,
                              capture_output=True,check=True,timeout=20).stdout

    def test_fixed_scripts_actual_local_transfer(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/"private-trial"
            guard="set -eu\numask 077\nd="+shlex.quote(str(root))+"\n"
            with patch.object(trial,"guard",return_value=guard):
                # The only target of every script is the freshly allocated
                # fixture directory. Skip global sync in shared CI.
                def local(script,raw=None):
                    return self.execute(script.replace("\nsync\n","\n:\n"),raw)
                self.assertEqual(local(trial.prepare_script(self.mac,self.nonce),
                                       trial.tar_input()),b"PREPARED\n")
                for i in range(4):
                    self.assertEqual(trial.readback(local(
                        trial.read_script(self.mac,self.nonce))),trial.STATES[i])
                    if i<3:
                        self.assertEqual(local(trial.phase_script(self.mac,self.nonce,i+1)),
                                         ("PHASE-%d\n"%(i+1)).encode())
                self.assertEqual(local(trial.cleanup_script(self.mac,self.nonce)
                                       .replace("cd /mnt/UDISK","cd "+shlex.quote(work))),b"CLEANED\n")
                self.assertFalse(root.exists())

    def test_archive_has_only_synthetic_incoming_members(self):
        with tarfile.open(fileobj=io.BytesIO(trial.tar_input()),mode="r:") as z:
            self.assertEqual({m.name:z.extractfile(m).read() for m in z},trial.NEW)

    def test_readback_rejects_unknown_and_nonregular_members(self):
        for name,kind in (("active/../config/unexpected",tarfile.REGTYPE),
                          ("active/a.bin",tarfile.SYMTYPE),
                          ("unexpected.bin",tarfile.REGTYPE)):
            b=io.BytesIO()
            with tarfile.open(fileobj=b,mode="w") as z:
                m=tarfile.TarInfo(name);m.type=kind
                m.size=1 if kind==tarfile.REGTYPE else 0
                z.addfile(m,io.BytesIO(b"x") if m.size else None)
            with self.assertRaises(ValueError):
                trial.readback(b.getvalue())

    def test_fixed_path_and_phase_guards(self):
        for bad in ("../log","../"*8,"0"*25,"g"*24,"/mnt/UDISK"):
            with self.assertRaises(ValueError):
                trial.directory(bad)
        for bad in (0,4,"1",True):
            with self.assertRaises(ValueError):
                trial.phase_script(self.mac,self.nonce,bad)
        self.assertIn(".viomi-fs-trial-"+self.nonce,trial.prepare_script(self.mac,self.nonce))
        self.assertNotIn("rm -rf",trial.cleanup_script(self.mac,self.nonce))
        self.assertNotIn("robotManager",trial.prepare_script(self.mac,self.nonce))


if __name__=="__main__":
    unittest.main()

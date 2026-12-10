#!/usr/bin/env python3
"""Exercise the fixed probe on synthetic local files and proc records only."""
import copy
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import observe_checkpoint_services as probe

BOOT="12345678-1234-1234-1234-123456789abc"
MAC="02:00:00:00:00:01"


class NormalServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for directory in ("mnt/UDISK/log","mnt/UDISK/config","etc/init.d","etc/rc.d",
                          "proc/sys/kernel/random","sys/class/net/wlan0"):
            (self.root/directory).mkdir(parents=True)
        for name in probe.FINISHED|probe.UNFINISHED|{"mnt/UDISK/log/scheme_data.info17"}:
            (self.root/name).write_bytes(b"synthetic-data")
        (self.root/probe.MARKER).write_bytes(b"")
        self.manager=b"x"*294
        (self.root/probe.MANAGER).write_bytes(self.manager)
        (self.root/"etc/rc.d/S90robotManager").symlink_to("../init.d/robotManager")
        (self.root/"proc/sys/kernel/random/boot_id").write_text(BOOT+"\n")
        (self.root/"sys/class/net/wlan0/address").write_text(MAC+"\n")
        for idx,name in enumerate(probe.WATCHED):
            pid=100+idx
            parent=1 if idx==0 else 100
            d=self.root/"proc"/str(pid)
            d.mkdir()
            (d/"comm").write_text(name+"\n")
            fields=["S",str(parent)]+["0"]*17+[str(1000+idx)]
            (d/"stat").write_text(str(pid)+" ("+name+") "+" ".join(fields)+"\n")

    def read(self):
        command=probe.script(MAC)
        self.assertLessEqual(len(command),4096)
        # Fixture override only in this test, never a production argument.
        command=command.replace(b"cd /\n",b"").replace(b'[ "$(id -u)" = 0 ]\n',b"")
        r=subprocess.run(["sh","-s"],cwd=self.root,input=command,
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
        return r

    def observed(self):
        r=self.read()
        self.assertEqual(r.returncode,0,r.stderr.decode())
        return probe.parse(r.stdout)

    def test_complete_pairs_and_normal_topology(self):
        a=self.observed()
        self.assertEqual(len(a["files"]),8)
        with patch.object(probe,"MANAGER_SHA",hashlib.sha256(self.manager).hexdigest()):
            r=probe.report(a,self.observed(),8.2)
        self.assertTrue(r["normal_service_layout_observed"])
        self.assertTrue(r["same_file_fingerprints"])
        self.assertTrue(r["same_process_identities"])
        self.assertEqual(r["native_member_count_second"],7)
        self.assertTrue(r["unfinished_pair_present"])
        self.assertFalse(r["writer_isolation_verified"])
        self.assertFalse(r["firmware_map_write_authorized"])
        self.assertFalse(r["navigation_authorized"])
        self.assertNotIn(BOOT,repr(r))
        self.assertNotIn("scheme_data.info17",repr(r))

    def test_five_files_allowed_but_partial_pair_and_unknown_file_refused(self):
        for name in probe.UNFINISHED:
            (self.root/name).unlink()
        a=self.observed()
        self.assertEqual(len(a["files"]),6)
        (self.root/sorted(probe.UNFINISHED)[0]).write_bytes(b"x")
        self.assertNotEqual(self.read().returncode,0)
        (self.root/sorted(probe.UNFINISHED)[1]).write_bytes(b"x")
        (self.root/"mnt/UDISK/log/unexpected_map.bin").write_bytes(b"x")
        self.assertNotEqual(self.read().returncode,0)

    def test_changed_files_processes_or_boot_are_not_stable(self):
        a=self.observed()
        with patch.object(probe,"MANAGER_SHA",hashlib.sha256(self.manager).hexdigest()):
            for change in ("file","boot","pid","state","parent"):
                b=copy.deepcopy(a)
                if change=="file":
                    b["files"][sorted(probe.FINISHED)[0]]=(1,"0"*64)
                elif change=="boot":
                    b["boot"]="22345678-1234-1234-1234-123456789abc"
                else:
                    idx=next(i for i,p in enumerate(b["processes"]) if p[0]=="upgrade")
                    p=list(b["processes"][idx])
                    p[{"pid":1,"state":4,"parent":3}[change]]={"pid":999,"state":"R","parent":1}[change]
                    b["processes"][idx]=tuple(p)
                r=probe.report(a,b,8.2)
                self.assertFalse(r["normal_service_layout_observed"])
                self.assertFalse(r["writer_isolation_verified"])
            b=copy.deepcopy(a)
            idx=next(i for i,p in enumerate(b["processes"]) if p[0]=="RobotApp")
            b["processes"][idx]=(*b["processes"][idx][:4],"R")
            self.assertTrue(probe.report(a,b,8.2)["normal_service_layout_observed"])

    def test_bad_stream_and_mac_refuse(self):
        raw=self.read().stdout
        for bad in (raw[:-1],raw.replace(b"VIOMI-NORMAL-END",b"OTHER-END"),b""):
            with self.assertRaises((ValueError,TypeError)):
                probe.parse(bad)
        with self.assertRaises(ValueError):
            probe.script("invalid")
        with self.assertRaises(ValueError):
            probe.report(self.observed(),self.observed(),1)


if __name__=="__main__":
    unittest.main()

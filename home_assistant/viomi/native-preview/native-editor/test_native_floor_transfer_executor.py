#!/usr/bin/env python3
"""Actual fixed-shell transfer integration in a disposable local fixture.

Only the device identity/isolation guard is replaced by a local directory
guard. No SSH, real device, global sync, firmware or HA operations.
"""
import io
from pathlib import Path
import shlex
import subprocess
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch

import native_floor_transfer_executor as executor
import native_floor_transfer_journal as journal
import native_floor_transfer_fs_trial as fs
import test_native_floor_transfer_shadow as fixtures
from test_native_area_codec import load_pinned
from test_native_rename_preflight import archive


class LocalTransport:
    def __init__(self):
        self.command=["fixture-only","sh -s"]
        self.calls=0
        self.fail_after_move=False

    def execute(self,command,raw,limit,timeout):
        self.calls+=1
        if command==self.command:
            args=["sh","-s"]
            raw=raw.replace(b"\nsync\n",b"\n:\n")
        else:
            assert command[:-1]==self.command[:-1]
            args=shlex.split(command[-1])
            assert len(args)==3 and args[:2]==["sh","-c"]
            args[2]=args[2].replace("\nsync\n","\n:\n")
        result=subprocess.run(args,input=raw,capture_output=True,check=True,timeout=timeout)
        assert len(result.stdout)<=limit
        if result.stdout==b"MOVED\n" and self.fail_after_move:
            self.fail_after_move=False
            raise TimeoutError("synthetic transport loss after successful rename")
        return result.stdout


class IsolatedTransferExecutorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def setUp(self):
        fixture=fixtures.FloorTransferShadowTests()
        fixture.mrpt=self.mrpt
        refs,self.observed=fixture.fixture()
        self.references_raw={k:archive(v) for k,v in refs.items()}
        self.source_raw=archive(self.observed)
        self.pins={k:journal.shadow.sha(v) for k,v in self.references_raw.items()}
        self.kw={"references_raw":self.references_raw,"pins":self.pins,
                 "source_label":"parter","target_label":"pietro","mrpt":self.mrpt}
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base=Path(tmp.name).resolve()
        self.root=base/"ha"
        self.root.mkdir(mode=0o700)
        (self.root/"lock").touch(mode=0o600)
        self.robot=base/"device-fixture"
        self.robot.mkdir(mode=0o700)
        (self.robot/"log").mkdir(mode=0o700)
        (self.robot/"config").mkdir(mode=0o700)
        for k,v in self.observed.items():
            (self.robot/k).write_bytes(v)
            (self.robot/k).chmod(0o644)
        for hint in ("followWall-icp-params.ini","map_builder.lua","sparse_pose_graph.lua"):
            (self.robot/"config"/hint).write_bytes(b"fixture")
        (self.robot/"log/ordinary.log").write_bytes(b"unrelated log")
        self.mac="00:11:22:33:44:55"
        self.boot="12345678-1234-1234-1234-123456789abc"
        self.transport=LocalTransport()
        self.reader=types.SimpleNamespace(c=self.transport)

    def guard(self,mac,boot,stage):
        self.assertEqual((mac,boot),(self.mac,self.boot))
        self.assertEqual(stage,executor.stage_name(stage.removeprefix(".viomi-floor-txn-")))
        return ("set -eu\numask 077\nstage="+shlex.quote(stage)+
                "\nexpected_boot="+shlex.quote(boot)+
                "\ncheck_isolated() { :; }\ncd "+shlex.quote(str(self.robot))+"\n")

    def prepare(self,j):
        report=j.prepare(self.source_raw,**self.kw)
        j.arm(report["id"],expected_plan_sha=report["plan_sha256"],**self.kw)
        return report

    def advance(self,j,report,**overrides):
        args={"pending_args":self.kw,"expected_plan_sha":report["plan_sha256"],
              "physical_floor":"pietro","mac":self.mac,"isolated_boot":self.boot,
              "reader":self.reader,"transport":self.transport,"max_moves":2}
        with patch.object(executor,"guard",side_effect=self.guard):
            return executor.advance(j,**{**args,**overrides})

    def test_bounded_transfer_reopen_and_verify_exact_target(self):
        with journal.locked(self.root) as j:
            report=self.prepare(j)
            first=self.advance(j,report)
            self.assertEqual((first["initial_prefix"],first["verified_prefix"]),(0,2))
            self.assertFalse(first["all_target_members_verified"])
        with journal.locked(self.root) as j:
            final=self.advance(j,report,max_moves=10)
            self.assertEqual((final["initial_prefix"],final["verified_prefix"]),(2,10))
            self.assertTrue(final["all_target_members_verified"])
            self.assertFalse(final["boot_authorized"])
            self.assertTrue(final["pending_retained"])
            checked=j.open_pending(**self.kw)
            stage=self.robot/checked["plan"]["remote_stage_name"]
            self.assertEqual({k:(self.robot/k).read_bytes() for k in checked["target"]},
                             checked["target"])
            for name in set(checked["source"])-set(checked["target"]):
                self.assertFalse((self.robot/name).exists())
            for name,data in checked["source"].items():
                if name!=fs.MARKER:
                    self.assertEqual((stage/"old"/name).read_bytes(),data)
            self.assertEqual((self.robot/"log/ordinary.log").read_bytes(),b"unrelated log")
            self.assertTrue((self.root/"pending.json").exists())
            self.assertEqual((j.path(report["id"])/"source.zip").read_bytes(),self.source_raw)
            # Completed target is idempotently recognized, never booted.
            again=self.advance(j,report)
            self.assertEqual(again["moves_completed_this_call"],0)

    def test_lost_reply_resumes_only_exact_prefix(self):
        with journal.locked(self.root) as j:
            report=self.prepare(j)
            self.transport.fail_after_move=True
            with self.assertRaises(TimeoutError):
                self.advance(j,report)
            self.assertTrue((self.root/"pending.json").exists())
        with journal.locked(self.root) as j:
            result=self.advance(j,report,max_moves=10)
            self.assertEqual(result["initial_prefix"],1)
            self.assertEqual(result["verified_prefix"],10)

    def test_floor_and_digest_refused_before_transport(self):
        with journal.locked(self.root) as j:
            report=self.prepare(j)
            for args in ({"physical_floor":"parter"},{"expected_plan_sha":"0"*64}):
                with self.assertRaises(ValueError):
                    self.advance(j,report,**args)
            self.assertEqual(self.transport.calls,0)

    def test_partial_stage_refused_without_cleanup(self):
        with journal.locked(self.root) as j:
            report=self.prepare(j)
            first=self.advance(j,report,max_moves=1)
            self.assertEqual(first["verified_prefix"],1)
            stage=self.robot/executor.stage_name(report["id"])
            p=stage/"staged/log/carto_slam.data"
            p.write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                self.advance(j,report)
            self.assertEqual(p.read_bytes(),b"corrupt")
            self.assertTrue((self.root/"pending.json").exists())

    def test_unknown_native_member_and_malformed_tar_refused(self):
        with journal.locked(self.root) as j:
            report=self.prepare(j)
            unexpected=self.robot/"log/unexpected_map"
            unexpected.write_bytes(b"unknown")
            with self.assertRaises(subprocess.CalledProcessError):
                self.advance(j,report)
            self.assertTrue(unexpected.exists())
            checked=j.open_pending(**self.kw)
            buf=io.BytesIO()
            with tarfile.open(fileobj=buf,mode="w") as z:
                m=tarfile.TarInfo("../outside");m.size=1;z.addfile(m,io.BytesIO(b"x"))
            raw=("VIOMI-ISOLATED-TRANSFER-1\nB\t"+self.boot+"\nS\t0\nTAR\n").encode()+buf.getvalue()+(
                 "\nEND\t"+self.boot+"\n").encode()
            with self.assertRaises(ValueError):
                executor.parse_readback(raw,self.boot,checked)

    def test_guard_does_not_change_service_or_boot(self):
        script=executor.guard(self.mac,self.boot,executor.stage_name("1"*24))
        self.assertIn("/proc/self/mountinfo",script)
        self.assertIn("/etc/rc.d/S*robotManager",script)
        self.assertIn("everest-server",script)
        self.assertNotIn("reboot",script)
        self.assertNotIn("robotManager disable",script)
        for stage in ("../log",".viomi-floor-txn-../log"):
            with self.assertRaises(ValueError):
                executor.guard(self.mac,self.boot,stage)


if __name__=="__main__":
    unittest.main()

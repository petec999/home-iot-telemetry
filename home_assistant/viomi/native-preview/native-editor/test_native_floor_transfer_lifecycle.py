#!/usr/bin/env python3
"""Integrated lifecycle fault tests with real local journal and fake device.

The fake adapter explicitly models the device boundary. No HA, SSH, robot
writes or service actions occur. Fixed-shell transfer is independently tested
by test_native_floor_transfer_executor.
"""
import tempfile
from pathlib import Path
import time
import unittest

import native_floor_transfer_lifecycle as life
import native_floor_transfer_journal as journal
import native_floor_transfer_fs_trial as fs
import test_native_floor_transfer_shadow as fixtures
from test_native_area_codec import load_pinned
from test_native_rename_preflight import archive


BOOTS=("11111111-1111-1111-1111-111111111111",
       "22222222-2222-2222-2222-222222222222",
       "33333333-3333-3333-3333-333333333333")


class FakeDevice:
    def __init__(self,source,target,raw):
        self.live=dict(source)
        self.target=target
        self.raw=raw
        self.boot_index=0
        self.enabled=True
        self.quiet=False
        self.events=[]
        self.prefix=0
        self.max_prefix=10
        self.fail_after_disable=False
        self.fail_after_enable=False
        self.change_after_isolation=False
        self.change_after_normal_boot=False
        self.references_valid=True

    def fresh_stationary(self,floor,*,min_battery,after=0):
        assert floor=="pietro"
        assert not self.quiet
        self.events.append("fresh")

    def wall_guard(self):
        self.events.append("walls")

    def storage_guard(self,required):
        assert required>16*1048576

    def references_unchanged(self):
        if not self.references_valid:
            raise ValueError("fixture changed reference")

    def probe(self):
        return {"boot":BOOTS[self.boot_index],"enabled":self.enabled,
                "quiet":self.quiet,"normal":not self.quiet}

    def capture(self,label,*,strict=False):
        self.events.append("capture-"+label)
        if strict and self.live!=self.target:
            raise ValueError("fixture strict target mismatch")
        return {},self.raw if self.boot_index==0 else archive(self.live),dict(self.live)

    def set_autostart(self,enabled,boot):
        assert BOOTS[self.boot_index]==boot and enabled!=self.enabled
        if enabled:
            assert self.quiet and self.live==self.target
        self.enabled=enabled
        self.events.append("enable" if enabled else "disable")
        if enabled and self.fail_after_enable:
            self.fail_after_enable=False
            raise TimeoutError("fixture lost enable response")
        if not enabled and self.fail_after_disable:
            self.fail_after_disable=False
            raise TimeoutError("fixture lost disable response")

    def reboot(self,boot,*,enabled):
        assert boot==BOOTS[self.boot_index] and enabled==self.enabled
        self.events.append("reboot")
        self.boot_index+=1
        self.quiet=not enabled
        if self.quiet and self.change_after_isolation:
            self.live["log/resume_data.info"]=b"changed-in-maintenance"
        if enabled and self.change_after_normal_boot:
            self.live["log/resume_data.info"]=b"changed-on-startup"

    def wait_new_boot(self,old,*,enabled):
        state=self.probe()
        assert state["boot"]!=old and state["enabled"]==enabled
        return state

    def quiet_twice(self,boot):
        assert self.quiet and not self.enabled and boot==BOOTS[self.boot_index]

    def transfer(self,j,kw,digest,floor,boot,seconds):
        checked=life.pending_checked(j,kw,digest)
        assert not self.enabled and self.quiet and boot==BOOTS[self.boot_index]
        moves,rows=fs.expected_states(checked["source"],checked["target"])
        if self.live!=rows[self.prefix]["live"]:
            raise ValueError("fixture source changed")
        self.prefix=self.max_prefix
        self.live=dict(rows[self.prefix]["live"])
        self.events.append("transfer")
        return {"verified_prefix":self.prefix,"move_count":len(moves),
                "all_target_members_verified":self.prefix==len(moves)}


class FloorTransferLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def setUp(self):
        fixture=fixtures.FloorTransferShadowTests()
        fixture.mrpt=self.mrpt
        refs,observed=fixture.fixture()
        self.references_raw={k:archive(v) for k,v in refs.items()}
        self.source_raw=archive(observed)
        self.pins={k:journal.shadow.sha(v) for k,v in self.references_raw.items()}
        self.kw={"references_raw":self.references_raw,"pins":self.pins,
                 "source_label":"parter","target_label":"pietro","mrpt":self.mrpt}
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        (self.root/"lock").touch(mode=0o600)
        self.device=FakeDevice(observed,refs["pietro"],self.source_raw)

    def start(self,j,**kwargs):
        return life.start(j,self.device,self.kw,physical_floor=kwargs.get("floor","pietro"),
                          deadline=kwargs.get("deadline",time.monotonic()+240))

    def pending_digest(self):
        return journal.parse((self.root/"pending.json").read_bytes())["plan_sha256"]

    def resume(self,j,digest=None):
        return life.advance(j,self.device,self.kw,digest=digest or self.pending_digest(),
                            physical_floor="pietro",deadline=time.monotonic()+240)

    def assert_completed(self,result):
        self.assertEqual(result["outcome"],"completed")
        self.assertTrue(result["post_boot_target_byte_exact"])
        self.assertFalse(result["navigation_authorized"])
        self.assertFalse(result["cleaning_started"])
        self.assertFalse((self.root/"pending.json").exists())
        self.assertTrue((self.root/("transfer-journal-"+result["id"])/"source.zip").is_file())
        self.assertTrue((self.root/("transfer-"+result["id"]+"-completed.json")).is_file())

    def test_complete_lifecycle_two_reboots(self):
        with journal.locked(self.root) as j:
            result=self.start(j)
        self.assert_completed(result)
        actions=[x for x in self.device.events if x in ("disable","reboot","transfer","enable")]
        self.assertEqual(actions,["disable","reboot","transfer","enable","reboot"])

    def test_interrupted_disable_recovers_same_origin(self):
        self.device.fail_after_disable=True
        with journal.locked(self.root) as j,self.assertRaises(TimeoutError):
            self.start(j)
        self.assertFalse(self.device.enabled)
        self.assertEqual(self.device.boot_index,0)
        with journal.locked(self.root) as j:
            result=self.resume(j)
        self.assert_completed(result)
        self.assertEqual(self.device.events.count("disable"),1)

    def test_bounded_transfer_pause_and_resume(self):
        self.device.max_prefix=3
        with journal.locked(self.root) as j:
            result=self.start(j)
        self.assertEqual(result["outcome"],"paused_isolated_transfer")
        self.assertEqual(result["verified_prefix"],3)
        self.assertFalse(self.device.enabled)
        self.assertTrue((self.root/"pending.json").exists())
        self.device.max_prefix=10
        with journal.locked(self.root) as j:
            result=self.resume(j)
        self.assert_completed(result)

    def test_interrupted_enable_requires_exact_verified_target(self):
        self.device.fail_after_enable=True
        with journal.locked(self.root) as j,self.assertRaises(TimeoutError):
            self.start(j)
        self.assertEqual(self.device.boot_index,1)
        self.assertTrue(self.device.enabled and self.device.quiet)
        with journal.locked(self.root) as j:
            result=self.resume(j)
        self.assert_completed(result)
        self.assertEqual(self.device.events.count("enable"),1)
        self.assertEqual(self.device.events.count("transfer"),1)

    def test_changed_source_after_isolation_never_transferred(self):
        self.device.change_after_isolation=True
        with journal.locked(self.root) as j,self.assertRaises(ValueError):
            self.start(j)
        self.assertTrue((self.root/"pending.json").exists())
        self.assertFalse(self.device.enabled)
        self.assertNotIn("enable",self.device.events)
        self.assertNotIn("transfer",self.device.events)

    def test_changed_target_after_boot_retains_pending(self):
        self.device.change_after_normal_boot=True
        with journal.locked(self.root) as j,self.assertRaises(ValueError):
            self.start(j)
        self.assertTrue((self.root/"pending.json").exists())
        self.assertEqual(self.device.boot_index,2)
        self.assertFalse(list(self.root.glob("transfer-*-completed.json")))

    def test_wrong_floor_and_wrong_digest_no_service_operations(self):
        with journal.locked(self.root) as j,self.assertRaises(ValueError):
            self.start(j,floor="parter")
        self.assertEqual(self.device.events,[])
        self.device.fail_after_disable=True
        with journal.locked(self.root) as j,self.assertRaises(TimeoutError):
            self.start(j)
        before=list(self.device.events)
        with journal.locked(self.root) as j,self.assertRaises(ValueError):
            self.resume(j,"0"*64)
        self.assertEqual(self.device.events,before)

    def test_receipt_mismatch_blocks_recovery(self):
        self.device.max_prefix=3
        with journal.locked(self.root) as j:
            paused=self.start(j)
        path=self.root/("transfer-"+paused["id"]+"-isolated.json")
        raw=journal.parse(path.read_bytes())
        raw["plan_sha256"]="0"*64
        path.write_bytes(journal.canonical(raw))
        before=list(self.device.events)
        with journal.locked(self.root) as j,self.assertRaises(ValueError):
            self.resume(j)
        self.assertEqual(self.device.events,before)


if __name__=="__main__":
    unittest.main()

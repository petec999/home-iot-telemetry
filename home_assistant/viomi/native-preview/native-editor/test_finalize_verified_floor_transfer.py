#!/usr/bin/env python3
"""Verify completion-only operation; no access to live HA or robot."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import finalize_verified_floor_transfer as finalizer


class VerifiedCompletionTests(unittest.TestCase):
    def setUp(self):
        self.target={"one":b"target"}
        self.checked={"plan":{"id":"fixture","target_label":"pietro"},"target":self.target}
        self.life=Mock()
        self.life.need.side_effect=lambda ok: None if ok else (_ for _ in ()).throw(ValueError())
        self.life.pending_checked.return_value=self.checked
        self.receipts={"origin":{"boot":"old"},"isolated":{"boot":"isolated"},
                       "boot-intent":{"boot":"isolated","issued_at":42},"completed":None}
        self.life.receipt.side_effect=lambda j,c,k:self.receipts[k]
        self.device=Mock()
        self.device.probe.return_value={"enabled":True,"normal":True,"quiet":False,"boot":"new"}
        self.device.capture.return_value=({},b"",self.target)
        self.report={}
        self.j=object()
        self.kw={}
    def execute(self):
        return finalizer.finalize(self.life,self.j,self.device,self.kw,txid="fixture",
                                  digest="digest",physical_floor="pietro",report=self.report)
    def test_completed_normal_boot_only(self):
        r=self.execute()
        self.assertEqual(r["outcome"],"completed")
        self.assertEqual(r["fresh_stationary_guards_passed"],2)
        self.life.clear_completed.assert_called_once_with(self.j,self.checked,self.kw,"new")
        for name in ("advance","start"):
            getattr(self.life,name).assert_not_called()
        for name in ("transfer","reboot","set_autostart"):
            getattr(self.device,name).assert_not_called()
    def test_wrong_boot_or_missing_intent_retains_pending(self):
        for boot in ("old","isolated"):
            self.device.probe.return_value["boot"]=boot
            with self.assertRaises(ValueError):
                self.execute()
        self.device.probe.return_value["boot"]="new"
        self.receipts["boot-intent"]=None
        with self.assertRaises(ValueError):
            self.execute()
        self.life.clear_completed.assert_not_called()
    def test_mismatched_map_or_changing_boot_retains_pending(self):
        self.device.capture.return_value=({},b"",{"one":b"wrong"})
        with self.assertRaises(ValueError):
            self.execute()
        self.device.capture.return_value=({},b"",self.target)
        s=self.device.probe.return_value
        self.device.probe.side_effect=[s,{**s,"boot":"changed"}]
        with self.assertRaises(ValueError):
            self.execute()
        self.life.clear_completed.assert_not_called()


if __name__=="__main__":
    unittest.main()

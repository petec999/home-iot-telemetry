#!/usr/bin/env python3
"""Synthetic bounded parser tests for read-only device transfer preflight."""
import unittest
from unittest.mock import patch

import native_floor_transfer_device_preflight as check


class DeviceTransferPreflightTests(unittest.TestCase):
    def response(self, *, free=40000, stat_devices=("12","12","12"), mount="rw,relatime",
                 tools=None, autostart="1", wrong_boot=False):
        boot="12345678-1234-1234-1234-123456789abc"
        rows=["VIOMI-PREFLIGHT-1","B\t"+boot]
        tools=tools or {k:True for k in check.TOOLS}
        rows.extend("T\t"+k+"\t"+str(int(v)) for k,v in tools.items())
        rows.extend("D\t"+k+"\t"+v for k,v in zip(
            ("/mnt/UDISK","/mnt/UDISK/log","/mnt/UDISK/config"),stat_devices))
        rows.extend(("M\text4\t"+mount,"DF-BEGIN",
                     "Filesystem 1024-blocks Used Available Capacity Mounted on",
                     "/dev/fixture 100000 20000 "+str(free)+" 20% /mnt/UDISK",
                     "DF-END","A\t"+autostart,"MANAGER-BEGIN"))
        return ("\n".join(rows)+"\n").encode()+b"x"*294+(
            "\nMANAGER-END\nEND\t"+("0"*36 if wrong_boot else boot)+"\n").encode()

    def parse(self,raw,required=20*1048576):
        with patch.object(check,"MANAGER_SHA",check.shadow.sha(b"x"*294)):
            return check.parse_probe(raw,required)

    def test_valid_preflight_and_private_output(self):
        report=self.parse(self.response())
        self.assertTrue(report["read_only_prerequisites_passed"])
        self.assertTrue(report["same_filesystem_observed"])
        self.assertEqual(report["free_storage_mib"],39.1)
        self.assertNotIn("/dev/fixture",repr(report))
        self.assertNotIn("12345678",repr(report))

    def test_read_only_storage_and_insufficient_space_refused_as_readiness(self):
        for kwargs in ({"mount":"ro"},{"free":100},
                       {"stat_devices":("12","13","12")},{"autostart":"0"},
                       {"tools":{k:k!="tar" for k in check.TOOLS}}):
            with self.subTest(kwargs=kwargs):
                self.assertFalse(self.parse(self.response(**kwargs))["read_only_prerequisites_passed"])

    def test_malformed_probe_and_manager_mismatch_refused(self):
        for raw in (self.response(wrong_boot=True),
                    self.response().replace(b"DF-END\n",b""),
                    self.response().replace(b"T\ttar\t1\n",b"T\tstat\t1\n"),
                    self.response().replace(b"/dev/fixture",b"/dev/fixture malformed")):
            with self.assertRaises((ValueError,TypeError)):
                self.parse(raw)
        with self.assertRaises(ValueError):
            check.parse_probe(self.response(),1024)

    def test_busybox_wrapped_df_and_unavailable_stat(self):
        raw=self.response().replace(
            b"/dev/fixture 100000 20000 40000 20% /mnt/UDISK",
            b"/dev/fixture\n100000 20000 40000 20% /mnt/UDISK")
        self.assertTrue(self.parse(raw)["read_only_prerequisites_passed"])
        missing=raw.replace(b"D\t/mnt/UDISK/log\t12",b"D\t/mnt/UDISK/log\tunavailable")
        result=self.parse(missing)
        self.assertFalse(result["read_only_prerequisites_passed"])
        self.assertFalse(result["stat_device_ids_available"])
        no_df=self.response().replace(
            b"Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/fixture 100000 20000 40000 20% /mnt/UDISK",
            b"unavailable")
        result=self.parse(no_df)
        self.assertIsNone(result["free_storage_mib"])
        self.assertEqual(result["df_status"],"unavailable")
        self.assertFalse(result["read_only_prerequisites_passed"])

    def test_failure_codes_and_stage_are_fixed(self):
        bad=self.response(wrong_boot=True)
        with self.assertRaises(check.PreflightRefused) as refused:
            self.parse(bad)
        self.assertEqual(refused.exception.reason,"probe_boot_identity")
        progress={}
        with patch.object(check,"load_reviewed",side_effect=ValueError("private path")):
            with self.assertRaises(ValueError):
                check.run(None,progress=progress)
        self.assertEqual(progress["stage"],"reviewed_capture_module")

    def test_capture_members_and_inventory_verified(self):
        keys={"log/carto_slam.data":b"a","log/resume_data.info":b"b",
              "log/customer_map_list_path.plan":b"c","log/scheme_data.info123":b"d",
              check.shadow.MARKER:b""}
        files={check.PREFIX+k:v for k,v in keys.items()}
        manifest={"format":"viomi-native-readonly-evidence-v1","matching_read_passes":2,
                  "transport":"authorized-ssh","remote_write_requested":False,
                  "files":{k:{"bytes":len(v),"sha256":check.shadow.sha(v)} for k,v in files.items()},
                  "inventory":{"directories":check.DIRS,
                               "candidates":{k:"regular" for k in set(files)|check.HINTS}},
                  "analysis":{"structure_status":"candidate_parsed",
                              "selected_candidate_root":"mnt/UDISK",
                              "candidate_validation":{"simulation_eligible":True,"simulation_review_flags":[]}}}
        self.assertEqual(check.verified_capture(manifest,files),keys)
        manifest["files"][check.PREFIX+"log/carto_slam.data"]["extra_metadata"]="fixture"
        self.assertEqual(check.verified_capture(manifest,files),keys)
        altered=dict(files)
        altered[check.PREFIX+"log/carto_slam.data"]=b"z"
        with self.assertRaises(ValueError):
            check.verified_capture(manifest,altered)


if __name__=="__main__":
    unittest.main()

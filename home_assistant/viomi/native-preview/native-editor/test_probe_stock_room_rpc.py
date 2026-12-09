#!/usr/bin/env python3
"""Synthetic static firmware RPC scanner tests; no device/HA or real ZIP."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,MagicMock

import probe_stock_room_rpc as probe


class FirmwareRpcProbeTests(unittest.TestCase):
    def test_exact_v8_command_and_key_evidence_not_dispatch_permission(self):
        blob=(b"\x7fELF\x00arrange_room\x00roomArr\x00roomID\x00"+
              b"rename_room\x00mapID\x00pointArr\x00")
        report=probe.scan_binary(blob,"RobotApp")
        self.assertTrue(report["is_elf"])
        self.assertTrue(report["methods"]["arrange_room"]["whole_token_observed"])
        self.assertTrue(report["methods"]["arrange_room"]["exact_cstring_observed"])
        self.assertTrue(report["methods"]["rename_room"]["exact_cstring_observed"])
        self.assertTrue(report["parameter_key_strings"]["roomArr"])
        self.assertTrue(report["parameter_key_strings"]["pointArr"])
        self.assertFalse(report["native_rpc_dispatch_verified"])
        self.assertFalse(report["verified_v8_rpc_schema"])
        self.assertFalse(report["firmware_native_room_edit_authorized"])

    def test_substring_is_not_method_evidence(self):
        value=probe.scan_binary(
            b"\x7fELF\x00unknown_arrange_room\x00"+
            b"arrange_room_extra\x00rename_room_wrong\x00",
            "everest-server")
        self.assertFalse(value["methods"]["arrange_room"]["whole_token_observed"])
        self.assertFalse(value["methods"]["rename_room"]["whole_token_observed"])
        self.assertFalse(value["methods"]["set_map"]["whole_token_observed"])

    def test_embedded_or_absent_commands_do_not_change_permissions(self):
        report=probe.scan_binary(b"\x7fELF\x00get_map\x00set_map\x00",
                                 "RobotApp")
        self.assertTrue(report["methods"]["set_map"]["exact_cstring_observed"])
        self.assertFalse(report["methods"]["arrange_room"]["whole_token_observed"])
        self.assertFalse(report["firmware_native_room_edit_authorized"])

    def test_invalid_firmware_role_large_binary_or_raw_token_refused(self):
        with self.assertRaises((ValueError,TypeError)):
            probe.scan_binary(b"\x7fELF","unsafe_input")
        with self.assertRaises((ValueError,TypeError)):
            probe.scan_binary(b"\x7fELF\x00"*(probe.MAX_ELF//5+1),"RobotApp")
        with self.assertRaises((ValueError,TypeError)):
            probe.match_literal(b"good", "xx"*100)

    def test_regular_image_fails_closed_on_symlink_or_unexpected_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"offline-analysis-fixture"
            folder.mkdir()
            image=folder/"image-00.bin"
            image.write_bytes(b"hsqs" + b"\0"*500)
            probe._regular(image,root)
            alias=folder/"image-01.bin"
            alias.symlink_to(image)
            with self.assertRaises((ValueError,TypeError)):
                probe._regular(alias,root)
            unwanted=root/"other.bin"
            unwanted.write_bytes(b"junk")
            with self.assertRaises((ValueError,TypeError)):
                probe._regular(unwanted,root)

    def test_synthetic_unsquashfs_listing_extracts_only_named_bins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"offline-analysis-synthetic"
            folder.mkdir()
            image=folder/"image-00.bin"
            image.write_bytes(b"hsqs"+b"\0"*300)
            def fake_run(argv,**kwargs):
                if "-ls" in argv:
                    return MagicMock(returncode=0,stdout=(
                       b"squashfs-root/usr/bin/RobotApp\n"
                       b"squashfs-root/usr/sbin/everest-server\n"
                       b"squashfs-root/usr/bin/NotThisOne\n"))
                if "-cat" in argv:
                    if argv[-1].endswith("/RobotApp"):
                        data=b"\x7fELF\x00arrange_room\x00rename_room\x00"
                    elif argv[-1].endswith("everest-server"):
                        data=b"\x7fELF\x00get_map\x00"
                    else:
                        raise AssertionError("Unexpected extracted path")
                    return MagicMock(returncode=0,stdout=data)
                raise AssertionError("Unexpected command")
            with patch.object(probe.subprocess,"run",side_effect=fake_run):
                value=probe.inspect_image(image,root,"/usr/bin/unsquashfs")
            self.assertTrue(value["source_is_squashfs"])
            self.assertEqual(value["status"],"inspected")
            self.assertEqual(len(value["binaries"]),2)
            self.assertTrue(value["binaries"][0]["methods"]["arrange_room"]["whole_token_observed"])
            self.assertFalse(value["binaries"][0]["native_rpc_dispatch_verified"])
            self.assertFalse(value["binaries"][1]["methods"]["arrange_room"]["whole_token_observed"])

    def test_no_hardware_ha_or_firmware_commands(self):
        src=Path(probe.__file__).read_text()
        for token in ("ssh ","paramiko","vacuum.start",
                      "miot.call_action","set_map(",
                      "os.replace(","shutil.copy","mkfs",
                      "adb shell","curl ","wget ","requests.get",
                      "unsquashfs -d"):
            self.assertNotIn(token,src)
        self.assertNotIn("add_argument('--apply'",src)
        self.assertNotIn('add_argument("--apply"',src)


if __name__=="__main__":
    unittest.main()

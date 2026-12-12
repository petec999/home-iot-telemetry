#!/usr/bin/env python3
"""Synthetic mount namespace and command inventory parser tests."""
import unittest
import observe_floor_storage_compat as compat


class StorageCompatTests(unittest.TestCase):
    def response(self, mounts=None, missing=(), applets=(), changed_boot=False):
        if mounts is None:
            mounts=["1 0 0:1 / / rw - rootfs rootfs rw",
                    "12 1 31:4 / /mnt/UDISK rw,relatime - ext4 /dev/fixture rw"]
        boot="12345678-1234-1234-1234-123456789abc"
        rows=["VIOMI-STORAGE-COMPAT-1","B\t"+boot]
        rows.extend("T\t%s\t%d\t%d"%(p,p not in missing,p in applets) for p in compat.TOOLS)
        rows+=["MI-BEGIN",*mounts,"MI-END","END\t"+("0"*36 if changed_boot else boot)]
        return ("\n".join(rows)+"\n").encode()

    def test_exact_mount_without_stat(self):
        result=compat.parse(self.response(missing=("stat","sha256sum")))
        self.assertTrue(result["same_mount_observed"])
        self.assertTrue(result["ext4_rw_observed"])
        self.assertTrue(result["core_direct_names_available"])
        self.assertEqual(result["direct_commands_missing"],["stat","sha256sum"])
        self.assertNotIn("/dev/fixture",repr(result))

    def test_bind_and_nested_mounts(self):
        root="12 1 31:4 / /mnt/UDISK rw - ext4 /dev/fixture rw"
        for extra in ("13 12 31:4 /elsewhere /mnt/UDISK/log rw - ext4 /dev/fixture rw",
                      "13 12 31:4 / /mnt/UDISK rw - ext4 /dev/fixture rw",
                      "13 12 31:5 / /mnt/UDISK/config/extra rw - ext4 /dev/other rw"):
            with self.subTest(extra=extra):
                self.assertFalse(compat.parse(self.response([root,extra]))["same_mount_observed"])

    def test_unavailable_mountinfo_and_read_only(self):
        self.assertFalse(compat.parse(self.response(["unavailable"]))["same_mount_observed"])
        root="12 1 31:4 / /mnt/UDISK ro - ext4 /dev/fixture rw"
        self.assertFalse(compat.parse(self.response([root]))["ext4_rw_observed"])

    def test_applets_not_command_option_proof(self):
        result=compat.parse(self.response(missing=("tar",),applets=("tar",)))
        self.assertTrue(result["core_names_available"])
        self.assertFalse(result["core_direct_names_available"])
        self.assertFalse(result["command_options_verified"])
        self.assertEqual(result["missing_direct_but_listed_busybox_applets"],["tar"])

    def test_malformed_and_boot_change_refused(self):
        for raw in (self.response(changed_boot=True),
                    self.response(["unrecognized mountinfo"]),
                    self.response().replace(b"T\ttar\t1\t0",b"T\tstat\t1\t0")):
            with self.assertRaises(ValueError):
                compat.parse(raw)


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Read only synthetic ELF/process fixtures; never contact a device."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import observe_active_everest as probe
from test_trace_stock_room_dispatch import synthetic_elf

BOOT="12345678-1234-1234-1234-123456789abc"
MAC="02:00:00:00:00:01"
IDENTITY=(BOOT,101,1234)
WINDOWS={"first":(0x1000,0x1010),"second":(0x1020,0x1030)}


def wire(blob,pid=101,ticks=1234):
    return (f"VIOMI-ELF-1\t{BOOT}\t{pid}\t{ticks}\t{len(blob)}\n".encode()
            +blob+f"\nVIOMI-ELF-END\t{BOOT}\t{pid}\t{ticks}\n".encode())


class EverestRuntimeTests(unittest.TestCase):
    def compare(self,first,second,stock=None):
        factory=synthetic_elf() if stock is None else stock
        with patch.object(probe.audit,"EXPECTED",probe.audit.sha(factory)), \
             patch.object(probe.audit,"WINDOWS",WINDOWS):
            r=probe.compare(first,second,factory,8.2)
        for key in ("writer_isolation_verified","runtime_writer_semantics_verified",
                    "firmware_map_write_authorized","navigation_authorized","binary_bytes_exported"):
            self.assertIs(r[key],False)
        self.assertNotIn(BOOT,repr(r))
        self.assertNotIn(probe.audit.sha(factory),repr(r))
        return r

    def test_exact_or_nonexecuted_section_differences(self):
        blob=synthetic_elf()
        first=(IDENTITY,blob)
        r=self.compare(first,first)
        self.assertTrue(r["factory_binary_byte_identical"])
        self.assertTrue(r["executable_load_segments_byte_identical_at_same_addresses"])
        self.assertEqual(r["stock_instruction_windows_match_count"],2)
        different=bytearray(blob)
        different[0x250]^=1
        second=(IDENTITY,bytes(different))
        r=self.compare(second,second)
        self.assertFalse(r["factory_binary_byte_identical"])
        self.assertTrue(r["executable_load_segments_byte_identical_at_same_addresses"])
        self.assertEqual(r["stock_instruction_windows_match_count"],2)
        different[0x108]^=1
        third=(IDENTITY,bytes(different))
        r=self.compare(third,third)
        self.assertFalse(r["executable_load_segments_byte_identical_at_same_addresses"])
        self.assertEqual(r["stock_instruction_windows_match_count"],1)

    def test_changing_identity_or_file_refuses_comparison(self):
        blob=synthetic_elf()
        first=(IDENTITY,blob)
        for second in (((BOOT,102,1234),blob),(IDENTITY,blob+b"x")):
            r=self.compare(first,second)
            self.assertIsNone(r["factory_binary_byte_identical"])
            self.assertIsNone(r["stock_instruction_windows_match_count"])
        with self.assertRaises(ValueError):
            probe.compare(first,first,blob,1)

    def test_bounded_wire_refuses_truncation_and_wrong_identity(self):
        blob=synthetic_elf()
        raw=wire(blob)
        self.assertEqual(probe.parse(raw),(IDENTITY,blob))
        for bad in (raw[:-1],raw+b"x",raw.replace(b"END\t"+BOOT.encode(),b"END\tother"),
                    wire(b"not ELF"+bytes(80)),raw.replace(b"\t101\t1234\t",b"\t0\t1234\t",1)):
            with self.subTest(length=len(bad)),self.assertRaises(ValueError):
                probe.parse(bad)
        with self.assertRaises(ValueError):
            probe.script("not a MAC")

    def test_fixed_shell_reads_only_chosen_executable_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ("proc/101","proc/sys/kernel/random","sys/class/net/wlan0","usr/bin"):
                (root/name).mkdir(parents=True)
            blob=synthetic_elf()
            exe=root/"usr/bin/everest-server"
            exe.write_bytes(blob)
            (root/"proc/101/exe").symlink_to(exe)
            (root/"proc/101/comm").write_text("everest-server\n")
            fields=["S","1"]+["0"]*17+["1234"]
            (root/"proc/101/stat").write_text("101 (everest-server) "+" ".join(fields)+"\n")
            (root/"proc/sys/kernel/random/boot_id").write_text(BOOT+"\n")
            (root/"sys/class/net/wlan0/address").write_text(MAC+"\n")
            script=probe.script(MAC).replace(b"cd /\n",b"").replace(b'[ "$(id -u)" = 0 ]\n',b"")
            def read():
                return subprocess.run(["sh","-s"],cwd=root,input=script,
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
            r=read()
            self.assertEqual(r.returncode,0,r.stderr.decode())
            self.assertEqual(probe.parse(r.stdout),(IDENTITY,blob))
            (root/"proc/102").mkdir()
            (root/"proc/102/comm").write_text("everest-server\n")
            self.assertNotEqual(read().returncode,0)
            self.assertEqual(exe.read_bytes(),blob)


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Independent synthetic ARM32 and Thumb encodings for PIC room-RPC xrefs.

Never reads an actual device, a user map or a private firmware binary.
Fixture is a fabricated ELF32 ARM based on explicit ELF and instruction bits;
the candidate-tracer is independent of test fixture encoding functions.
"""
from __future__ import annotations

from pathlib import Path
import struct
import unittest

import arm_relative_room_xrefs as xrefs
from trace_stock_room_dispatch import ELF32ARM
from test_trace_stock_room_dispatch import synthetic_elf


def _ror(value,rot):
    return ((value>>rot)|(value<<(32-rot)))&0xffffffff if rot else value


def _arm_adr(pc,target,rd=1):
    delta=target-(pc+8)
    for rotate in range(16):
        for imm8 in range(256):
            if _ror(imm8,rotate*2)==delta:
                # A32 ADD Rd, PC, #rotated_imm
                return 0xe28f0000|(rd<<12)|(rotate<<8)|imm8
    raise AssertionError("Synthetic ADR displacement not encodable")


def _movwide(high,reg,imm):
    return (0xe3400000 if high else 0xe3000000)|(
        ((imm>>12)&15)<<16)|(reg<<12)|(imm&0xfff)


def address_fixture():
    data=bytearray(synthetic_elf())
    # Move the synthetic rodata VA closer to Thumb16 ADR range, without
    # changing offsets or copying any vendor firmware.
    struct.pack_into("<8I",data,52+32,1,0x200,0x1400,0,0x80,0x80,4,0x100)

    # A32 relative literal load + ADD r0,PC,r0.
    struct.pack_into("<I",data,0x108,0xe59f0008)
    struct.pack_into("<I",data,0x10c,0xe08f0000)
    struct.pack_into("<I",data,0x118,0x1400-0x1014)

    # Thumb16 LDR r0,[PC,#16] -> absolute pointer pool; no A32 xref needed.
    struct.pack_into("<H",data,0x124,0x4804)
    struct.pack_into("<I",data,0x138,0x1400)

    # A32 direct ADR (ADD r1,PC,#rotated immediate) to source C-string.
    struct.pack_into("<I",data,0x130,_arm_adr(0x1030,0x1400))

    # A32 MOVW/MOVT r2,0x1400 across two instructions.
    struct.pack_into("<I",data,0x140,_movwide(False,2,0x1400))
    struct.pack_into("<I",data,0x144,_movwide(True,2,0))

    # T32 LDR.W r0,[PC,#12], then Thumb16 ADD r0,PC.
    struct.pack_into("<H",data,0x148,0xf8df)
    struct.pack_into("<H",data,0x14a,0x000c)
    struct.pack_into("<H",data,0x14c,0x4478)
    struct.pack_into("<I",data,0x158,0x1400-0x1050)

    # Thumb16 LDR r0,[PC,#8] + ADD r0,PC, with a relative literal.
    struct.pack_into("<H",data,0x150,0x4802)
    struct.pack_into("<H",data,0x152,0x4478)
    struct.pack_into("<I",data,0x15c,0x1400-0x1056)

    # Thumb16 ADR r0, #231*4 from aligned PC (0x1064) to 0x1400.
    struct.pack_into("<H",data,0x160,0xa0e7)

    # T32 LDR.W r0,[PC,#8] -> absolute pointer pool at 0x1074.
    struct.pack_into("<H",data,0x168,0xf8df)
    struct.pack_into("<H",data,0x16a,0x0008)
    struct.pack_into("<I",data,0x174,0x1400)
    return bytes(data)


class ARMRelativeReferenceTests(unittest.TestCase):
    def test_instruction_immediates_are_independently_decoded(self):
        self.assertEqual(xrefs.a32_adr(_arm_adr(0x1030,0x1400),0x1030),
                         (1,0x1400))
        self.assertEqual(xrefs.a32_mov_half(_movwide(False,2,0x1400)),
                         (False,2,0x1400))
        self.assertEqual(xrefs.a32_mov_half(_movwide(True,2,0)),
                         (True,2,0))
        self.assertEqual(xrefs.a32_literal_address(0xe59f0008,0x1008),
                         (0,0x1018))
        self.assertTrue(xrefs.a32_pc_register_add(0xe08f0000,0))
        self.assertEqual(xrefs._thumb16_adr(0xa0e7,0x1060),0x1400)
        self.assertEqual(xrefs._thumb16_ldr(0x4802,0x1050),
                         (0,0x105c))
        self.assertTrue(xrefs._thumb16_add_pc(0x4478,0))
        self.assertEqual(xrefs._thumb32_ldr(0xf8df,0x0008,0x1068),
                         (0,0x1074))

    def test_native_pic_xrefs_eight_inert_candidate_kinds(self):
        elf=ELF32ARM(address_fixture())
        self.assertEqual(elf.exact_literals("arrange_room"),[0x1400])
        self.assertEqual(elf.literal_pointer_locations([0x1400]),
                         [0x1038,0x1074])
        hits=xrefs.matching_sites(elf,{0x1400})
        expectations={
            "a32_adr":0x1030,
            "a32_ldr_add_pc":0x1008,
            "a32_movw_movt":0x1040,
            "thumb16_adr":0x1060,
            "thumb16_ldr_pointer":0x1024,
            "thumb16_ldr_add_pc":0x1050,
            "thumb32_ldr_pointer":0x1068,
            "thumb32_ldr_add_pc":0x1048,
        }
        for kind,site in expectations.items():
            with self.subTest(kind=kind):
                self.assertIn((site,0x1400),hits[kind])
        report=xrefs.report(elf)
        self.assertEqual(report["format"],"viomi-v8-static-arm-relative-xrefs-v1")
        for kind in expectations:
            self.assertGreaterEqual(
                report["token_evidence"]["arrange_room"]
                     ["candidate_addressing"][kind],1)
        self.assertFalse(report["native_rpc_dispatch_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertEqual(report["robot_commands"],0)
        self.assertNotIn("private",repr(report))

    def test_missing_string_and_unrelated_adr_do_not_claim_dispatch(self):
        elf=ELF32ARM(address_fixture())
        allhits=xrefs.matching_sites(elf,{0xdeadbeef})
        self.assertFalse(any(allhits.values()))
        self.assertFalse(xrefs.matching_sites(elf,set())["a32_adr"])
        changed=bytearray(address_fixture())
        changed[0x200:0x200+len(b"arrange_room")]=b"notarrange00"
        changed=bytes(changed)
        other=ELF32ARM(changed)
        self.assertEqual(other.exact_literals("arrange_room"),[])
        self.assertFalse(any(xrefs.matching_sites(other,set(
            other.exact_literals("arrange_room"))).values()))

    def test_invalid_non_pc_arm_adr_and_unaligned_thumb_rejected(self):
        self.assertIsNone(xrefs.a32_adr(0xe2811004,0x1000))
        self.assertIsNone(xrefs.a32_literal_address(0xe5900000,0x1000))
        self.assertIsNone(xrefs.a32_pc_register_add(0xe0812003,0))
        self.assertIsNone(xrefs._thumb16_adr(0x7800,0x1000))
        self.assertFalse(xrefs._thumb16_add_pc(0x4478,1))
        self.assertIsNone(xrefs._thumb32_ldr(0xf8df,0xf000,0x1000))

    def test_bounds_and_empty_elf_have_no_candidates(self):
        elf=ELF32ARM(address_fixture())
        self.assertIsNone(xrefs.va_bytes(elf,0x0,4))
        self.assertIsNone(xrefs.va_bytes(elf,0x107f,4))
        with self.assertRaises((ValueError,TypeError)):
            xrefs.matching_sites(elf,{0x2000,object()})
        with self.assertRaises((ValueError,TypeError)):
            xrefs.matching_sites(elf,{42}*1000)
        with self.assertRaises((ValueError,TypeError)):
            xrefs.matching_sites(elf,{2**64})

    def test_no_device_or_network_write_capability(self):
        src=Path(xrefs.__file__).read_text()
        for forbidden in ("subprocess","paramiko","import socket",
                          "urllib.request","requests.get","set_map(",
                          "sendCommand(","os.replace(","shutil.copy","mkfs",
                          "vacuum.start"):
            self.assertNotIn(forbidden,src)


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Independent synthetic ELF32 ARM fixture for Viomi stock RPC xref parser.

Builds its own ELF header, load segments, sections, symbols, A32 PC-relative
LDR instructions, an A32 direct BL, and NUL-terminated method names.
No vendor ELF, private map, robot or firmware process is used by tests.
"""
from __future__ import annotations

from pathlib import Path
import struct
import unittest

import trace_stock_room_dispatch as audit


def synthetic_elf(*,renamed=False,broken_pointer=False,thumb=False):
    data=bytearray(0x700)
    # ELF32, little-endian, EABI ARM executable, two mapped load segments.
    ident=b"\x7fELF\x01\x01\x01"+b"\x00"*9
    header=struct.pack(
        "<16sHHIIIIIHHHHHH",
        ident,2,40,1,0x1000,52,0x520,0,
        52,32,2,40,6,5)
    data[:52]=header
    for i,(off,addr,flags) in enumerate(((0x100,0x1000,5),(0x200,0x2000,4))):
        struct.pack_into("<8I",data,52+i*32,1,off,addr,0,0x80,0x80,flags,0x100)
    # A32 LDR r0, [PC, #8] at VA 0x1008 = reads VA 0x1018.
    # A32 BL 0x1030 at VA 0x100C, a call site near the method reference.
    struct.pack_into("<I",data,0x108,0xe59f0008)
    struct.pack_into("<I",data,0x10c,0xeb000007) # PC 0x1014 + 0x1C=0x1030
    struct.pack_into("<I",data,0x118,0x2200 if broken_pointer else 0x2000)
    # Independent second LDR reference to rename_room in same function.
    struct.pack_into("<I",data,0x124,0xe59f0000)
    struct.pack_into("<I",data,0x12c,0x200d)
    # Non-executable stub at 0x1030 populated with BX LR (ARM return).
    struct.pack_into("<I",data,0x130,0xe12fff1e)

    string=b"prefix_arrange_room_suffix\0" if renamed else b"arrange_room\0"
    data[0x200:0x200+len(string)]=string
    if not renamed:
        data[0x20d:0x20d+len(b"rename_room\0")]=b"rename_room\0"
    else:
        data[0x245:0x245+len(b"rename_room\0")]=b"rename_room\0"

    names=[b"_ZN13CMiioParseBuf9parseDataEv",
           b"_ZN13CMiioParseBuf20paraseArrangeRoomReqEv",
           b"_ZN13CMiioParseBuf19parseRenameRoomReqEv"]
    table=b"\x00"
    positions=[]
    for name in names:
        positions.append(len(table))
        table+=name+b"\x00"
    data[0x300:0x300+len(table)]=table
    # ELF32 symtab: null, A32 function around literal, dispatcher, rename.
    symbols=[(0,0,0,0,0,0),
             (positions[0],0x1000,0x30,0x12,0,1),
             (positions[1],0x1030,0x20,0x12,0,1),
             (positions[2],0x1050,0x10,0x12,0,1)]
    for i,sym in enumerate(symbols):
        struct.pack_into("<IIIBBH",data,0x380+i*16,*sym)
    shstr=b"\0.text\0.rodata\0.strtab\0.symtab\0.shstrtab\0"
    data[0x480:0x480+len(shstr)]=shstr
    labels={b".text":1,b".rodata":7,b".strtab":15,b".symtab":23,b".shstrtab":31}
    sections=[
        (0,0,0,0,0,0,0,0,0,0),
        (labels[b".text"],1,6,0x1000,0x100,0x80,0,0,4,0),
        (labels[b".rodata"],1,2,0x2000,0x200,0x80,0,0,1,0),
        (labels[b".strtab"],3,0,0,0x300,len(table),0,0,1,0),
        (labels[b".symtab"],2,0,0,0x380,16*len(symbols),3,1,4,16),
        (labels[b".shstrtab"],3,0,0,0x480,len(shstr),0,0,1,0),
    ]
    for i,section in enumerate(sections):
        struct.pack_into("<10I",data,0x520+i*40,*section)
    return bytes(data)


class ELFRoomDispatchTest(unittest.TestCase):
    def test_exact_string_pointer_arm_literal_and_branch_are_connected(self):
        blob=synthetic_elf()
        elf=audit.ELF32ARM(blob)
        self.assertEqual(len(elf.segments),2)
        self.assertEqual(elf.exact_literals("arrange_room"),[0x2000])
        self.assertEqual(elf.exact_literals("rename_room"),[0x200d])
        self.assertIn(0x1018,elf.literal_pointer_locations([0x2000]))
        self.assertIn(0x1008,[x["site"] for x in elf.a32_sites([0x1018])])
        report=audit.static_report(blob,"RobotApp")
        arrange=report["method_evidence"]["arrange_room"]
        self.assertEqual(arrange["exact_nul_literals"],1)
        self.assertEqual(arrange["elf_pointer_reference_count"],1)
        self.assertEqual(arrange["a32_pc_literal_load_sites"],1)
        self.assertEqual(arrange["nearby_direct_bl_targets"],1)
        self.assertEqual(arrange["factory_elf_a32_xref_addresses"],["0x1008"])
        self.assertTrue(any("parseData" in v for v in arrange["xref_owner_functions"]))
        self.assertTrue(any("ArrangeRoom" in v["name"]
                            for v in report["candidate_room_map_symbols"]))
        self.assertFalse(report["native_rpc_dispatch_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertEqual(report["robot_commands"],0)

    def test_rename_literal_site_is_independent(self):
        report=audit.static_report(synthetic_elf(),"RobotApp")
        item=report["method_evidence"]["rename_room"]
        self.assertEqual(item["exact_nul_literals"],1)
        self.assertEqual(item["elf_pointer_reference_count"],1)
        self.assertEqual(item["a32_pc_literal_load_sites"],1)
        self.assertIn("0x1024",item["factory_elf_a32_xref_addresses"])

    def test_only_string_literal_cannot_claim_dispatch(self):
        blob=synthetic_elf(broken_pointer=True)
        report=audit.static_report(blob,"everest-server")
        item=report["method_evidence"]["arrange_room"]
        self.assertEqual(item["exact_nul_literals"],1)
        self.assertEqual(item["elf_pointer_reference_count"],0)
        self.assertEqual(item["a32_pc_literal_load_sites"],0)
        self.assertFalse(report["native_rpc_dispatch_verified"])

    def test_partial_word_is_not_a_method_literal(self):
        report=audit.static_report(synthetic_elf(renamed=True),"RobotApp")
        self.assertEqual(report["method_evidence"]["arrange_room"]["exact_nul_literals"],0)
        self.assertEqual(report["method_evidence"]["arrange_room"]["a32_pc_literal_load_sites"],0)

    def test_reject_elf64_wrong_machine_and_bad_headers(self):
        original=bytearray(synthetic_elf())
        bads=[]
        wrong=original.copy();wrong[4]=2;bads.append(bytes(wrong))
        wrong=original.copy();struct.pack_into("<H",wrong,18,62);bads.append(bytes(wrong))
        wrong=original.copy();struct.pack_into("<I",wrong,32,0xfffffff0);bads.append(bytes(wrong))
        wrong=original.copy();struct.pack_into("<I",wrong,28,0xfffffff0);bads.append(bytes(wrong))
        bads.extend((bytes(original[:-300]),b"garbage",bytes(original)+b"0"*audit.MAX_BINARY))
        for bad in bads:
            with self.subTest(length=len(bad)):
                with self.assertRaises((ValueError,TypeError,struct.error)):
                    audit.ELF32ARM(bad)

    def test_public_elf_header_diagnostics_without_private_bytes(self):
        blob=synthetic_elf()
        d=audit.diagnostic_header(blob)
        self.assertEqual(d["reason"],"eligible_arm32")
        self.assertEqual(d["class"],"ELF32")
        self.assertEqual(d["byte_order"],"little")
        self.assertEqual(d["machine"],40)
        self.assertEqual(d["elf_type"],2)
        self.assertEqual(d["phnum"],2)
        self.assertEqual(d["shnum"],6)
        self.assertNotIn("arrange_room",str(d))
        wrong=bytearray(blob)
        struct.pack_into("<H",wrong,18,62)
        d=audit.diagnostic_header(bytes(wrong))
        self.assertEqual(d["machine"],62)
        self.assertEqual(d["reason"],"requires_a_different_elf_decoder")
        self.assertEqual(audit.diagnostic_header(b"bad")["reason"],
                         "not_elf_or_too_short")

    def test_stripped_elf_without_section_table_can_still_trace_a32(self):
        data=bytearray(synthetic_elf())
        # Firmware occasionally removes the section table after strip.
        # PT_LOAD segments and literal references remain authoritative.
        struct.pack_into("<I",data,32,0)
        struct.pack_into("<H",data,46,0)
        struct.pack_into("<H",data,48,0)
        parsed=audit.static_report(bytes(data),"RobotApp")
        self.assertFalse(parsed["symbols_available"])
        self.assertEqual(parsed["method_evidence"]["arrange_room"]
                         ["a32_pc_literal_load_sites"],1)
        self.assertFalse(parsed["native_rpc_dispatch_verified"])

    def test_zero_examined_binaries_is_not_a_successful_audit(self):
        from unittest.mock import patch
        with patch.object(audit,"run",return_value={
                "format":audit.FORMAT,"elf_programs_inspected":0}):
            with patch("sys.argv",["trace_stock_room_dispatch.py"]):
                self.assertEqual(audit.main(),2)
        with patch.object(audit,"run",return_value={
                "format":audit.FORMAT,"elf_programs_inspected":2}):
            with patch("sys.argv",["trace_stock_room_dispatch.py"]):
                self.assertEqual(audit.main(),0)

    def test_no_external_process_execution_or_robot_calls(self):
        source=Path(audit.__file__).read_text()
        for bad in ("sendCommand(","raw_command(","miot.call_action",
                    "shell_command","vacuum.start",
                    "os.replace(","shutil.copy","mkfs","adb shell"):
            self.assertNotIn(bad,source)
        self.assertNotIn('add_argument("--apply"',source)


if __name__=="__main__":
    unittest.main()

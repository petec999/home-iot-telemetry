#!/usr/bin/env python3
"""Independent synthetic ARM32 ELF linking room RPC dispatch to JSON keys.

All branch opcodes, ELF headers, key data and MOVW/MOVT instructions are
fabricated from primitives here, NOT created with production parser helpers.
This tests static analysis, not a working robot command or vendor firmware.
"""
from __future__ import annotations

from pathlib import Path
import struct
import unittest

import arm_room_parser_contract as analysis
from trace_stock_room_dispatch import ELF32ARM


def movwide(high,reg,target):
    # Independent A32 MOVW/MOVT fixture encoder: MOVT loads the *high*
    # 16-bit halfword of a full 32-bit pointer, not the low halfword.
    half=(target>>16)&0xffff if high else target&0xffff
    return (0xe3400000 if high else 0xe3000000)|(
       (((half>>12)&15)<<16)|(reg<<12)|(half&0xfff))


def bl(pc,target):
    delta=target-(pc+8)
    assert delta%4==0 and -(1<<25)<=delta<1<<25
    return 0xeb000000|((delta>>2)&0xffffff)


def bne(pc,target):
    delta=target-(pc+8)
    assert delta%4==0
    return 0x1a000000|((delta>>2)&0xffffff)


def synthetic_dispatch():
    blob=bytearray(0x800)
    header=struct.pack(
        "<16sHHIIIIIHHHHHH",
        b"\x7fELF\x01\x01\x01"+b"\x00"*9,
        2,40,1,0x1000,52,0,0,52,32,2,0,0,0)
    blob[:52]=header
    for i,rec in enumerate((
        (1,0x100,0x1000,0,0x200,0x200,5,0x100),
        (1,0x500,0x2000,0,0x100,0x100,4,0x100),
    )):
        struct.pack_into("<8I",blob,52+i*32,*rec)

    values={
        "map_plan":0x2000,"arrange_room":0x2010,"rename_room":0x2020,
        "mapID":0x2040,"roomID":0x204a,"pointArr":0x2053,
        "roomArr":0x205d,"lang":0x2068,"type":0x2070,
        "name":0x2078,
    }
    for key,va in values.items():
        name=key.encode("ascii")+b"\0"
        offset=0x500+(va-0x2000)
        blob[offset:offset+len(name)]=name

    # Three parallel command cases recognized by identical strcmp-like BL.
    cases=(
        ("map_plan",0x1010,0x1140),
        ("arrange_room",0x1070,0x1160),
        ("rename_room",0x10d0,0x11a0),
    )
    for name,site,parser in cases:
        pointer=values[name]
        struct.pack_into("<I",blob,0x100+site-0x1000,movwide(False,0,pointer))
        struct.pack_into("<I",blob,0x100+site-0x1000+4,movwide(True,0,pointer))
        struct.pack_into("<I",blob,0x100+site-0x1000+12,bl(site+12,0x1150))
        struct.pack_into("<I",blob,0x100+site-0x1000+20,bne(site+20,site+56))
        struct.pack_into("<I",blob,0x100+site-0x1000+48,bl(site+48,parser))

    for pc,name in (
        (0x1168,"mapID"),(0x1170,"roomID"),(0x1178,"pointArr"),
        (0x1180,"roomArr"),(0x1188,"lang"),(0x1190,"type")):
        offset=0x100+pc-0x1000
        struct.pack_into("<I",blob,offset,movwide(False,2,values[name]))
        struct.pack_into("<I",blob,offset+4,movwide(True,2,values[name]))
    return bytes(blob)


def spaced_json_access_fixture():
    data=bytearray(synthetic_dispatch())
    # Enlarge only the synthetic executable segment; no hardware ELF.
    struct.pack_into("<8I",data,52,1,0x100,0x1000,0,
                     0x300,0x300,5,0x100)
    # Rename parser lies after six independent JSON key read sequences.
    struct.pack_into("<I",data,0x100+(0x10d0+48)-0x1000,
                     bl(0x1100,0x1220))
    for pc in range(0x1168,0x119c,4):
        struct.pack_into("<I",data,0x100+pc-0x1000,0)
    entries=(("mapID",0x1168,0x2040),
             ("type",0x1180,0x2070),
             ("roomID",0x1198,0x204a),
             ("lang",0x11b0,0x2068),
             ("pointArr",0x11c8,0x2053),
             ("roomArr",0x11e0,0x205d))
    for _,pc,pointer in entries:
        base=0x100+pc-0x1000
        struct.pack_into("<I",data,base,movwide(False,2,pointer))
        struct.pack_into("<I",data,base+4,movwide(True,2,pointer))
        struct.pack_into("<I",data,base+12,bl(pc+12,0x1130))
    return bytes(data)


class StaticVendorParserTests(unittest.TestCase):
    def test_control_map_plan_and_room_dispatch_are_correlated(self):
        elf=ELF32ARM(synthetic_dispatch())
        report=analysis.analyze(elf)
        self.assertTrue(report["same_comparator_in_three_command_cases"])
        self.assertTrue(report["same_dispatch_block_shape"])
        self.assertEqual(report["validated_control_case"],"map_plan")
        self.assertEqual(report["dispatch_cases"]["map_plan"]
                         ["candidate_parser_entry"],"0x1140")
        self.assertEqual(report["dispatch_cases"]["arrange_room"]
                         ["candidate_parser_entry"],"0x1160")
        self.assertEqual(report["dispatch_cases"]["rename_room"]
                         ["candidate_parser_entry"],"0x11a0")
        region=report["arrange_parser_span"]
        self.assertEqual(region["start"],"0x1160")
        self.assertEqual(region["end_upper_bound"],"0x11a0")
        self.assertEqual(region["bytes"],64)
        for key in ("mapID","roomID","pointArr","roomArr","lang","type"):
            with self.subTest(key=key):
                self.assertEqual(region["known_key_references"][key]["count"],1)
        self.assertNotIn("mapId",region["known_key_references"])
        self.assertNotIn("roomId",region["known_key_references"])
        self.assertFalse(report["parser_function_exact_bounds_confirmed"])
        self.assertFalse(report["native_rpc_runtime_dispatch_confirmed"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertEqual(report["robot_commands"],0)

    def test_differing_comparator_or_missing_method_refuses(self):
        baseline=bytearray(synthetic_dispatch())
        broken=baseline.copy()
        # One method compares against a different function.
        pos=0x100+(0x1070+12)-0x1000
        struct.pack_into("<I",broken,pos,bl(0x107c,0x1180))
        with self.assertRaises((ValueError,TypeError)):
            analysis.analyze(ELF32ARM(bytes(broken)))
        missing=baseline.copy()
        missing[0x500+0x10:0x500+0x10+12]=b"not_arrange!"
        with self.assertRaises((ValueError,TypeError)):
            analysis.analyze(ELF32ARM(bytes(missing)))

    def test_six_json_field_key_loads_share_same_real_bl_target(self):
        blob=spaced_json_access_fixture()
        report=analysis.analyze(ELF32ARM(blob))
        span=report["arrange_parser_span"]
        self.assertTrue(span["all_six_key_accessors_share_one_direct_bl_target"])
        self.assertEqual(span["shared_key_accessor_target"],"0x1130")
        self.assertEqual(len(span["key_accessor_calls"]),6)
        for key in ("mapID","type","roomID","lang","pointArr","roomArr"):
            with self.subTest(key=key):
                self.assertIn(key,span["key_accessor_calls"])
        self.assertFalse(span["json_field_value_types_verified"])
        self.assertFalse(report["native_rpc_runtime_dispatch_confirmed"])

    def test_unknown_parser_key_is_not_echoed(self):
        blob=bytearray(synthetic_dispatch())
        # This token is NOT in the allowlist even when used in vendor code.
        unknown=b"/private/hardware/secret/token\0"
        blob[0x500+0x90:0x500+0x90+len(unknown)]=unknown
        report=analysis.analyze(ELF32ARM(bytes(blob)))
        self.assertNotIn("secret",repr(report))
        self.assertNotIn("/private",repr(report))
        self.assertTrue(report["arrange_parser_span"]
                        ["unknown_vendor_keys_suppressed"])

    def test_refuse_parser_outside_code_and_truncated_bound(self):
        blob=bytearray(synthetic_dispatch())
        pos=0x100+(0x1070+48)-0x1000
        struct.pack_into("<I",blob,pos,bl(0x10a0,0x2020))
        with self.assertRaises((ValueError,TypeError)):
            analysis.analyze(ELF32ARM(bytes(blob)))

    def test_no_device_or_write_capability(self):
        source=Path(analysis.__file__).read_text()
        for bad in ("subprocess","paramiko","urllib.request",
                    "import socket","sendCommand(","raw_command(",
                    "vacuum.start","os.replace(","shutil.copy","mkfs",
                    "adb shell"):
            self.assertNotIn(bad,source)


if __name__=="__main__":
    unittest.main()

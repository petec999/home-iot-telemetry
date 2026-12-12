#!/usr/bin/env python3
"""Independent synthetic ARM32 rename span and relocation evidence."""
import struct
import unittest
from test_arm_room_parser_contract import spaced_json_access_fixture,movwide,bl
from trace_stock_room_dispatch import ELF32ARM
import arm_room_rename_contract as audit


def fixture():
    raw=bytearray(spaced_json_access_fixture())
    struct.pack_into("<8I",raw,52,1,0x100,0x1000,0,0x400,0x400,5,0x100)
    def put(pc,v):
        struct.pack_into("<I",raw,0x100+pc-0x1000,v)
    raw[0x580:0x58b]=b"set_newmap\0"
    put(0x1300,movwide(False,0,0x2080))
    put(0x1304,movwide(True,0,0x2080))
    put(0x130c,bl(0x130c,0x1150))
    put(0x1330,bl(0x1330,0x1280))
    for pc,i in ((0x1220,0),(0x1228,1),(0x1230,2),(0x1238,3)):
        put(pc,0xe3a01000|i)
        put(pc+4,bl(pc+4,0x1130))
    # Three exact instructions for a classic PLT slot.
    put(0x12a0,0xe28fc000)
    put(0x12a4,0xe28cc020)
    put(0x12a8,0xe5bcf010)
    return bytes(raw)


class RenameContractTests(unittest.TestCase):
    def test_bounded_rename_call_sites_and_register_setups(self):
        r=audit.analyze(ELF32ARM(fixture()))
        self.assertEqual(r["rename_entry"],"0x1220")
        self.assertEqual(r["next_parser_upper_bound"],"0x1280")
        self.assertEqual(r["direct_calls_total"],4)
        self.assertEqual([x["nearby_small_immediate_register_assignments"]["r1"]
                          for x in r["call_sites"]],[0,1,2,3])
        self.assertTrue(all(x["also_called_in_arrange_span"] for x in r["call_sites"]))
        self.assertFalse(r["rename_array_shape_verified"])
        self.assertFalse(r["argument_register_semantics_verified"])
        self.assertFalse(r["firmware_map_write_authorized"])

    def test_classic_plt_and_unknown_code(self):
        elf=ELF32ARM(fixture())
        self.assertEqual(audit._plt_slot(elf,0x12a0),0x12d8)
        self.assertIsNone(audit._plt_slot(elf,0x1220))
        self.assertEqual(audit._imports(elf),{})

    def test_wrong_dispatch_bound_refused(self):
        raw=bytearray(fixture())
        struct.pack_into("<I",raw,0x100+0x1330-0x1000,bl(0x1330,0x1160))
        with self.assertRaises(ValueError):
            audit.analyze(ELF32ARM(bytes(raw)))

if __name__=="__main__":
    unittest.main()

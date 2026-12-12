#!/usr/bin/env python3
"""Synthetic sectionless dynamic ELF and unwind-interval tests."""
import struct
import unittest
from test_arm_everest_dynamic_imports import fixture
from test_arm_room_parser_contract import bl
from trace_stock_room_dispatch import ELF32ARM
import arm_everest_dynamic_imports as dynamic
import arm_everest_storage_calls as audit

def make(*,bad_order=False):
    raw=bytearray(fixture(duplicate=True).raw)
    # Fourth PHDR: file-backed EHABI index (three entries).
    struct.pack_into("<H",raw,44,4)
    struct.pack_into("<8I",raw,148,audit.PT_ARM_EXIDX,0x700,0x2300,0,24,24,4,4)
    starts=(0x1100,0x1140,0x1180) if not bad_order else (0x1140,0x1100,0x1180)
    for i,start in enumerate(starts):
        struct.pack_into("<II",raw,0x700+8*i,(start-(0x2300+8*i))&0x7fffffff,1)
    # Two distinct imports and classic relocation-bound PLT stubs.
    strings=b"\0fopen\0fwrite\0"
    raw[0x580:0x580+len(strings)]=strings
    struct.pack_into("<I",raw,0x414,len(strings))
    struct.pack_into("<I",raw,0x608,0x2144)
    struct.pack_into("<III",raw,0x10c,0xe28fc000,0xe28cca01,0xe5bcf130)
    for pc,dest in ((0x1104,0x1140),(0x1108,0x1000),(0x1144,0x100c)):
        struct.pack_into("<I",raw,0x100+pc-0x1000,bl(pc,dest))
    return ELF32ARM(bytes(raw))

class StorageCallTests(unittest.TestCase):
    def test_prel31_and_interval_boundaries(self):
        self.assertEqual(audit.prel31(0x7ffffffc,0x1000),0xffc)
        self.assertEqual(audit.prel31(4,0x1000),0x1004)
        elf=make()
        report,index=audit.unwind_index(elf)
        self.assertEqual(report["status"],"parsed_pt_arm_exidx")
        self.assertEqual(index.interval(elf,0x1104),(0x1100,0x1140,1))
        self.assertEqual(index.interval(elf,0x1140),(0x1140,0x1180,1))
        self.assertIsNone(index.interval(elf,0x1180))
        self.assertFalse(report["exact_function_bounds_verified"])
        with self.assertRaises(ValueError):
            audit.unwind_index(make(bad_order=True))

    def test_relocation_and_two_interval_storage_paths(self):
        elf=make()
        _,slots=dynamic.import_slots(elf)
        self.assertEqual(slots,{0x2140:"fopen",0x2144:"fwrite"})
        imports=audit.plt_imports(elf,slots)
        self.assertEqual(imports,{0x1000:"fopen",0x100c:"fwrite"})
        _,index=audit.unwind_index(elf)
        result=audit.collect(elf,index,imports,{"test_anchor":0x1104})
        inv={r["import"]:r for r in result["import_inventory"]}
        self.assertEqual(inv["fopen"]["direct_bl_word_count"],1)
        self.assertEqual(inv["fwrite"]["direct_bl_word_count"],1)
        paths=result["anchor_correlations"]["test_anchor"]["direct_or_nearby_interval_storage_paths"]
        self.assertEqual([x["import"] for x in paths],["fopen","fwrite"])
        self.assertEqual(paths[1]["interval_chain"],["0x1100","0x1140"])
        self.assertEqual(paths[1]["direct_bl_edge_sites"],["0x1104"])
        self.assertFalse(result["runtime_reachability_verified"])

    def test_no_unwind_keeps_import_counts_without_guessing_owner(self):
        elf=make()
        _,slots=dynamic.import_slots(elf)
        result=audit.collect(elf,audit.UnwindIndex(()),audit.plt_imports(elf,slots),{"anchor":0x1104})
        self.assertEqual(result["selected_import_count"],2)
        self.assertIsNone(result["anchor_correlations"]["anchor"]["unwind_interval"])
        self.assertEqual(result["anchor_correlations"]["anchor"]["direct_or_nearby_interval_storage_paths"],[])
        self.assertEqual(audit.unwind_index(fixture())[0]["status"],"no_pt_arm_exidx")

    def test_categories_do_not_guess_write_mode(self):
        self.assertEqual(audit.classify("system"),"shell_call_unknown_argument")
        self.assertEqual(audit.classify("fopen"),"file_open_or_metadata_candidate")
        self.assertEqual(audit.classify("_ZN4mrpt5utils17CFileOutputStreamC1Ev"),"mrpt_file_output_stream")
        self.assertEqual(audit.classify("_ZN4mrpt5utils7CStream11WriteObjectEv"),"mrpt_object_write_candidate")
        self.assertIsNone(audit.classify("_Znwj"))

if __name__=="__main__":
    unittest.main()

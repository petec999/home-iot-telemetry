#!/usr/bin/env python3
"""Independent synthetic ARM and relocation fixtures, no device access."""
import struct
import unittest
from unittest.mock import patch

import observe_runtime_checkpoint_binding as probe
from test_arm_checkpoint_calls import synthetic
from test_arm_everest_dynamic_imports import fixture


class RuntimeCheckpointBindingTests(unittest.TestCase):
    def test_exact_operands_and_literal_reference(self):
        elf=probe.ELF32ARM(synthetic())
        self.assertTrue(probe.literal_pair(elf,0x1034,1,{0x2030}))
        self.assertFalse(probe.literal_pair(elf,0x1034,2,{0x2030}))
        self.assertFalse(probe.literal_pair(elf,0x1034,1,{0x2000}))
        self.assertFalse(probe.literal_pair(elf,0x3000,1,{0x2030}))
        self.assertEqual(probe.branch_target(elf,0x100c),0x1030)
        self.assertIsNone(probe.branch_target(elf,0x1030))
        self.assertTrue(probe.match_word(elf,0x1008,0xe59f0008))
        self.assertFalse(probe.match_word(elf,0x2000,probe.relative.u32(elf,0x2000)))

    def test_add_checks_semantics_not_one_encoding(self):
        for word in (0xe2841e2c,0xe2841d0b):
            self.assertTrue(probe.match_add(word,1,4,0x2c0))
        for word in (0xe2941e2c,0xe2842e2c,0xe2851e2c,
                     0x02841e2c,0xe2441e2c,0xe2841e2d,None):
            self.assertFalse(probe.match_add(word,1,4,0x2c0))

    def test_import_must_be_relocation_bound(self):
        raw=bytearray(fixture().raw)
        struct.pack_into("<I",raw,0x200,
                         0xeb000000 | (((0x1000-0x1108)//4)&0xffffff))
        elf=probe.ELF32ARM(bytes(raw))
        _,slots=probe.dynamic.import_slots(elf)
        self.assertTrue(probe.match_import(elf,slots,0x1100,("_Znwj",)))
        self.assertFalse(probe.match_import(elf,{},0x1100,("_Znwj",)))
        self.assertFalse(probe.match_import(elf,slots,0x1100,("fopen",)))
        self.assertFalse(probe.match_import(elf,slots,0x1104,("_Znwj",)))

    def test_unknown_build_is_reported_not_assumed(self):
        result=probe.analyze(synthetic())
        self.assertEqual(result["matched_anchor_count"],0)
        self.assertGreater(result["total_anchor_count"],50)
        self.assertFalse(result["runtime_specific_checkpoint_anchors_match"])
        self.assertFalse(result["runtime_catalogue_candidate_anchors_match"])
        self.assertIsNone(result["common_writer_direct_bl_to_catalogue_candidate"])
        self.assertFalse(result["full_register_dataflow_verified"])
        self.assertFalse(result["runtime_writer_semantics_verified"])
        self.assertFalse(result["firmware_map_write_authorized"])
        self.assertFalse(result["navigation_authorized"])
        self.assertNotIn("words_le_hex",repr(result))

    def test_group_failures_and_bounded_direct_edge_scan(self):
        self.assertEqual(probe.report_checks({"yes":True,"no":False}),
                         {"checked":2,"matched":1,"all_match":False,
                          "failed_labels":["no"]})
        self.assertFalse(probe.report_checks({})["all_match"])
        with patch.object(probe,"WRITER",(0x1000,0x1020)), \
             patch.object(probe,"CATALOGUE",(0x1030,0x1040)):
            r=probe.analyze(synthetic())
        self.assertTrue(r["common_writer_bounded_bl_scan_available"])
        self.assertTrue(r["common_writer_direct_bl_to_catalogue_candidate"])
        self.assertFalse(r["writer_isolation_verified"])
        self.assertFalse(r["binary_bytes_exported"])


    def test_exact_store_decode_and_bounded_search(self):
        for word,expected in (
                (0xe584306c,(4,3,0x6c)),(0xe5842084,(4,2,0x84)),
                (0xe5042084,(4,2,-0x84)),(0xe594306c,None),
                (0xe5c4306c,None),(0xe5a4306c,None),(0x0584306c,None),
                (0xe584f06c,None),(None,None)):
            self.assertEqual(probe.decode_store(word),expected)
        raw=bytearray(synthetic())
        struct.pack_into("<II",raw,0x100,0xe584306c,0xe5842084)
        elf=probe.ELF32ARM(bytes(raw))
        result=probe.store_candidates(elf,0x1000,0x1008)
        self.assertEqual(result,[
            {"site":"0x1000","base_register":4,"source_register":3,"field_offset":0x6c},
            {"site":"0x1004","base_register":4,"source_register":2,"field_offset":0x84}])
        self.assertEqual(probe.store_candidates(elf,0x2000,0x2008),[])
        for start,end in ((0x1001,0x1008),(0x1000,0x1104),(0x1000,0x1000)):
            with self.assertRaises(ValueError):
                probe.store_candidates(elf,start,end)

    def test_actual_loader_equality_is_not_original_anchor_pass(self):
        elf=probe.ELF32ARM(synthetic())
        sites=(probe.EDGES["finished_loader_to_common"][0],
               probe.EDGES["unfinished_loader_to_common"][0])
        for a,b,shared in ((0x4f1f8c,0x4f1f8c,True),
                            (0x4f1f8c,0x4f1f90,False),
                            (None,None,False),(0x4f1f8c,None,False)):
            def direct(e,pc):
                return {sites[0]:a,sites[1]:b}.get(pc)
            with patch.object(probe,"branch_target",side_effect=direct):
                r=probe.resolve_v2_gaps(elf,{})
            self.assertIs(r["same_direct_loader_target_observed"],shared)
            self.assertEqual(r["loader_actual_direct_targets"],{
                "finished_loader_to_common":hex(a) if a is not None else None,
                "unfinished_loader_to_common":hex(b) if b is not None else None})
            self.assertTrue(r["original_v2_mismatches_not_reclassified_as_pass"])
            self.assertFalse(r["full_register_dataflow_verified"])
            self.assertFalse(r["exact_function_bounds_verified"])

    def test_bounded_import_inventory_uses_only_fixed_roles(self):
        raw=bytearray(fixture().raw)
        struct.pack_into("<I",raw,0x200,
                         0xeb000000 | (((0x1000-0x1108)//4)&0xffffff))
        elf=probe.ELF32ARM(bytes(raw))
        _,slots=probe.dynamic.import_slots(elf)
        self.assertEqual(probe.import_role(elf,slots,0x1000),"other_relocation_bound_import")
        self.assertEqual(probe.import_role(elf,{},0x1000),"unresolved_plt")
        self.assertEqual(probe.import_role(elf,slots,None),"no_unconditional_direct_bl")
        # Replace only the relocation table's symbol in this synthetic test.
        mapped={slot:"_ZN4mrpt5utils7CStream10ReadObjectEv" for slot in slots}
        self.assertEqual(probe.import_role(elf,mapped,0x1000),"read_object")
        row=probe.nearby_calls(elf,mapped,0x1100,0x1104)
        self.assertEqual(row["role_counts"],{"read_object":1})
        self.assertEqual(row["selected_sites"],[{"site":"0x1100","role":"read_object"}])
        self.assertFalse(row["exact_function_bounds_verified"])
        self.assertNotIn("_ZN",repr(row))
        with self.assertRaises(ValueError):
            probe.nearby_calls(elf,slots,0x1000,0x1c04)


if __name__=="__main__":
    unittest.main()

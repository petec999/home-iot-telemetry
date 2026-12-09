#!/usr/bin/env python3
"""Synthetic end-to-end OFFLINE MRPT/3i research readiness, no robot writes."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import unittest

import native_3i_readiness as readiness
import native_map_catalogue as native_catalogue
from test_native_area_codec import load_pinned
from test_native_split_rpc_preview import native_files
from test_threeirobotix_cut_geometry import source
from test_threeirobotix_upload_probe import sha


class ReadinessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def fixture(self):
        files=native_files()
        native=native_catalogue.decoded_catalogue(files,self.mrpt)
        self.assertEqual(native["maps"][0]["status"],"qualified_read_only")
        raw=source()
        return files,native["maps"][0]["source_identity_sha256"],raw

    def assess(self,*,cut=False):
        files,mid,raw=self.fixture()
        options=(
            {"candidate_segment_id":10,
             "candidate_line_start":(9,0),
             "candidate_line_end":(9,9)}
            if cut else {})
        return readiness.assess(
            files,self.mrpt,111,mid,raw,sha(raw),"b"*64,**options)

    def test_complete_source_structure_without_cut_does_not_authorize_robot(self):
        report=readiness.public_summary(self.assess())
        self.assertTrue(report["source_structures_decoded_without_device_operations"])
        self.assertTrue(report["threei_index_and_segment_table_source_bound"])
        self.assertTrue(report["threei_display_topology_source_bound"])
        self.assertEqual(report["native_and_threei_numeric_room_id_overlap_count"],1)
        self.assertFalse(report["optional_private_display_cut_candidate_passed"])
        for flag in (
            "authentic_threei_capture_origin_verified",
            "same_physical_map_verified",
            "native_vendor_map_id_equivalence_verified",
            "native_mrpt_to_threei_coordinate_registration_verified",
            "stock_v8_type_point_arr_semantics_verified",
            "native_edit_persistence_and_rollback_verified",
            "native_room_edit_authorized",
        ):
            self.assertFalse(report[flag])
        self.assertEqual(report["robot_commands"],0)

    def test_valid_display_cut_stays_private_and_never_qualifies_rpc(self):
        value=self.assess(cut=True)
        self.assertIsNotNone(value.optional_cut)
        self.assertEqual(value.optional_cut.retained_four_neighbor_regions,(56,64))
        report=readiness.public_summary(value)
        self.assertTrue(report["optional_private_display_cut_candidate_passed"])
        self.assertFalse(report["native_room_edit_authorized"])
        self.assertTrue(report["private_source_ids_room_ids_geometry_and_hashes_omitted"])
        self.assertNotIn(value.native_and_3i_ids.native_map_identity_sha256,
                         repr(report))
        self.assertNotIn(value.source_topology.source_inflated_sha256,
                         repr(report))
        self.assertNotIn("56, 64",repr(report))
        self.assertNotIn("private-room",repr(report))
        self.assertNotIn("pointArr",repr(report))

    def test_incomplete_cut_args_stale_ids_and_disconnected_source_refused(self):
        files,native_sha,raw=self.fixture()
        failures=(
            {"candidate_segment_id":10},
            {"candidate_line_start":(9,0),"candidate_line_end":(9,9)},
            {"candidate_segment_id":11,
             "candidate_line_start":(9,0),"candidate_line_end":(9,9)},
            {"candidate_segment_id":10,
             "candidate_line_start":(9,1),"candidate_line_end":(9,8)},
        )
        for options in failures:
            with self.subTest(options=options):
                with self.assertRaises((ValueError,TypeError)):
                    readiness.assess(
                        files,self.mrpt,111,native_sha,raw,sha(raw),"b"*64,
                        **options)
        with self.assertRaises((ValueError,TypeError)):
            readiness.assess(
                files,self.mrpt,111,"0"*64,raw,sha(raw),"b"*64)
        with self.assertRaises((ValueError,TypeError)):
            readiness.assess(
                files,self.mrpt,111,native_sha,raw,sha(raw+b"x"),"b"*64)

    def test_restored_or_forged_evidence_never_qualifies_hardware(self):
        value=self.assess(cut=True)
        forged=(
            replace(value,firmware_map_write_authorized=True),
            replace(value,same_physical_map_identity_verified=True),
            replace(value,independent_3i_capture_origin_verified=True),
            replace(value,native_customer_vendor_map_id_equivalence_verified=True),
            replace(value,native_mrpt_to_3i_frame_verified=True),
            replace(value,v8_type_and_point_arr_semantics_verified=True),
            replace(value,native_edit_persistence_and_rollback_verified=True),
            replace(value,read_only_structure_audit_completed=False),
            replace(value,upload_index=replace(
                value.upload_index,inflated_source_sha256="0"*64)),
            replace(value,optional_cut=replace(
                value.optional_cut,firmware_map_write_authorized=True)),
        )
        for item in forged:
            with self.subTest(item=item):
                with self.assertRaises((ValueError,TypeError)):
                    readiness.public_summary(item)

    def test_integrated_module_has_no_io_or_robot_actions(self):
        code=Path(readiness.__file__).read_text()
        for bad in (
            "import subprocess","paramiko","urllib.request","import socket",
            "requests.get","raw_command(","sendCommand(","vacuum.start",
            "os.replace(","shutil.copy","mkfs","adb shell","json.dumps(",
            "write_bytes(","write_text(",
        ):
            self.assertNotIn(bad,code)


if __name__=="__main__":
    unittest.main()

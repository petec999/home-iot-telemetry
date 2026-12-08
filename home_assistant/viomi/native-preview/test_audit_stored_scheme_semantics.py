"""Synthetic six-capture full-scheme comparisons; no private data/HA/robot."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import audit_scheme_grid_consistency as grid
import audit_stored_checkpoint_timeline as timeline
import audit_stored_checkpoint_timeline_v2 as timeline_v2
import audit_stored_scheme_semantics as audit
from test_audit_stored_checkpoint_timeline import sample,write_zip

PREFIX=timeline.LOG
MARKER="PRIVATE_COORDINATE_NEVER_LEAK"
OTHER="PRIVATE_ROOM_NAME_NEVER_LEAK"


class FakeCodec:
    """A synthetic grammar-compatible mock with explicit changes."""
    @staticmethod
    def scheme_file(raw):
        g=grid.grid_prefix(raw,scheme=True)
        if raw.endswith(b"UNSUPPORTED"):
            raise ValueError("PRIVATE_ROOM_NAME_NEVER_LEAK cannot decode")
        pose=raw.endswith(b"POSE_CHANGED")
        area=raw.endswith(b"STATIC_CHANGED")
        settings=raw.endswith(b"GRID_SETTINGS_CHANGED")
        return {
            "version":1,
            "all_bytes_consumed":True,
            "grid":{"width":g["size"][0],"height":g["size"][1],
                    "cells_sha256":hashlib.sha256(g["cells"]).hexdigest(),
                    "cell_histogram":{1:len(g["cells"])},
                    "complete_grid_object_validated":True,
                    "settings_vector_sha256":"modified" if settings else "original"},
            "scheme_fields_4_8":[0,0],
            "two_poses":[[MARKER,1],[MARKER,2 if pose else 1]],
            "pose_list":[],
            "areas":[{"name":OTHER,"changed":area}],
            "walls":[],
            "doors":[{"doorkey":"dummy"}],
            "extra_pose_list":[[MARKER]]*3,
        }


class FakeCorruptParser(FakeCodec):
    @staticmethod
    def scheme_file(raw):
        obj=FakeCodec.scheme_file(raw)
        obj["grid"]["cells_sha256"]="0"*64
        return obj


class StoredSchemeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name)
        evidence=home/"evidence"
        evidence.mkdir()
        refs=home/"floor-control"
        refs.mkdir()
        self.evidence=evidence
        self.refs=refs
        self.part=sample(finished=(1,1,1,1))
        self.top=sample(finished=(9,9,9,9),scheme_cells=(9,9,9,9),
                        scheme_name="scheme_data.info20",
                        catalog=b"PRIVATE_UPPER_FLOOR_CATALOGUE")
        write_zip(refs/"parter.zip",self.part)
        write_zip(refs/"pietro.zip",self.top)
        for obj,name,value in (
            (timeline,"EVIDENCE",evidence),
            (timeline_v2,"FLOOR_DIR",refs),
        ):
            patch=mock.patch.object(obj,name,value)
            patch.start()
            self.addCleanup(patch.stop)

    def capture(self,index,files):
        return write_zip(self.evidence/f"candidate-20261208T10{index:02}00000000Z-native.zip",
                         files)

    @staticmethod
    def altered(base,marker):
        out=dict(base)
        key=timeline.archive.catalogue(base)[0]
        out[key]=base[key]+marker
        return out

    def test_six_snapshots_have_correct_static_floor_and_dynamic_poses(self):
        self.capture(0,self.part)
        self.capture(1,self.top)
        self.capture(2,self.altered(self.part,b"POSE_CHANGED"))
        self.capture(3,self.altered(self.part,b"STATIC_CHANGED"))
        self.capture(4,self.altered(sample(unfinished=(1,1,1,2)),
                                    b"POSE_CHANGED"))
        self.capture(5,sample(finished=(1,1,1,2),
                              unfinished=(1,2,1,1)))
        report=audit.run(decoder=FakeCodec)
        self.assertEqual(report["capture_count"],6)
        self.assertEqual(report["classifications"]["valid_full_grammar"],6)
        self.assertEqual(report["classifications"]["full_static_matches"],
                         {"parter":4,"pietro":1})
        self.assertEqual(report["classifications"]["static_mismatches"],1)
        self.assertEqual([x.get("archival_grid_catalogue_candidate")
                          for x in report["captures"]],
                         ["parter","pietro","parter","parter","parter","parter"])
        row=report["captures"][2]
        self.assertEqual(row["full_static_archival_candidate"],"parter")
        self.assertFalse(row["scheme_comparison"]["two_poses_equal"])
        self.assertEqual(row["scheme_comparison"]["list_counts_only"]
                         ["two_poses"],{"current":2,"reference":2})
        self.assertTrue(row["scheme_comparison"]["grid_non_cell_settings_equal"])
        self.assertTrue(row["scheme_comparison"]["static_sections_equal"]
                        ["areas"])
        changed=report["captures"][3]
        self.assertIsNone(changed["full_static_archival_candidate"])
        self.assertFalse(changed["scheme_comparison"]["static_sections_equal"]
                         ["areas"])
        self.assertFalse(changed["reconstructed_schema_qualified"])
        self.assertEqual(report["captures"][4]["checkpoint_state"],
                         "unfinished_only")
        self.assertFalse(report["physical_floor_confirmed"])
        self.assertFalse(report["navigation_authorized"])
        self.assertFalse(report["restore_authorized"])
        self.assertFalse(report["room_cleaning_authorized"])
        self.assertEqual(report["ssh_connections"],0)
        self.assertEqual(report["robot_commands"],0)
        output=json.dumps(report,ensure_ascii=False)
        for private in (OTHER,MARKER,"PRIVATE_UPPER_FLOOR_CATALOGUE",
                        "scheme_data.info","cells_sha256","finished_map_id",
                        "candidate-2026"):
            self.assertNotIn(private,output)

    def test_full_parser_failure_does_not_claim_corruption_or_match(self):
        self.capture(0,self.part)
        result=audit.run(decoder=FakeCorruptParser)
        row=result["captures"][0]
        self.assertEqual(row["status"],"unsupported_full_grammar")
        self.assertFalse(row["reconstructed_schema_qualified"])
        self.assertIsNone(row["full_static_archival_candidate"])
        self.assertFalse(row["scheme_comparison"]
                         ["native_schema_corruption_proven"])

    def test_bad_geometry_reference_refused(self):
        self.capture(0,self.part)
        write_zip(self.refs/"pietro.zip",
                  sample(finished=(9,9,9,9),
                         scheme_cells=(9,9,9,8),
                         scheme_name="scheme_data.info20",
                         catalog=b"DIFFERENT"))
        with self.assertRaisesRegex(ValueError,"scheme/finished mismatch"):
            audit.run(decoder=FakeCodec)

    def test_no_candidate_without_trusted_matching_reference(self):
        unfamiliar=sample(finished=(4,4,4,4),scheme_cells=(4,4,4,4),
                          catalog=b"PRIVATE_UNRECOGNIZED_CATALOGUE")
        self.capture(0,unfamiliar)
        row=audit.run(decoder=FakeCodec)["captures"][0]
        self.assertEqual(row["status"],"no_archival_reference")
        self.assertIsNone(row["full_static_archival_candidate"])
        self.assertNotIn("PRIVATE_UNRECOGNIZED_CATALOGUE",
                         json.dumps(row))

    def test_invalid_archive_refused_without_tainting_other_rows(self):
        broken=sample(finished=(1,1,1,1),
                      unfinished=(1,2,1,1))
        broken.pop(PREFIX+"unfinished_data.info")
        self.capture(0,broken)
        self.capture(1,self.part)
        rows=audit.run(decoder=FakeCodec)["captures"]
        self.assertEqual(rows[0]["status"],"refused")
        self.assertEqual(rows[1]["status"],"parsed")
        self.assertEqual(rows[1]["full_static_archival_candidate"],"parter")

    def test_parser_error_text_does_not_leak_private_data(self):
        self.capture(0,self.altered(self.part,b"UNSUPPORTED"))
        data=audit.run(decoder=FakeCodec)
        row=data["captures"][0]
        self.assertEqual(row["status"],"unsupported_full_grammar")
        self.assertNotIn(OTHER,json.dumps(data))

    def test_counts_and_unsafe_limits_fail_closed(self):
        self.capture(0,self.part)
        with self.assertRaisesRegex(ValueError,"Unsafe"):
            audit.run(limit=17,decoder=FakeCodec)
        with self.assertRaisesRegex(ValueError,"Unsafe"):
            audit.run(limit=0,decoder=FakeCodec)
        self.assertEqual(audit.run(limit=1,decoder=FakeCodec)
                         ["capture_count"],1)


if __name__=="__main__":
    unittest.main()

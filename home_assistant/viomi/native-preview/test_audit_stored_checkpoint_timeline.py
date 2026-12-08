"""Synthetic ZIP tests for fully offline native SLAM checkpoint chronology."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

import audit_stored_checkpoint_timeline as timeline
from test_audit_scheme_grid_consistency import pixels,scheme

LOG="mnt/UDISK/log/"
CAT=LOG+"customer_map_list_path.plan"
PRIV=b"PRIVATE_HOME_GEOMETRY_DO_NOT_PUBLISH"


def sample(*,finished=None,unfinished=None,scheme_cells=(1,1,1,1),
           catalog=PRIV,scheme_name="scheme_data.info10"):
    data={CAT:catalog,LOG+scheme_name:scheme(scheme_cells)}
    if finished is not None:
        data[LOG+"carto_slam.data"]=pixels(finished)
        data[LOG+"resume_data.info"]=b"resume-private"
    if unfinished is not None:
        data[LOG+"unfinished_carto_slam.data"]=pixels(unfinished)
        data[LOG+"unfinished_data.info"]=b"unfinished-private"
    return data


def write_zip(path,files,*,metadata=None):
    info={
        "format":"viomi-native-readonly-evidence-v1",
        "matching_read_passes":2,"remote_write_requested":False,
        "files":{name:{"sha256":hashlib.sha256(raw).hexdigest(),
                       "bytes":len(raw)} for name,raw in files.items()},
    }
    if metadata:
        info.update(metadata)
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("capture-manifest.json",json.dumps(info,sort_keys=True))
        for name,data in files.items():
            z.writestr("raw/"+name,data)
    return path


class TimelineTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name)
        evidence=home/"evidence"
        evidence.mkdir()
        root=home/"floor-control"
        root.mkdir()
        self.evidence=evidence
        self.saved=root/"parter.zip"
        self.ref=sample(finished=(1,1,1,1))
        write_zip(self.saved,self.ref)
        for obj,name,value in (
            (timeline,"EVIDENCE",evidence),
            (timeline,"REFERENCE",self.saved),
        ):
            patch=mock.patch.object(obj,name,value)
            patch.start()
            self.addCleanup(patch.stop)

    def capture(self,index,files):
        name=f"candidate-20261208T10{index:02}00000000Z-native.zip"
        return write_zip(self.evidence/name,files)

    def test_longitudinal_delta_only_for_same_qualified_floor_archive(self):
        self.capture(0,sample(finished=(1,1,1,2),unfinished=(1,1,2,2)))
        self.capture(1,sample(finished=(1,1,1,3),unfinished=(1,1,2,2)))
        report=timeline.run()
        self.assertEqual(report["capture_count"],2)
        self.assertEqual(report["parsed_capture_count"],2)
        self.assertEqual(report["archival_parter_grid_catalogue_aligned_count"],2)
        self.assertEqual(
            report["preserved_scheme_but_finished_changed_consecutive_pairs"],1)
        first,second=report["captures"]
        self.assertEqual(first["state"],"finished_and_unfinished")
        self.assertEqual(first["scheme_vs_finished"]["changed_cells"],1)
        self.assertEqual(first["scheme_vs_unfinished"]["changed_cells"],2)
        self.assertEqual(second["previous_capture"]["scheme"]["changed_cells"],0)
        self.assertEqual(second["previous_capture"]["finished"]["changed_cells"],1)
        self.assertEqual(second["previous_capture"]["unfinished"]["changed_cells"],0)
        self.assertEqual(second["finished_vs_archived"]["changed_cells"],1)
        self.assertFalse(report["navigation_authorized"])
        self.assertFalse(report["restore_authorized"])
        self.assertFalse(report["room_cleaning_authorized"])
        self.assertEqual(report["ssh_connections"],0)
        self.assertEqual(report["robot_file_writes"],0)
        text=json.dumps(report,ensure_ascii=False)
        self.assertNotIn("PRIVATE_HOME_GEOMETRY",text)
        self.assertNotIn("scheme_data.info10",text)
        self.assertNotIn("candidate-202612",text)
        self.assertNotIn("cells_sha256",text)
        self.assertNotIn("map_id",text)

    def test_unknown_reference_does_not_make_cross_floor_grid_claim(self):
        self.capture(0,sample(finished=(9,9,9,9),scheme_cells=(9,9,9,9),
                              catalog=b"PRIVATE_OTHER_FLOOR"))
        report=timeline.run()
        row=report["captures"][0]
        self.assertEqual(row["status"],"parsed")
        self.assertFalse(row["reference_grid_catalogue_aligned"])
        self.assertFalse(row["finished_vs_archived"]["comparable"])
        self.assertEqual(report["archival_parter_grid_catalogue_aligned_count"],0)
        self.assertFalse(report["active_floor_confirmation"])
        self.assertNotIn("PRIVATE_OTHER_FLOOR",json.dumps(report))

    def test_reference_frame_mismatch_refused_without_changing_map(self):
        broken=sample(finished=(1,1,1,1),scheme_cells=(1,1,1,2))
        write_zip(self.saved,broken)
        self.capture(0,sample(finished=(1,1,1,2)))
        with self.assertRaisesRegex(ValueError,"inconsistent"):
            timeline.run()

    def test_partial_unfinished_pair_never_becomes_a_qualified_snapshot(self):
        files=sample(finished=(1,1,1,2),unfinished=(1,2,2,2))
        files.pop(LOG+"unfinished_data.info")
        self.capture(0,files)
        report=timeline.run()
        row=report["captures"][0]
        self.assertEqual(row["status"],"refused")
        self.assertEqual(row["reason"],"unsupported_snapshot_structure")
        self.assertEqual(report["archival_parter_grid_catalogue_aligned_count"],0)

    def test_tampered_member_sha_or_missing_readonly_flag_refused(self):
        a=self.capture(0,sample(finished=(1,1,1,2)))
        with zipfile.ZipFile(a,"a") as z:
            # Add an unexpected file; refuse rather than infer a state.
            z.writestr("raw/mnt/UDISK/log/injected_private.txt",b"INVALID")
        report=timeline.run()
        self.assertEqual(report["captures"][0]["status"],"refused")
        self.assertEqual(report["parsed_capture_count"],0)
        a.unlink()
        write_zip(a,sample(finished=(1,1,1,2)),
                  metadata={"remote_write_requested":True})
        self.assertEqual(timeline.run()["captures"][0]["status"],"refused")

    def test_limit_and_unverified_empty_folder(self):
        for i in range(3):
            self.capture(i,sample(finished=(1,1,1,1+i)))
        report=timeline.run(limit=2)
        self.assertEqual(report["capture_count"],2)
        self.assertLess(report["captures"][0]["capture_utc"],
                        report["captures"][1]["capture_utc"])
        with self.assertRaisesRegex(ValueError,"limit"):
            timeline.run(limit=17)
        with self.assertRaisesRegex(ValueError,"limit"):
            timeline.run(limit=0)

    def test_utc_timestamp_does_not_export_archive_name(self):
        iso=timeline.utc_from_filename(
            "candidate-20261208T093245855504Z-native.zip")
        self.assertEqual(iso,"2026-12-08T09:32:45.855504+00:00")
        with self.assertRaisesRegex(ValueError,"Unrecognized"):
            timeline.utc_from_filename("../candidate-20261208T093245855504Z-native.zip")

if __name__=="__main__":
    unittest.main()

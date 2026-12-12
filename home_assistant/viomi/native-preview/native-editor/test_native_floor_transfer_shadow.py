#!/usr/bin/env python3
"""Independent synthetic archive/transfer state tests; no device access."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

import customer_map_codec as customers
import native_map_catalogue as cat
import native_rename_checkpoint_shadow as shadow
import native_floor_transfer_shadow as transfer
import native_scheme_container as schemes
from test_native_area_codec import load_pinned
from test_native_delta_guard import fixture_files
from test_native_map_catalogue import make_grid
from test_native_room_binding import pose
from test_native_rename_preflight import archive


class FloorTransferShadowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def fixture(self):
        files,_=fixture_files()
        old=customers.verified_roundtrip(files[cat.NAME])
        key="log/scheme_data.info111"
        ground={cat.NAME:customers.encode(replace(old,maps=(old.current,))),
                cat.SLAM:files[cat.SLAM],key:files[key],
                "log/resume_data.info":b"ground-resume",shadow.MARKER:b""}
        scheme=schemes.verified_roundtrip(ground[key],self.mrpt)
        observed={**ground,key:schemes.encode(replace(scheme,first_pose=pose(.5,.5))),
                  cat.SLAM:make_grid(4),"log/resume_data.info":b"new-resume",
                  "log/unfinished_carto_slam.data":make_grid(5),
                  "log/unfinished_data.info":b"unfinished-resume"}
        second=replace(old.current,map_id=222)
        upper={k:v for k,v in ground.items() if k!=key}
        upper[cat.NAME]=customers.encode(replace(old,current=second,maps=(second,)))
        upper[cat.SLAM]=make_grid(2)
        upper["log/scheme_data.info222"]=schemes.encode(replace(scheme,grid_raw=upper[cat.SLAM]))
        upper["log/resume_data.info"]=b"upper-resume"
        return {"parter":ground,"pietro":upper},observed

    def test_qualified_divergent_source_is_not_bootable(self):
        refs,obs=self.fixture()
        src,dest,label,target,delta,unfinished=transfer.qualify(refs,obs,self.mrpt)
        self.assertEqual((label,target,delta,unfinished),("parter","pietro",1,1))
        self.assertEqual((len(src),len(dest)),(7,5))
        before=dict(src)
        report=transfer.simulate(src,dest)
        self.assertEqual(report["modeled_transfer_steps"],7)
        self.assertEqual(report["exact_interruption_prefixes_verified"],8)
        self.assertGreater(report["altered_state_and_backup_refusals"],50)
        self.assertTrue(report["original_all_members_preserved_in_memory"])
        self.assertFalse(report["filesystem_crash_durability_verified"])
        self.assertFalse(report["divergent_source_boot_qualified"])
        self.assertEqual(src,before)
        self.assertNotIn("new-resume",repr(report))

    def test_partial_or_unknown_inventory_refused(self):
        refs,obs=self.fixture()
        for bad in ({k:v for k,v in obs.items() if k!="log/unfinished_data.info"},
                    {**obs,"log/unexpected":b"x"},
                    {**obs,shadow.MARKER:b"not empty"},
                    {**obs,cat.SLAM:b"malformed"},
                    {**obs,cat.NAME:refs["pietro"][cat.NAME]}):
            with self.subTest(case=len(bad)),self.assertRaises((ValueError,TypeError,KeyError)):
                transfer.qualify(refs,bad,self.mrpt)
        for bad in ({**refs["pietro"],cat.SLAM:make_grid(9)},
                    {**refs["pietro"],"log/unfinished_data.info":b"x"},
                    refs["parter"]):
            with self.assertRaises((ValueError,TypeError,KeyError)):
                transfer.qualify({**refs,"pietro":bad},obs,self.mrpt)

    def test_arbitrary_mixed_prefix_and_missing_backup_refused(self):
        refs,obs=self.fixture()
        src,dest,*_=transfer.qualify(refs,obs,self.mrpt)
        expected=transfer.prefixes(src,dest)
        self.assertEqual(expected[-1][0],dest)
        self.assertEqual(expected[-1][1],{})
        self.assertNotIn(shadow.MARKER,expected[-1][2])
        self.assertTrue(all(x[0][cat.NAME]==src[cat.NAME] for x in expected[:-1]))
        self.assertEqual(transfer.classify(src,dest,src,expected[-1]),7)
        live,staged,old=transfer.state(*expected[0])
        live[cat.NAME]=dest[cat.NAME]
        self.assertIsNone(transfer.classify(src,dest,src,(live,staged,old)))
        self.assertIsNone(transfer.classify(src,dest,{},expected[-1]))
        live,staged,old=transfer.state(*expected[-1])
        old.pop("log/unfinished_data.info")
        self.assertIsNone(transfer.classify(src,dest,src,(live,staged,old)))

    def test_latest_archive_and_pins(self):
        refs,obs=self.fixture()
        raw={k:archive(v) for k,v in refs.items()}
        pin_doc={"format":"viomi-native-rename-source-pins-v1","sources":{
            k:{"archive_sha256":shadow.sha(v),"workspace_png_sha256":"a"*64}
            for k,v in raw.items()}}
        older=shadow.EVIDENCE/"candidate-20261211T070654253886Z-native.zip"
        newest=shadow.EVIDENCE/"candidate-20261211T093723795353Z-native.zip"
        blobs={shadow.PINS:json.dumps(pin_doc).encode(),newest:archive(obs),
               **{shadow.FLOORS/(k+".zip"):v for k,v in raw.items()}}
        def read(path,limit,private=False):
            return blobs[path],("synthetic-stable",)
        with patch.object(shadow,"stored_inventory",return_value=[older,newest]), \
             patch.object(shadow,"fixed_file",side_effect=read):
            report=transfer.run(self.mrpt)
            self.assertEqual(report["hypothetical_target"],"pietro")
            self.assertTrue(report["strict_target_qualified"])
            self.assertFalse(report["source_checkpoint_coherent"])
            self.assertTrue(report["source_and_reference_archives_unchanged"])
            blobs[shadow.FLOORS/"pietro.zip"]=raw["parter"]
            with self.assertRaises(ValueError):
                transfer.run(self.mrpt)


if __name__=="__main__":
    unittest.main()

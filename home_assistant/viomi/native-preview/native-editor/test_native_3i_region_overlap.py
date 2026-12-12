#!/usr/bin/env python3
"""Offline synthetic region overlap checks."""
from pathlib import Path
import struct
import unittest
import native_3i_region_overlap as region
import native_3i_geometry_match as geometry

W,H=10,8
FIT=geometry.Fit(0,0,0,1.,1.,1.)


def fixture():
    cells=bytearray(W*H)
    blocked=bytearray(W*H)
    for y in range(1,7):
        for x in range(1,9):
            cells[y*W+x]=90
        blocked[y*W+5]=1
    seeds=(2*W+2,2*W+7)
    return bytes(cells),bytes(blocked),seeds


class RegionOverlapTests(unittest.TestCase):
    def test_native_flood_refuses_shared_seed_and_weak_instability(self):
        cells,blocked,seeds=fixture()
        with self.assertRaises(ValueError):
            region._native_interiors(cells,bytes(W*H),W,H,seeds)
        unstable=bytearray(cells)
        for y in range(3,7):
            unstable[y*W+1]=20
        with self.assertRaises(ValueError):
            region._native_interiors(bytes(unstable),blocked,W,H,seeds)
        states,s=region._native_interiors(cells,blocked,W,H,seeds)
        self.assertEqual(s,1.)
        self.assertEqual(states[0][1],(24,18))

    def test_perfect_regions_and_renumbering(self):
        cells,blocked,seeds=fixture()
        states,_=region._native_interiors(cells,blocked,W,H,seeds)
        labels=states[0][0]
        raw=bytes(10 if v==1 else 71 if v==2 else 0 for v in labels)
        matrix=region._overlap(labels,W,H,raw,W,H,{10,21},FIT)
        report,pairs=region._metrics(matrix)
        self.assertEqual(len(pairs),2)
        self.assertEqual(report["mean_native_best_region_jaccard"],1.)
        self.assertEqual(report["mutual_best_regions_passing_both_coverages"],2)
        self.assertEqual(report["native_candidate_cells_in_named_cloud_regions_fraction"],1.)

    def test_merging_and_splitting_are_visible(self):
        cells,blocked,seeds=fixture()
        labels=region._native_interiors(cells,blocked,W,H,seeds)[0][0][0]
        raw=bytes(10 if v else 0 for v in labels)
        merged,pairs=region._metrics(region._overlap(labels,W,H,raw,W,H,{10},FIT))
        self.assertEqual(merged["cloud_labels_with_substantial_multiple_native_rooms"],1)
        self.assertEqual(len(pairs),0)
        raw=bytes(0 if not v else 10 if v==1 and i//W<4
                  else 11 if v==1 else 12 for i,v in enumerate(labels))
        split,pairs=region._metrics(region._overlap(labels,W,H,raw,W,H,{10,11,12},FIT))
        self.assertEqual(split["native_rooms_with_substantial_multiple_cloud_labels"],1)
        self.assertEqual(len(pairs),1)

    def test_unmatched_and_outside_cloud_cells_count_against_overlap(self):
        cells,blocked,seeds=fixture()
        labels=region._native_interiors(cells,blocked,W,H,seeds)[0][0][0]
        raw=bytes(10 if v==1 else 0 for v in labels)
        report,pairs=region._metrics(region._overlap(labels,W,H,raw,W,H,{10},FIT))
        self.assertLess(report["native_candidate_cells_in_named_cloud_regions_fraction"],1.)
        self.assertEqual(report["minimum_native_best_region_jaccard"],0.)
        shifted=geometry.Fit(0,100,100,0.,0.,0.)
        report,pairs=region._metrics(region._overlap(labels,W,H,raw,W,H,{10},shifted))
        self.assertEqual(len(pairs),0)
        self.assertEqual(report["mean_native_best_region_jaccard"],0.)

    def test_boundary_hash_and_pose_correspondence(self):
        raw=struct.pack("<hhb",2,3,7)
        grid={"width":10,"height":10,"bounds_and_resolution_raw":[0,1,0,1,.1]}
        area={"packed_cells":{"raw":raw,"count":1,"sha256":geometry.sha(raw)},
              "pose_lists":[[[.25,.35,0]],[],[]]}
        self.assertEqual(region._boundary({"areas":[area]},grid)[32],1)
        with self.assertRaises(ValueError):
            region._boundary({"areas":[{**area,"pose_lists":[[[.55,.55,0]],[],[]]}]},grid)

    def test_summary_does_not_expose_ids_and_no_io(self):
        from collections import Counter
        r,_=region._metrics((Counter({197:20}),Counter({193:20}),Counter({(197,193):20})))
        self.assertNotIn("197",repr(r))
        self.assertNotIn("193",repr(r))
        s=Path(region.__file__).read_text()
        for bad in ("import socket","import subprocess","urllib.request","write_bytes(",
                    "write_text(","sendCommand(","raw_command("):
            self.assertNotIn(bad,s)


if __name__=="__main__":
    unittest.main()

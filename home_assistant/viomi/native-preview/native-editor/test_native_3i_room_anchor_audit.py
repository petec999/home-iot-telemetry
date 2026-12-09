#!/usr/bin/env python3
"""Synthetic anchor projection and privacy checks; no device operations."""
import unittest
from dataclasses import replace
from pathlib import Path
import native_3i_room_anchor_audit as audit
import native_3i_geometry_match as geom


class AnchorTests(unittest.TestCase):
    def test_inverse_all_eight_orientations(self):
        for i,(a,b,c,d) in enumerate(geom.ORIENTATIONS):
            x,y=3,7
            f=geom.Fit(i,15,-9,1.,1.,1.)
            self.assertEqual(audit._inverse(f,(a*x+b*y+15,c*x+d*y-9)),(x,y))

    def test_named_patches_and_shared_labels(self):
        w=h=12
        raw=bytearray(w*h)
        for y in range(1,8):
            for x in range(1,8):
                raw[y*w+x]=60 if x%2 else 10
        raw[9*w+9]=11
        raw[8*w+8]=12
        floor=frozenset((x,y) for x in range(w) for y in range(h)
                        if (x,y)!=(0,0))
        n=geom.Mask(floor,frozenset(),w,h,.05,"a"*64)
        f=geom.Fit(0,0,0,1.,1.,1.)
        anchors={1:(3,3),2:(5,5),3:(9,9),4:(8,8),5:(0,0)}
        p=audit._project(bytes(raw),w,h,{10,11},f,n,anchors)
        self.assertEqual(p[1],("stable_named_patch",10))
        self.assertEqual(p[2],("stable_named_patch",10))
        self.assertEqual(p[3],("mixed_or_incomplete_patch",None))
        self.assertEqual(p[4],("center_not_named",None))
        self.assertEqual(p[5],("native_anchor_not_free",None))
        s=audit._summarize(p)
        self.assertEqual(s["stable_named_patch"],2)
        self.assertEqual(s["distinct_named_labels_reached"],1)
        self.assertEqual(s["anchors_sharing_named_labels"],2)
        self.assertEqual(sum(s[k] for k in ("native_anchor_not_free",
            "outside_cloud_raster","center_not_named","mixed_or_incomplete_patch",
            "stable_named_patch")),s["native_anchor_count"])

    def test_anchor_catalogue_and_area_corroboration(self):
        grid={"width":20,"height":10,"bounds_and_resolution_raw":[0,1,0,.5,.05],
              "cells_sha256":"a"*64}
        rooms=[{"field_4":10,"two_floats":[.125,.125]},
               {"field_4":11,"two_floats":[.225,.125]}]
        plan={"map_id":5,"rooms":rooms}
        listing={"current":plan,"maps":[plan],"map_ids":[5],"warnings":[]}
        areas=[{"two_uints":[0,10],"pose":[.125,.125,0]},
               {"two_uints":[1,11],"pose":[.225,.125,0]}]
        scheme={"grid":grid,"areas":areas,"all_bytes_consumed":True}
        self.assertEqual(audit._anchors(listing,scheme,grid),{10:(2,2),11:(4,2)})
        with self.assertRaises(ValueError):
            audit._anchors(listing,{**scheme,"areas":[areas[0],areas[0]]},grid)
        with self.assertRaises(ValueError):
            audit._anchors(listing,{**scheme,"areas":[areas[0],
                {**areas[1],"pose":[.4,.4,0]}]},grid)
        with self.assertRaises(ValueError):
            audit._anchors(listing,{**scheme,"grid":{**grid,"cells_sha256":"b"*64}},grid)

    def test_no_private_geometry_in_summary_or_io(self):
        p={197:("stable_named_patch",193)}
        self.assertNotIn("197",repr(audit._summarize(p)))
        self.assertNotIn("193",repr(audit._summarize(p)))
        s=Path(audit.__file__).read_text()
        for bad in ("import socket","import subprocess","urllib.request",
                    "write_bytes(","write_text(","sendCommand(","raw_command("):
            self.assertNotIn(bad,s)


if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Synthetic asymmetric geometry, orientation, translation and refusal tests."""
from dataclasses import replace
from pathlib import Path
import unittest
import native_3i_geometry_match as match

W,H=40,40
# An L-shaped room plus asymmetric wall and corridor; avoid square symmetry.
FLOOR={(x,y) for y in range(4,17) for x in range(3,14)} | {
    (x,y) for y in range(12,21) for x in range(14,24)}
WALLS={(x,3) for x in range(2,15)} | {(2,y) for y in range(4,18)} | {
    (x,21) for x in range(13,25)} | {(24,y) for y in range(12,21)}


def masks(floor=FLOOR,walls=WALLS,orientation=0,offset=(0,0)):
    a,b,c,d=match.ORIENTATIONS[orientation]
    def tx(p):
        x,y=p
        return a*x+b*y+offset[0],c*x+d*y+offset[1]
    raw=bytearray(W*H)
    for points,v in ((floor,90),(walls,166)):
        for p in points:
            x,y=tx(p)
            assert 0<=x<W and 0<=y<H
            raw[y*W+x]=v
    raw=bytes(raw)
    return tuple(match.make_mask(raw,W,H,.05,match.sha(raw),
                                 native_threshold=t) for t in match.THRESHOLDS)


def cloud(floor=FLOOR,walls=WALLS):
    raw=bytearray(W*H)
    for points,v in ((floor,10),(walls,255)):
        for x,y in points:
            raw[y*W+x]=v
    raw=bytes(raw)
    return match.make_mask(raw,W,H,.05,match.sha(raw))


class GeometryMatchTests(unittest.TestCase):
    def test_eight_orientations_and_translation(self):
        for i in range(8):
            a,b,c,d=match.ORIENTATIONS[i]
            pts=[(a*x+b*y,c*x+d*y) for x,y in FLOOR|WALLS]
            offset=(5-min(x for x,y in pts),7-min(y for x,y in pts))
            result=match.compare(cloud(),masks(orientation=i,offset=offset))
            with self.subTest(orientation=i):
                self.assertTrue(result["distinct_geometry_candidate"])
                self.assertTrue(result["threshold_pose_stable"])
                for r in result["thresholds"]:
                    self.assertEqual(r["floor_jaccard"],1)
                    self.assertEqual(r["wall_jaccard"],1)
                self.assertFalse(result["physical_same_map_verified"])
                self.assertFalse(result["firmware_map_write_authorized"])
                self.assertNotIn("dx",repr(result))

    def test_symmetric_geometry_refused_as_distinct(self):
        floor={(x,y) for x in range(5,15) for y in range(5,15)}
        walls={(x,y) for x in range(4,16) for y in range(4,16)
               if x in (4,15) or y in (4,15)}
        r=match.compare(cloud(floor,walls),masks(floor,walls))
        self.assertFalse(r["distinct_geometry_candidate"])

    def test_different_shape_and_resolution(self):
        floor={(x,y) for x in range(5,12) for y in range(5,12)}
        walls={(x,4) for x in range(4,13)}
        self.assertFalse(match.compare(cloud(),masks(floor,walls))[
            "distinct_geometry_candidate"])
        pair=masks()
        pair=tuple(replace(p,resolution=.10) for p in pair)
        with self.assertRaises(ValueError):
            match.compare(cloud(),pair)

    def test_unqualified_sources_and_same_grid_requirement(self):
        with self.assertRaises(ValueError):
            match.make_mask(bytes(100),10,10,.05,"0"*64)
        pair=masks()
        with self.assertRaises(ValueError):
            match.compare(cloud(),(pair[0],replace(pair[1],source_sha256="b"*64)))

    def test_no_private_geometry_in_public_result_or_io(self):
        result=match.compare(cloud(),masks())
        self.assertNotIn(cloud().source_sha256,repr(result))
        self.assertFalse(result["navigation_authorized"])
        self.assertEqual(result["robot_commands"],0)
        code=Path(match.__file__).read_text()
        for bad in ("import socket","import subprocess","urllib.request",
                    "write_bytes(","write_text(","sendCommand(","raw_command("):
            self.assertNotIn(bad,code)


if __name__=="__main__":
    unittest.main()

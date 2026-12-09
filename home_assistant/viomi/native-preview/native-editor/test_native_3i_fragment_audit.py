#!/usr/bin/env python3
"""Synthetic fragment diagnostics; no household map data."""
from dataclasses import replace
import unittest
from pathlib import Path
import native_3i_fragment_audit as audit
import native_3i_dual_split_preview as preview
import native_3i_geometry_match as geometry

W=H=12
def pair(points,native):
    raw=bytearray(W*H)
    masks=bytearray(W*H)
    for x,y in points: raw[y*W+x]=10
    for (x,y),label in native.items(): masks[y*W+x]=label
    return preview._Pair(("a"*64,)*4,W,H,W,H,bytes(raw),(bytes(masks),bytes(masks)),
                         (18,19),((18,10),),geometry.Fit(0,0,0,1.,1.,1.),False)

class FragmentTests(unittest.TestCase):
    def test_detached_pixels_classified_without_removal(self):
        main={(x,y) for x in range(2,7) for y in range(2,7)}
        secondary={(7,7),(9,2),(9,3),(1,9)}
        p=pair(main|secondary,{**{v:1 for v in main},(7,7):1,(9,2):2,(9,3):2})
        report=audit.inspect_prepared(p)
        self.assertEqual(report["fragmented_room_count"],1)
        self.assertEqual(report["four_component_count"],4)
        self.assertEqual(report["eight_component_count"],3)
        self.assertEqual(report["secondary_components_at_most_four_cells"],3)
        f=report["secondary_cell_fractions_excluding_ties"]
        self.assertEqual(f["same_room_both_thresholds"],.25)
        self.assertEqual(f["other_candidate_native_room"],.5)
        self.assertEqual(f["unassigned_native_cells"],.25)
        self.assertEqual(report["secondary_pixels_removed"],0)
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertNotIn("a"*64,repr(report))
        self.assertNotIn("room_id",repr(report).replace("private_room_ids_geometry_and_source_hashes_omitted",""))
        with self.assertRaises(preview.PreviewRefusal) as err:
            preview._split(frozenset(main|secondary),frozenset((4,y) for y in range(H)),(4,0),(4,11),source="cloud")
        self.assertEqual(err.exception.reason,"cloud_disconnected_source")

    def test_diagonal_only_and_ties(self):
        main={(x,y) for x in range(2,5) for y in range(2,5)}
        p=pair(main|{(5,5)},{v:1 for v in main})
        r=audit.inspect_prepared(p)
        self.assertEqual(r["fragmented_but_eight_connected_room_count"],1)
        tie={(x,y) for x in range(7,10) for y in range(7,10)}
        r=audit.inspect_prepared(pair(main|tie,{v:1 for v in main}))
        self.assertEqual(r["fragmented_rooms_with_tied_largest_component"],1)
        self.assertEqual(r["minimum_largest_component_share"],.5)
        self.assertIsNone(r["secondary_cell_fractions_excluding_ties"]["same_room_both_thresholds"])

    def test_row_wrap_never_connects(self):
        self.assertEqual(len(audit._components({(11,2),(0,3)})),2)
        self.assertEqual(len(audit._components({(11,2),(0,3)},True)),2)

    def test_pinned_input_refuses_changed_bytes_and_symlink(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"private.bin"
            p.write_bytes(b"synthetic")
            digest=geometry.sha(b"synthetic")
            self.assertEqual(audit._read_pinned(str(p),digest,128),b"synthetic")
            with self.assertRaises(ValueError):
                audit._read_pinned(str(p),"0"*64,128)
            link=Path(root)/"alias.bin"
            link.symlink_to(p)
            with self.assertRaises(OSError):
                audit._read_pinned(str(link),digest,128)

    def test_no_io_and_connected_room(self):
        r=audit.inspect_prepared(pair({(2,2),(3,2)},{(2,2):1,(3,2):1}))
        self.assertEqual(r["four_connected_room_count"],1)
        self.assertIsNone(r["minimum_largest_component_share"])
        source=Path(audit.__file__).read_text()
        for bad in ("import socket","import subprocess","urllib.request","write_bytes(","sendCommand("):
            self.assertNotIn(bad,source)

if __name__=="__main__":
    unittest.main()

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

    def test_unassigned_occupancy_and_boundaries_are_independent(self):
        main={(x,y) for x in range(2,7) for y in range(2,7)}
        secondary={(0,0),(1,0),(2,0),(3,0),(4,0),(5,0),(6,0)}
        p=pair(main|secondary,{v:1 for v in main})
        cells=bytearray(W*H)
        for i,v in enumerate((33,17,1,0,255,239,223)):
            cells[i]=v
        blocked=bytearray(W*H)
        blocked[0]=1
        archive=preview._NativeArchive(p.fingerprints[1:],W,H,p.native_ids,(),
                     p.native_masks,(),bytes(cells),bytes(blocked))
        r=audit.inspect_prepared(p,native_archive=archive)
        self.assertTrue(r["native_occupancy_breakdown_available"])
        self.assertEqual(r["unassigned_secondary_on_packed_boundary_fraction"],round(1/7,6))
        self.assertEqual(set(r["unassigned_secondary_signed_occupancy_fractions"].values()),
                         {round(1/7,6)})
        with self.assertRaises(ValueError):
            audit.inspect_prepared(p,native_archive=replace(archive,fingerprints=("0"*64,)*3))

    def test_native_only_demo_has_no_cloud_dependency(self):
        from test_native_3i_dual_split_preview import source
        blobs,decoder,sha=source()
        native=preview._prepare_native(*blobs[1:],decoder,sha[1:])
        r=audit.native_demo(native)
        self.assertEqual(r["candidate_native_rooms"],1)
        self.assertEqual(r["rooms_with_native_only_preview"],1)
        self.assertFalse(r["cloud_source_required"])
        self.assertFalse(r["dual_source_split_verified"])
        self.assertFalse(r["firmware_map_write_authorized"])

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

    def test_self_contained_native_zip_verifies_manifest_and_members(self):
        import io
        import json
        import zipfile
        log="mnt/UDISK/log/"
        files={log+"carto_slam.data":b"grid",
               log+"resume_data.info":b"resume",
               log+"customer_map_list_path.plan":b"catalog",
               log+"scheme_data.info73":b"scheme"}
        manifest={"format":"viomi-native-readonly-evidence-v1",
                  "matching_read_passes":2,"remote_write_requested":False,
                  "files":{name:{"bytes":len(raw),"sha256":geometry.sha(raw)}
                           for name,raw in files.items()}}
        def package(meta,extra=None,name="meta/manifest.json"):
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,"w") as z:
                z.writestr(name,json.dumps(meta))
                for k,v in files.items(): z.writestr("raw/"+k,v)
                if extra is not None: z.writestr(extra,b"unexpected")
            return buf.getvalue()
        self.assertEqual(audit._native_zip(package(manifest))[0],files)
        class Decoder:
            def map_list(self,_):
                current={"map_id":73}
                return {"current":current,"maps":[current],
                        "map_ids":[73],"warnings":[]}
        ident,blobs,hashes=audit._native_reference(package(manifest),Decoder())
        self.assertEqual(ident,73)
        self.assertEqual(blobs,(b"grid",b"catalog",b"scheme"))
        self.assertEqual(hashes,tuple(geometry.sha(x) for x in blobs))
        wrong={**manifest,"files":{**manifest["files"],
                 log+"carto_slam.data":{"bytes":4,"sha256":"0"*64}}}
        for data in (package(wrong),package({**manifest,"remote_write_requested":True}),
                     package(manifest,extra="raw/secret"),package(manifest,name="../manifest.json")):
            with self.assertRaises(ValueError):
                audit._native_zip(data)

    def test_no_io_and_connected_room(self):
        r=audit.inspect_prepared(pair({(2,2),(3,2)},{(2,2):1,(3,2):1}))
        self.assertEqual(r["four_connected_room_count"],1)
        self.assertIsNone(r["minimum_largest_component_share"])
        source=Path(audit.__file__).read_text()
        for bad in ("import socket","import subprocess","urllib.request","write_bytes(","sendCommand("):
            self.assertNotIn(bad,source)

if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
"""Synthetic end-to-end source binding and dual mask preview."""
import unittest
import struct
import zlib
from pathlib import Path
import native_3i_dual_split_preview as preview
import native_3i_geometry_match as geometry
from test_threeirobotix_segment_evidence import fixture

W,H=20,10


def source():
    floor={(x,y) for x in range(2,18) for y in range(1,9)}
    walls={(x,0) for x in range(2,18)}|{(1,y) for y in range(1,5)}|{(19,8)}
    cloud=bytes(10 if (i%W,i//W) in floor else 255 if
                (i%W,i//W) in walls else 0 for i in range(W*H))
    raw=bytearray(fixture(names=((10,b"synthetic"),)))
    raw[92:92+W*H]=cloud
    compressed=zlib.compress(raw)
    cells=bytes(90 if (i%W,i//W) in floor else 166 if
                (i%W,i//W) in walls else 0 for i in range(W*H))
    grid={"width":W,"height":H,"bounds_and_resolution_raw":[0,1,0,.5,.05],
          "cells_sha256":geometry.sha(cells),"bits_per_cell":8,
          "complete_grid_object_validated":True}
    plan={"map_id":73,"rooms":[{"field_4":18,"two_floats":[.175,.175]}]}
    listing={"current":plan,"maps":[plan],"map_ids":[73],"warnings":[]}
    packed=struct.pack("<hhb",1,1,7)
    area={"two_uints":[0,18],"pose":[.175,.175,0],
          "packed_cells":{"raw":packed,"count":1,"sha256":geometry.sha(packed)},
          "pose_lists":[[[.075,.075,0]],[],[]]}
    scheme={"grid":grid,"areas":[area],"all_bytes_consumed":True}
    class Decoder:
        def grid_cells(self,_): return grid,cells
        def grid_file(self,_): return grid
        def map_list(self,_): return listing
        def scheme_file(self,_,**kwargs): return scheme
    blobs=(compressed,b"synthetic-finished",b"synthetic-catalog",b"synthetic-scheme")
    return blobs,Decoder(),tuple(geometry.sha(x) for x in blobs)


class DualPreviewTests(unittest.TestCase):
    def test_generic_source_bound_preview_and_renumbering(self):
        blobs,decoder,sha=source()
        result=preview.preview(*blobs,decoder,expected_source_sha256=sha,
                               native_room_id=18,start=(9,0),end=(9,9))
        self.assertEqual(result.cloud_label,10)
        self.assertEqual(result.native_preview,result.cloud_preview)
        self.assertEqual(sum(v!=0 for v in result.native_preview),128)
        self.assertEqual(result.minimum_child_iou,1.)
        report=preview.public_summary(result)
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertFalse(report["navigation_authorized"])
        self.assertFalse(report["physical_same_map_verified"])
        self.assertNotIn(sha[0],repr(report))
        self.assertNotIn("native_room_id",repr(report))

    def test_native_first_preview_needs_no_cloud_and_preserves_area(self):
        blobs,decoder,sha=source()
        result=preview.native_preview(*blobs[1:],decoder,
                 expected_source_sha256=sha[1:],native_room_id=18,
                 start=(9,0),end=(9,9))
        self.assertEqual(result.minimum_child_stability,1.)
        self.assertEqual(sum(v!=0 for v in result.preview_cells),128)
        summary=preview.native_public_summary(result)
        self.assertFalse(summary["cloud_source_required"])
        self.assertFalse(summary["dual_source_split_verified"])
        self.assertFalse(summary["firmware_map_write_authorized"])
        self.assertFalse(summary["navigation_authorized"])
        self.assertNotIn(sha[1],repr(summary))
        with self.assertRaises(ValueError):
            preview.native_preview(*blobs[1:],decoder,
                expected_source_sha256=("0"*64,*sha[2:]),native_room_id=18,
                start=(9,0),end=(9,9))

    def test_private_native_workspace_retains_complete_ordinal_masks(self):
        import json
        blobs,decoder,sha=source()
        png=preview.private_native_workspace(*blobs[1:],decoder,
                 expected_source_sha256=sha[1:],archive_label="parter",
                 archive_sha256="b"*64)
        self.assertEqual(png[:8],b"\x89PNG\r\n\x1a\n")
        chunks={}
        pos=8
        while pos<len(png):
            n,tag=struct.unpack_from(">I4s",png,pos)
            body=png[pos+8:pos+8+n]
            self.assertEqual(zlib.crc32(tag+body),struct.unpack_from(">I",png,pos+8+n)[0])
            self.assertNotIn(tag,chunks)
            chunks[tag]=body
            pos+=12+n
        meta=json.loads(chunks[b"tEXt"].split(b"\0",1)[1])
        self.assertEqual(meta["source_fingerprints"],list(sha[1:]))
        self.assertEqual(meta["room_count"],1)
        self.assertFalse(meta["navigation_authorized"])
        self.assertFalse(meta["firmware_map_write_authorized"])
        self.assertNotIn("native_room_id",meta)
        w,h=meta["width"],meta["height"]
        raw=zlib.decompress(chunks[b"IDAT"])
        rgb=b"".join(raw[y*(1+3*w)+1:(y+1)*(1+3*w)] for y in range(h))
        self.assertEqual(geometry.sha(rgb),meta["pixels_sha256"])
        self.assertEqual(rgb[::3].count(1),128)
        self.assertEqual(rgb[1::3].count(1),128)
        self.assertEqual(set(rgb[::3]),{0,1})
        with self.assertRaises(ValueError):
            preview.private_native_workspace(*blobs[1:],decoder,
                expected_source_sha256=sha[1:],archive_label="unknown",
                archive_sha256="b"*64)

    def test_native_first_refuses_other_room_and_invalid_lines(self):
        from dataclasses import replace
        blobs,decoder,sha=source()
        archive=preview._prepare_native(*blobs[1:],decoder,sha[1:])
        m=bytearray(archive.masks[0])
        m[9]=2
        modified=replace(archive,masks=(bytes(m),archive.masks[1]))
        with self.assertRaises(preview.PreviewRefusal) as e:
            preview._native_preview(modified,18,(9,0),(9,9))
        self.assertEqual(e.exception.reason,"crosses_other_native_room")
        for a,b in (((9,1),(9,9)),((9,0),(10,9)),((9,0),(9,10))):
            with self.assertRaises(ValueError):
                preview._native_preview(archive,18,a,b)

    def test_private_bundle_crops_without_ids_or_offsets(self):
        import base64
        import json
        blobs,decoder,sha=source()
        result=preview.preview(*blobs,decoder,expected_source_sha256=sha,
                               native_room_id=18,start=(9,0),end=(9,9))
        raw=preview.private_display_bundle(result)
        doc=json.loads(raw)
        self.assertEqual(doc["source_fingerprints"],list(sha))
        self.assertTrue(doc["preview_only"])
        self.assertFalse(doc["navigation_authorized"])
        self.assertFalse(doc["firmware_map_write_authorized"])
        self.assertNotIn("room_id",doc)
        self.assertNotIn("line",doc)
        for key in ("native","cloud"):
            view=doc[key]
            self.assertEqual((view["width"],view["height"]),(16,8))
            cells=base64.b64decode(view["cells_base64"],validate=True)
            self.assertEqual(len(cells),128)
            self.assertEqual(geometry.sha(cells),view["sha256"])
            self.assertEqual(cells.count(3),8)

    def test_wrong_source_and_wrong_room_refused(self):
        blobs,decoder,sha=source()
        for args,rid in ((blobs,19),((blobs[0],b"changed",*blobs[2:]),18)):
            with self.assertRaises(ValueError):
                preview.preview(*args,decoder,expected_source_sha256=sha,
                                native_room_id=rid,start=(9,0),end=(9,9))

    def test_incomplete_diagonal_and_interior_endpoint_refused(self):
        blobs,decoder,sha=source()
        pair=preview._prepare(*blobs,decoder,sha)
        for a,b in (((9,1),(9,9)),((9,0),(10,9)),((0,0),(0,9)),
                    ((2,0),(2,9)),((9,0),(9,10))):
            with self.subTest(a=a,b=b),self.assertRaises(ValueError):
                preview._preview(pair,18,a,b)

    def test_fixed_refusal_categories_and_privacy(self):
        blobs,decoder,sha=source()
        pair=preview._prepare(*blobs,decoder,sha)
        for rid,a,b,reason in (
            (19,(9,0),(9,9),"room_not_eligible"),
            (18,(9,0),(10,9),"non_axis_aligned"),
            (18,(9,0),(9,10),"invalid_line"),
            (18,(9,1),(9,9),"cloud_endpoint_inside"),
            (18,(0,0),(0,9),"cloud_cut_size"),
        ):
            with self.subTest(reason=reason):
                with self.assertRaises(preview.PreviewRefusal) as e:
                    preview._preview(pair,rid,a,b)
                report=preview.public_refusal(e.exception)
                self.assertEqual(report["reason"],reason)
                self.assertFalse(report["firmware_map_write_authorized"])
                self.assertNotIn(sha[0],repr(report))
        report=preview.public_refusal(ValueError("private string"))
        self.assertEqual(report["reason"],"unqualified_input")
        self.assertNotIn("private string",repr(report))

    def test_disconnected_source_and_small_children_classified(self):
        line=frozenset((9,y) for y in range(10))
        room=frozenset((x,y) for x in range(2,18) for y in range(1,9))
        # Isolated cloud pixel cannot be silently merged into a component.
        for points,cut,ends,reason in (
            (room|{(19,9)},line,((9,0),(9,9)),"cloud_disconnected_source"),
            (room,frozenset((3,y) for y in range(10)),((3,0),(3,9)),"cloud_small_child"),
        ):
            with self.assertRaises(preview.PreviewRefusal) as e:
                preview._split(points,cut,*ends,source="cloud")
            self.assertEqual(e.exception.reason,reason)

    def test_non_target_region_crossing_refused(self):
        from dataclasses import replace
        blobs,decoder,sha=source()
        pair=preview._prepare(*blobs,decoder,sha)
        altered=bytearray(pair.native_masks[0])
        altered[9]=2
        pair=replace(pair,native_masks=(bytes(altered),pair.native_masks[1]))
        with self.assertRaises(ValueError):
            preview._preview(pair,18,(9,0),(9,9))

    def test_connected_children_not_just_matching_sizes(self):
        a=frozenset((x,y) for x in range(4) for y in range(4))
        b=frozenset((x,y) for x in range(4,8) for y in range(4))
        cloud=(frozenset((x,y) for x in range(8) for y in range(2)),
               frozenset((x,y) for x in range(8) for y in range(2,4)))
        with self.assertRaises(ValueError):
            preview._align_children((a,b),cloud)
        self.assertEqual(preview._align_children((a,b),(b,a))[1],(1.,1.))

    def test_no_device_or_file_actions(self):
        code=Path(preview.__file__).read_text()
        for bad in ("import subprocess","import socket","urllib.request",
                    "write_bytes(","write_text(","sendCommand(","raw_command("):
            self.assertNotIn(bad,code)


if __name__=="__main__":
    unittest.main()

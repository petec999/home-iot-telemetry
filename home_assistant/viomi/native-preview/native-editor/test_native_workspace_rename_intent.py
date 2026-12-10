#!/usr/bin/env python3
"""Synthetic independent GUI-intent validation; no household data or device calls."""
from dataclasses import replace
import json
import struct
import unittest
from unittest.mock import patch
import zlib

import customer_map_codec as customers
import native_map_catalogue as cat
import native_workspace_rename_intent as intent
import native_room_name_preview as preview
from test_native_delta_guard import fixture_files
from test_native_rename_preflight import archive
from test_native_area_codec import load_pinned

def png(meta,rgb):
    def chunk(tag,body):
        return struct.pack(">I",len(body))+tag+body+struct.pack(">I",zlib.crc32(tag+body))
    w,h=meta["width"],meta["height"]
    scan=b"".join(b"\0"+rgb[y*w*3:(y+1)*w*3] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+
            chunk(b"tEXt",b"ViomiWorkspace\0"+json.dumps(meta).encode("ascii"))+
            chunk(b"IDAT",zlib.compress(scan))+chunk(b"IEND",b""))

class WorkspaceIntentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def fixture(self):
        files,_=fixture_files()
        old=customers.decode(files[cat.NAME])
        # Catalogue order is deliberately reversed; ordinal 1 must still
        # refer to the lower native ID, not array index or area order.
        p=old.current
        p=replace(p,rooms=tuple(reversed(p.rooms)),plans=(
            replace(p.plans[0],rooms=tuple(replace(r,field_20=7) for r in p.rooms)),))
        files={cat.NAME:customers.encode(replace(old,current=p,maps=(p,))),
               cat.SLAM:files[cat.SLAM],"log/scheme_data.info111":files["log/scheme_data.info111"]}
        raw=archive(files)
        rgb=bytes([1,1,2,2,2,2]*2)
        meta={"format":intent.WORKSPACE,"archive_label":"parter","archive_sha256":intent.sha(raw),
              "source_fingerprints":[intent.sha(files[k]) for k in (cat.SLAM,cat.NAME,"log/scheme_data.info111")],
              "width":2,"height":2,"room_count":2,"pixels_sha256":intent.sha(rgb),"preview_only":True,
              "navigation_authorized":False,"firmware_map_write_authorized":False}
        image=png(meta,rgb)
        doc={k:v for k,v in meta.items() if k not in ("width","height")}
        doc.update(format=intent.FORMAT,workspace_png_sha256=intent.sha(image),
                   room_ordinal=1,requested_name="Nowy pok\u00f3j",
                   update_exact_plan_name_mirrors=True,native_delta_verified=False)
        pins=dict(archive_label="parter",expected_archive_sha256=intent.sha(raw),
                  expected_workspace_sha256=intent.sha(image))
        return doc,raw,image,pins,meta,rgb

    def test_exact_pins_resolve_sorted_native_ordinal(self):
        doc,raw,image,pins,_,_=self.fixture()
        with patch.object(preview,"preview",wraps=preview.preview) as check:
            result=intent.validate(json.dumps(doc).encode(),raw,image,self.mrpt,**pins)
        self.assertEqual(check.call_args.kwargs["room_id"],10)
        self.assertTrue(result["hypothetical_native_delta_verified"])
        self.assertTrue(result["all_non_name_room_fields_preserved"])
        self.assertEqual(result["exact_plan_name_mirrors_previewed"],1)
        self.assertFalse(result["firmware_map_write_authorized"])
        self.assertFalse(result["navigation_authorized"])
        self.assertFalse(result["persistence_verified"])
        self.assertNotIn(doc["requested_name"],repr(result))
        self.assertNotIn(doc["archive_sha256"],repr(result))

    def test_wrong_sources_or_forged_flags_refused(self):
        doc,raw,image,pins,_,_=self.fixture()
        for change in ({"archive_label":"pietro"},{"archive_sha256":"0"*64},
                       {"workspace_png_sha256":"0"*64},{"source_fingerprints":["0"*64]*3},
                       {"pixels_sha256":"0"*64},{"room_ordinal":3},{"room_ordinal":True},
                       {"room_count":3},{"native_delta_verified":True},
                       {"firmware_map_write_authorized":True},{"navigation_authorized":True},
                       {"update_exact_plan_name_mirrors":1},{"requested_name":"<bad>"},
                       {"target_map_id":111}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                intent.validate(json.dumps({**doc,**change}).encode(),raw,image,self.mrpt,**pins)
        for change in ({"expected_archive_sha256":"0"*64},{"expected_workspace_sha256":"0"*64},
                       {"archive_label":"pietro"}):
            with self.assertRaises(ValueError):
                intent.validate(json.dumps(doc).encode(),raw,image,self.mrpt,**{**pins,**change})
        with self.assertRaises(ValueError):
            intent.validate(json.dumps(doc).encode(),raw,image+b"x",self.mrpt,**pins)

    def test_malformed_png_and_json_rejected_even_with_matching_hash(self):
        doc,raw,image,pins,meta,rgb=self.fixture()
        with self.assertRaises(ValueError):
            intent.parse_intent(b'{"format":"x","format":"y"}')
        for bad in (image+b"x",png({**meta,"pixels_sha256":"0"*64},rgb),
                    png({**meta,"room_count":3},rgb),
                    png(meta,bytes([1,2,2,2,2,2]*2))):
            with self.assertRaises(ValueError):
                intent.workspace_metadata(bad,expected_sha=intent.sha(bad))

if __name__=="__main__":
    unittest.main()

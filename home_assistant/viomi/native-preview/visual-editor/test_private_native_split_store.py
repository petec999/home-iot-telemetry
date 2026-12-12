#!/usr/bin/env python3
"""Synthetic, fully offline regressions for private HA plan storage.

No real map, JSON attachment, Home Assistant connection, robot or file writes
outside temporary directories are used in these tests.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zlib
import struct

MODULE=Path(__file__).with_name("private_native_split_store.py")
SPEC=importlib.util.spec_from_file_location("viomi_private_split_store",MODULE)
assert SPEC and SPEC.loader
store=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(store)

W,H=104,90


def make_png(rgb:bytes, w=W,h=H,metadata=None):
    assert len(rgb)==w*h*3
    stream=bytearray()
    for y in range(h):
        stream+=b"\x00"+rgb[y*w*3:(y+1)*w*3]
    result=store.PNG+store.png_chunk(b"IHDR",
                       struct.pack(">IIBBBBB",w,h,8,2,0,0,0))
    for k,v in (metadata or {}).items():
        result+=store.png_chunk(b"tEXt",k.encode("ascii")+b"\0"+v.encode("ascii"))
    return (result+store.png_chunk(b"IDAT",zlib.compress(stream))+
            store.png_chunk(b"IEND",b""))


def fixture():
    image=bytearray(W*H*3)
    for i in range(W*H):
        image[i*3:i*3+3]=b"\x7f\x7f\x7f"
    mask=bytearray(W*H*3)
    def mark(x,y,r,g,b):
        off=(y*W+x)*3
        mask[off:off+3]=bytes((r,g,b))
    # A nonconvex K11: left living space, right kitchen with upper branch.
    for y in range(31,59):
        for x in range(10,91):
            mark(x,y,11,1,0)
    for y in range(14,59):
        for x in range(66,91):
            mark(x,y,11,1,0)
    for y in range(60,79):
        for x in range(10,31):
            mark(x,y,12,1,0)  # unrelated K12 must stay unchanged
    for y in range(2,10):
        for x in range(12,26):
            mark(x,y,0,2,1)   # unrelated U1
    preview=make_png(bytes(image))
    ps=store.sha(preview)
    maskpng=make_png(bytes(mask),metadata={
        "ViomiSourceSHA256":ps,"ViomiFloor":"parter",
        "ViomiGridSHA256":"e"*64})
    k11=bytearray(1 if mask[i*3:i*3+3]==b"\x0b\x01\x00" else 0
                  for i in range(W*H))
    a=[62.0,31.0];b=[62.0,58.0]
    left,right,total=store.replay_cut(k11,W,H,a,b)
    plan={"format":store.FORMAT,"snapshot_only":True,
          "navigation_actions_allowed":False,"floor":"parter",
          "image_sha256":ps,"mask_sha256":store.sha(maskpng),
          "source_code":"K11","left_code":"K11","right_name":"Kuchnia",
          "a":a,"b":b,"left_cells":left,"right_cells":right,
          "original_cells":total}
    return preview,maskpng,plan


class TestStore(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="viomi-split-test-")
        self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name)
        self.media=base/"media";self.media.mkdir()
        root=base/"config";root.mkdir()
        self.config=root/"private-room-splits-v1"
        self.preview,self.mask,self.plan=fixture()
        (self.media/"saved-parter-named.png").write_bytes(self.preview)
        (self.media/("saved-parter-native-mask-"+
                     self.plan["image_sha256"][:16]+".png")).write_bytes(self.mask)
        self.raw=json.dumps(self.plan,ensure_ascii=False).encode("utf-8")

    def test_strict_schema_and_no_navigation(self):
        p=store.read_plan(self.raw)
        self.assertEqual(p["source_code"],"K11")
        self.assertIs(p["navigation_actions_allowed"],False)
        for key,value in (
            ("floor","pietro"),("source_code","K12"),("left_code","K10"),
            ("right_name","<img src=x>"),
            ("navigation_actions_allowed",True),
            ("original_cells",42),
        ):
            changed=dict(self.plan);changed[key]=value
            with self.assertRaises(ValueError,msg=key):
                store.read_plan(json.dumps(changed).encode())
        with self.assertRaises(ValueError):
            store.read_plan(b'{"floor":"parter","floor":"pietro"}')
        with self.assertRaises(ValueError):
            store.read_plan(self.raw+b"x")

    def test_cut_has_two_connected_parts_and_conserves_pixels(self):
        canonical,checked=store.verify(self.plan,self.media)
        self.assertEqual(checked["total"],checked["left"]+checked["right"])
        self.assertGreater(checked["right"],200)
        self.assertIn(b'"right_name":"Kuchnia"',canonical)
        cut=self.plan.copy();cut["a"]=[62,36];cut["b"]=[62,45]
        with self.assertRaises(ValueError):
            store.verify(cut,self.media)

    def test_dry_run_and_private_publication_and_idempotence(self):
        preview=self.media/"saved-parter-named.png"
        mask=self.media/("saved-parter-native-mask-"+
                         self.plan["image_sha256"][:16]+".png")
        sha_preview=store.sha(preview.read_bytes())
        sha_mask=store.sha(mask.read_bytes())
        result=store.run(self.raw,apply=False,media=self.media,config=self.config)
        self.assertEqual(result["state"],"dry_run")
        self.assertTrue(result["geometry_replayed"])
        self.assertFalse(self.config.exists())
        self.assertEqual(len(list(self.media.iterdir())),2)
        first=store.run(self.raw,apply=True,media=self.media,config=self.config)
        self.assertEqual(first["state"],"created_private_plan")
        self.assertEqual(first["robot_commands"],0)
        self.assertEqual(first["archive_writes"],0)
        self.assertEqual(store.sha(preview.read_bytes()),sha_preview)
        self.assertEqual(store.sha(mask.read_bytes()),sha_mask)
        canonical=(self.config/"parter.json").read_bytes()
        transport=(self.media/("saved-parter-native-plan-"+
                               self.plan["image_sha256"][:16]+".png")).read_bytes()
        w,h,meta,pixels=store.load_png(transport,pixels=True)
        self.assertEqual((w,h),(1,1))
        encoded=meta["ViomiPlanBase64"]
        payload=base64.urlsafe_b64decode(encoded+"="*((-len(encoded))%4))
        self.assertEqual(payload,canonical)
        self.assertEqual(meta["ViomiPlanSHA256"],store.sha(canonical))
        self.assertEqual(meta["ViomiMaskSHA256"],self.plan["mask_sha256"])
        second=store.run(self.raw,apply=True,media=self.media,config=self.config)
        self.assertEqual(second["state"],"existing_identical")
        self.assertEqual(transport,(self.media/("saved-parter-native-plan-"+
                          self.plan["image_sha256"][:16]+".png")).read_bytes())

    def test_mismatch_refused_without_writing(self):
        wrong=dict(self.plan)
        wrong["left_cells"]+=1;wrong["right_cells"]-=1
        with self.assertRaises(ValueError):
            store.run(json.dumps(wrong).encode(),apply=True,
                      media=self.media,config=self.config)
        self.assertFalse(self.config.exists())
        self.assertEqual(len(list(self.media.iterdir())),2)
        (self.media/"saved-parter-named.png").write_bytes(b"corrupted")
        with self.assertRaises(ValueError):
            store.run(self.raw,apply=True,media=self.media,config=self.config)
        self.assertFalse(self.config.exists())

    def test_non_destructive_existing_plan_guard(self):
        store.run(self.raw,apply=True,media=self.media,config=self.config)
        changed=dict(self.plan);changed["right_name"]="Kuchnia nowa"
        with self.assertRaises(ValueError):
            store.run(json.dumps(changed).encode(),apply=True,
                      media=self.media,config=self.config)
        self.assertEqual(json.loads((self.config/"parter.json").read_text())["right_name"],
                         "Kuchnia")

    def test_no_control_or_external_network_modules(self):
        script=MODULE.read_text()
        for unsafe in ("vacuum.start","vacuum.send_command","set_map(",
                       "shell_command.","mqtt.publish","input_text.set_value",
                       "subprocess","urllib.request","requests.get"):
            self.assertNotIn(unsafe,script)


if __name__=="__main__":
    unittest.main()

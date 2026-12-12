#!/usr/bin/env python3
"""Synthetic inert rename preview tests. No private captures or device access."""
from dataclasses import replace
import unittest
from unittest.mock import patch

import customer_map_codec as customers
import native_map_catalogue as catalogue
import native_rename_guard as guard
import native_room_name_preview as preview
from test_native_delta_guard import fixture_files
from test_native_area_codec import load_pinned

class RoomNamePreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def fixture(self,*,target=111,custom=False):
        files,_=fixture_files()
        old=customers.verified_roundtrip(files[catalogue.NAME])
        p=next(x for x in old.maps if x.map_id==target)
        clean=replace(p.plans[0],plan_id=1,rooms=tuple(
            replace(r,field_20=7,name_bytes=b"Plan custom" if custom and r.field_4==11 else r.name_bytes)
            for r in p.rooms))
        p=replace(p,current_plan_id=1,plans=(clean,))
        old=replace(old,maps=tuple(p if x.map_id==target else x for x in old.maps),
                    current=p if old.current.map_id==target else old.current)
        files={**files,catalogue.NAME:customers.encode(old)}
        identity=next(x["source_identity_sha256"] for x in
            catalogue.decoded_catalogue(files,self.mrpt)["maps"] if x["map_id"]==target)
        args=dict(target_map_id=target,room_id=11,expected_source_identity=identity,
                  requested_name="Nowy pok\u00f3j")
        return files,args

    def test_explicit_mirror_policy_and_non_name_fields(self):
        for target in (111,222):
            for custom in (False,True):
                for mirror in (False,True):
                    with self.subTest(target=target,custom=custom,mirror=mirror):
                        files,args=self.fixture(target=target,custom=custom)
                        original=dict(files)
                        with patch.object(guard,"verify",wraps=guard.verify) as check:
                            result=preview.preview(files,self.mrpt,**args,
                                update_exact_plan_name_mirrors=mirror)
                        check.assert_called_once()
                        before=customers.decode(check.call_args.args[0][catalogue.NAME])
                        after=customers.decode(check.call_args.args[1][catalogue.NAME])
                        a=next(p for p in before.maps if p.map_id==target)
                        b=next(p for p in after.maps if p.map_id==target)
                        self.assertEqual(a.current_plan_id,b.current_plan_id)
                        self.assertEqual(a.plans[0],replace(b.plans[0],rooms=a.plans[0].rooms))
                        self.assertEqual(len(a.plans[0].rooms),len(b.plans[0].rooms))
                        for old,new in zip(a.plans[0].rooms,b.plans[0].rooms):
                            self.assertEqual(old,replace(new,name_bytes=old.name_bytes))
                            if old.field_4==11 and mirror and not custom:
                                self.assertEqual(new.name_bytes,args["requested_name"].encode())
                            else:
                                self.assertEqual(old,new)
                        self.assertEqual(result["exact_plan_name_mirrors_previewed"],int(mirror and not custom))
                        self.assertEqual(result["different_plan_name_references_preserved"],int(custom))
                        self.assertEqual(result["selected_map_is_archive_active"],target==111)
                        self.assertTrue(result["preview_only"])
                        self.assertFalse(result["firmware_map_write_authorized"])
                        self.assertFalse(result["navigation_authorized"])
                        self.assertFalse(result["persistence_verified"])
                        self.assertNotIn(args["expected_source_identity"],repr(result))
                        self.assertNotIn(args["requested_name"],repr(result))
                        self.assertNotIn("Plan custom",repr(result))
                        self.assertEqual(original,files)
                        self.assertTrue(all(type(v) in (str,int,bool) for v in result.values()))

    def test_fail_closed_stale_unknown_ambiguous_and_invalid(self):
        files,args=self.fixture()
        for change in (
                {"expected_source_identity":"0"*64},{"target_map_id":999},
                {"room_id":999},{"room_id":99},{"room_id":True},
                {"requested_name":""},{"requested_name":"private-fixture"},
                {"requested_name":"bad\u0000name"},{"requested_name":"x"*61},
                {"update_exact_plan_name_mirrors":1}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                preview.preview(files,self.mrpt,**{**args,**change})
        incomplete=dict(files);incomplete.pop(catalogue.SLAM)
        with self.assertRaises(ValueError):
            preview.preview(incomplete,self.mrpt,**args)
        with patch.object(guard,"verify",side_effect=ValueError("test refusal")):
            with self.assertRaises(ValueError):
                preview.preview(files,self.mrpt,**args)

if __name__=="__main__":
    unittest.main()

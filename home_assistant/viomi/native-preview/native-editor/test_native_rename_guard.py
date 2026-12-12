#!/usr/bin/env python3
"""Synthetic readback tests; no actual file or firmware edit."""
from dataclasses import replace
import unittest
import native_rename_guard as guard
import customer_map_codec as customers
import native_map_catalogue as catalogue
from test_native_delta_guard import fixture_files
from test_native_area_codec import load_pinned

class RenameReadbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def fixture(self,target=111,mirror=False):
        source,_=fixture_files()
        old=customers.verified_roundtrip(source[catalogue.NAME])
        plan=next(p for p in old.maps if p.map_id==target)
        rid=11
        changed=replace(plan,rooms=tuple(replace(r,name_bytes="Nowy pokój".encode())
                     if r.field_4==rid else r for r in plan.rooms))
        if mirror:
            changed=replace(changed,plans=tuple(replace(p,rooms=tuple(
                replace(r,name_bytes="Nowy pokój".encode()) if r.field_4==rid else r
                for r in p.rooms)) for p in plan.plans))
        after=replace(old,maps=tuple(changed if p.map_id==target else p for p in old.maps),
                     current=changed if old.current.map_id==target else old.current)
        proposed={**source,catalogue.NAME:customers.encode(after)}
        identity=next(x["source_identity_sha256"] for x in
            catalogue.decoded_catalogue(source,self.mrpt)["maps"] if x["map_id"]==target)
        return source,proposed,dict(target_map_id=target,room_id=rid,
                     expected_source_identity=identity,requested_name="Nowy pokój")

    def test_exact_name_only_active_and_inactive_maps(self):
        for target in (111,222):
            for mirror in (False,True):
                source,proposed,args=self.fixture(target,mirror)
                r=guard.verify(source,proposed,self.mrpt,**args)
                self.assertTrue(r["only_target_room_name_changed"])
                self.assertTrue(r["all_non_catalogue_files_byte_identical"])
                self.assertEqual(r["exact_mirror_name_updates"],int(mirror))
                self.assertFalse(r["firmware_map_write_authorized"])
                self.assertNotIn(args["expected_source_identity"],repr(r))
                self.assertNotIn("Nowy pokój",repr(r))

    def test_stale_identity_scheme_change_and_bad_names_refused(self):
        source,proposed,args=self.fixture()
        with self.assertRaises(ValueError):
            guard.verify(source,proposed,self.mrpt,**{**args,"expected_source_identity":"0"*64})
        changed={**proposed,"log/scheme_data.info222":b"changed"}
        with self.assertRaises(ValueError):
            guard.verify(source,changed,self.mrpt,**args)
        for name in ("", " bad","a\0b","a\u202eb","a"*61):
            with self.assertRaises(ValueError): guard.name_bytes(name)

    def test_unrelated_room_and_active_mirror_change_refused(self):
        source,proposed,args=self.fixture()
        new=customers.decode(proposed[catalogue.NAME])
        p=new.maps[0]
        wrong=replace(p,rooms=(replace(p.rooms[0],field_5=9),p.rooms[1]))
        modified={**proposed,catalogue.NAME:customers.encode(replace(new,current=wrong,maps=(wrong,new.maps[1])))}
        with self.assertRaises(ValueError):
            guard.verify(source,modified,self.mrpt,**args)
        modified={**proposed,catalogue.NAME:customers.encode(replace(new,current=customers.decode(source[catalogue.NAME]).current))}
        with self.assertRaises(ValueError):
            guard.verify(source,modified,self.mrpt,**args)


    def test_existing_plan_one_preserves_non_name_fields_and_full_room_list(self):
        # Both archived floor profiles contain plan 1, all rooms in
        # catalogue order, and plan-specific field_20 values. Recreate
        # that shape with invented data; do not model vendor execution.
        source,_=fixture_files()
        old=customers.decode(source[catalogue.NAME])
        first=old.current
        clean=replace(first.plans[0],plan_id=1,
                      rooms=tuple(replace(r,field_20=7) for r in first.rooms))
        first=replace(first,current_plan_id=1,plans=(clean,))
        old=replace(old,current=first,maps=(first,old.maps[1]))
        source={**source,catalogue.NAME:customers.encode(old)}
        identity=next(x["source_identity_sha256"] for x in
            catalogue.decoded_catalogue(source,self.mrpt)["maps"] if x["map_id"]==111)
        args=dict(target_map_id=111,room_id=11,expected_source_identity=identity,
                  requested_name="Offline test")
        name=guard.name_bytes(args["requested_name"])
        main=tuple(replace(r,name_bytes=name) if r.field_4==11 else r for r in first.rooms)
        mirror=tuple(replace(r,name_bytes=name) if r.field_4==11 else r for r in clean.rooms)
        good=replace(first,rooms=main,plans=(replace(clean,rooms=mirror),))
        def candidate(plan):
            return {**source,catalogue.NAME:customers.encode(
                replace(old,current=plan,maps=(plan,old.maps[1])))}
        verified=guard.verify(source,candidate(good),self.mrpt,**args)
        self.assertEqual(verified["exact_mirror_name_updates"],1)
        self.assertFalse(verified["firmware_map_write_authorized"])
        self.assertFalse(verified["navigation_authorized"])
        # Explicitly reject plausible collateral changes from reconstructing
        # a plan from only the incoming name-update records.
        cases={
            "replace_plan_with_requested_room_only":(mirror[1],),
            "copy_full_main_room_records":main,
            "reset_requested_room_field_20":(mirror[0],replace(mirror[1],field_20=0)),
            "reset_unrelated_room_field_20":(replace(mirror[0],field_20=0),mirror[1]),
            "reset_requested_room_center":(mirror[0],replace(mirror[1],center_bits=bytes(8))),
            "reset_requested_room_field_5":(mirror[0],replace(mirror[1],field_5=0)),
            "reorder_plan_rooms":tuple(reversed(mirror)),
        }
        for label,rooms in cases.items():
            with self.subTest(label=label),self.assertRaises(ValueError):
                guard.verify(source,candidate(replace(good,plans=(replace(clean,rooms=rooms),))),
                             self.mrpt,**args)
        with self.assertRaises(ValueError):
            guard.verify(source,candidate(replace(good,plans=(replace(clean,name_bytes=b"" ,rooms=mirror),))),
                         self.mrpt,**args)

if __name__=="__main__":
    unittest.main()

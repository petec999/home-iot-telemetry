#!/usr/bin/env python3
"""Synthetic V7/Valetudo wire previews bound to native customer and scheme IDs.

No test makes a network call or uses household map geometry.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import unittest

import customer_map_codec as customers
import native_area_codec as areas
import native_map_catalogue as catalogue
import native_scheme_container as schemes
import native_split_rpc_preview as split_rpc
from test_native_area_codec import load_pinned
from test_native_map_catalogue import make_grid,u
from test_native_room_binding import fixture,pose


def native_files():
    plan,scheme=fixture()
    # Existing grid-backed boundary point (-0.5,-0.5), add another
    # (1.5,-1.5) at (3,0), preserving the native area↔room anchor.
    changed=[]
    for a in scheme.native_areas:
        index,room_id=struct.unpack("<2I",a.two_fields_raw)
        if room_id==10:
            changed.append(replace(a,
                pose_groups=(a.pose_groups[0]+(pose(1.5,-1.5),),(),()),
                packed_cells=a.packed_cells+u("hhb",3,0,1)))
        else:
            changed.append(a)
    scheme=replace(scheme,native_areas=tuple(changed))
    return {
        "log/customer_map_list_path.plan":
            customers.encode(customers.MapList(0,plan,(plan,))),
        "log/scheme_data.info111":schemes.encode(scheme),
        "log/carto_slam.data":make_grid(),
    }


class RpcPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mrpt=load_pinned()

    def sample(self):
        files=native_files()
        summary=catalogue.decoded_catalogue(files,self.mrpt)
        self.assertEqual(summary["maps"][0]["status"],"qualified_read_only")
        return files,summary["maps"][0]["source_identity_sha256"]

    def test_stock_v8_static_key_casing_is_safe_default(self):
        files,identity=self.sample()
        result=split_rpc.preview(files,111,10,0,1,identity,self.mrpt)
        self.assertEqual(result.sample_wire_profile,split_rpc.WIRE_V8_STATIC)
        self.assertEqual(result.sample_wire_payload,{
            "lang":"en","mapID":111,
            "pointArr":[[1,"-0.5_-0.5","1.5_-1.5"]],
            "roomID":10,"type":1,
        })
        report=split_rpc.public_report(result)
        self.assertTrue(report["v8_parser_field_names_statically_correlated"])
        self.assertFalse(report["rpc_confirmed_on_v8"])
        self.assertFalse(report["vendor_map_id_correspondence_confirmed"])
        self.assertTrue(report["sample_metric_coordinates_are_not_proven_vendor_point_arr"])
        self.assertTrue(report["sample_native_customer_map_id_is_not_proven_vendor_map_id"])
        self.assertFalse(report["stock_v8_point_arr_frame_verified"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertNotIn("111",repr(report))

    def test_valetudo_v8_unconfirmed_wire_shape_offline(self):
        files,identity=self.sample()
        result=split_rpc.preview(files,111,10,0,1,identity,self.mrpt,
            wire_profile=split_rpc.WIRE_VALETUDO)
        self.assertEqual(result.sample_wire_method,"arrange_room")
        self.assertEqual(result.sample_wire_payload,{
            "lang":"en","mapId":111,
            "pointArr":[[1,"-0.5_-0.5","1.5_-1.5"]],
            "roomId":10,"type":1,
        })
        self.assertFalse(result.has_proven_v8_rpc_support)
        self.assertFalse(result.has_proven_vendor_map_id_equivalence)
        self.assertFalse(result.has_proven_cut_to_true_room_geometry)
        self.assertFalse(result.firmware_write_authorized)
        self.assertTrue(result.no_device_commands)
        report=split_rpc.public_report(result)
        self.assertFalse(report["rpc_confirmed_on_v8"])
        self.assertTrue(report["private_rpc_payload_omitted"])
        self.assertFalse(report["firmware_map_write_authorized"])
        self.assertNotIn('"mapId"',repr(report))
        self.assertNotIn("111",repr(report))

    def test_historic_viomi_v7_camelcase_difference_is_preserved(self):
        files,identity=self.sample()
        result=split_rpc.preview(files,111,10,0,1,identity,self.mrpt,
            wire_profile=split_rpc.WIRE_V7,language="de")
        self.assertEqual(result.sample_wire_payload,{
            "lang":"de","mapID":111,
            "pointArr":[[1,"-0.5_-0.5","1.5_-1.5"]],
            "roomID":10,"type":1,
        })
        self.assertFalse(result.firmware_write_authorized)

    def test_stale_identity_and_wrong_native_room_are_refused(self):
        files,identity=self.sample()
        for map_id,room_id,expected in (
            (112,10,identity),(111,199,identity),(111,10,"0"*64),
            (0,10,identity),
        ):
            with self.subTest(mapid=map_id,room=room_id):
                with self.assertRaises((ValueError,TypeError)):
                    split_rpc.preview(files,map_id,room_id,0,1,expected,self.mrpt)

    def test_forged_vendor_frame_proof_is_rejected_by_public_report(self):
        files,identity=self.sample()
        sample=split_rpc.preview(files,111,10,0,1,identity,self.mrpt)
        for bad in (replace(sample,stock_v8_point_arr_frame_verified=True),
                    replace(sample,sample_map_id_is_native_customer_id_only=False),
                    replace(sample,wire_coordinate_source_is_mrpt_metric_unverified=False),
                    replace(sample,firmware_write_authorized=True)):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError,TypeError)):
                    split_rpc.public_report(bad)

    def test_invalid_cut_ends_and_wire_profiles_refused(self):
        files,identity=self.sample()
        for a,b,profile in (
            (0,0,split_rpc.WIRE_VALETUDO),
            (0,200,split_rpc.WIRE_VALETUDO),
            (-1,1,split_rpc.WIRE_VALETUDO),
            (0,1,"untrusted_rpc_schema"),
        ):
            with self.assertRaises((ValueError,TypeError)):
                split_rpc.preview(files,111,10,a,b,identity,self.mrpt,
                                  wire_profile=profile)

    def test_short_cut_refused_even_when_same_boundary_cell_repeats(self):
        files,identity=self.sample()
        raw=files["log/scheme_data.info111"]
        scheme=schemes.decode(raw,self.mrpt)
        amended=[]
        for a in scheme.native_areas:
            if struct.unpack("<2I",a.two_fields_raw)[1]==10:
                amended.append(replace(a,
                    pose_groups=((a.pose_groups[0][0],a.pose_groups[0][0]),(),()),
                    packed_cells=a.packed_cells))
            else:
                amended.append(a)
        files["log/scheme_data.info111"]=schemes.encode(
            replace(scheme,native_areas=tuple(amended)))
        new_identity=catalogue.decoded_catalogue(files,self.mrpt)["maps"][0]["source_identity_sha256"]
        with self.assertRaises((ValueError,TypeError)):
            split_rpc.preview(files,111,10,0,1,new_identity,self.mrpt)

    def test_unknown_grid_registration_or_wrong_floor_not_inferred(self):
        files,identity=self.sample()
        # A non-native canvas X/Y is not an allowed input, and impossible
        # manual sidecar floor labels are not part of this API at all.
        with self.assertRaises((ValueError,TypeError)):
            split_rpc.preview(files,111,10,231.95,148.42,identity,self.mrpt)
        with self.assertRaises((ValueError,TypeError)):
            split_rpc.preview(files,111,10,0,1,identity,self.mrpt,
                              language="any")

    def test_no_network_or_device_write_and_raw_rpc_is_never_public(self):
        source=Path(split_rpc.__file__).read_text()
        for forbidden in ("import socket","subprocess","paramiko",
                          "urllib.request","requests.get","asyncio",
                          "call_service(", "sendCommand(", "miio.send(",
                          "vacuum.start","os.replace(","open("):
            self.assertNotIn(forbidden,source)


if __name__=="__main__":
    unittest.main()

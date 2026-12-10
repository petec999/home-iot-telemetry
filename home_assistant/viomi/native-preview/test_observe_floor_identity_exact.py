#!/usr/bin/env python3
"""Actual pinned MRPT fixtures for independent archival association."""
import hashlib
import unittest

import observe_floor_identity_exact as exact
import audit_fresh_native_baseline as baseline
import audit_fresh_scheme_semantics as sections
import mqtt_floor_advisory as channel
import test_audit_fresh_scheme_semantics as fixture

ROOT = "mnt/UDISK/"
CAT = ROOT + "log/customer_map_list_path.plan"


class ExactIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.decoder = fixture.load_pinned()

    def source(self, mid, raw, finished, *, catalogue=b"PRIVATE_CATALOGUE",
               unfinished=False):
        grid = sections.scheme_sections(raw, self.decoder)["grid"]
        files = {
            ROOT+"log/carto_slam.data": sections.scheme_sections(
                fixture.scheme(cells=finished), self.decoder)["grid"],
            ROOT+"log/resume_data.info": b"resume",
            CAT: catalogue,
            ROOT+"log/scheme_data.info"+str(mid): raw,
            ROOT+"config/memory_map_specail.ini": b"",
        }
        if unfinished:
            files[ROOT+"log/unfinished_carto_slam.data"] = grid
            files[ROOT+"log/unfinished_data.info"] = b"unfinished"
        manifest = {
            "format": "viomi-native-readonly-evidence-v1",
            "matching_read_passes": 2, "transport": "authorized-ssh",
            "remote_write_requested": False,
            "inventory": {
                "directories": {"mnt/UDISK/log":"present", "mnt/UDISK/config":"present",
                                "data/log":"missing", "data/config":"missing"},
                "candidates": dict.fromkeys(set(files) | {
                    ROOT+"config/"+p for p in ("followWall-icp-params.ini",
                        "map_builder.lua","sparse_pose_graph.lua")}, "regular"),
            },
            "analysis": {"structure_status":"candidate_parsed",
                         "selected_candidate_root":"mnt/UDISK",
                         "candidate_validation": {
                             "map_id":mid,
                             "finished_grid":{"cells_sha256":hashlib.sha256(finished).hexdigest()},
                             "simulation_eligible":True, "simulation_review_flags":[],
                             "scheme_matches_finished_grid": (
                                 baseline.grid_audit.grid_prefix(grid)["cells"] == finished),
                         }},
        }
        self.rehash(manifest, files)
        return manifest, files

    def rehash(self, manifest, files):
        manifest["files"] = {k:{"bytes":len(v),"sha256":hashlib.sha256(v).hexdigest()}
                             for k,v in files.items()}

    def sources(self, *, changed_scheme=None, coherent=False):
        cells = b"\x00\x01\x80\xff"
        old = fixture.scheme(path_x=0.0)
        live = changed_scheme if changed_scheme is not None else fixture.scheme(x=4.75,path_x=0.0)
        observed = self.source(10, live, cells if coherent else b"\x00\x01\x80\x01",
                               unfinished=True)
        parter = self.source(10, old, cells)
        upstairs_cells = b"\x01\x01\x01\x01"
        pietro = self.source(20, fixture.scheme(cells=upstairs_cells),
                             upstairs_cells, catalogue=b"OTHER_PRIVATE_CATALOGUE")
        return observed, {"parter":parter,"pietro":pietro}

    def inspect(self, live, saved):
        out = exact.inspect(*live, saved, self.decoder)
        for key in ("physical_floor_confirmed","active_floor_confirmation",
                    "firmware_map_write_authorized","navigation_authorized",
                    "restore_authorized","room_cleaning_authorized",
                    "capture_provenance_verified_by_caller"):
            self.assertIs(out[key],False)
        for secret in ("PRIVATE_CATALOGUE","cells_sha256","finished_map_id"):
            self.assertNotIn(secret,repr(out))
        return out

    def test_exact_pose_only_with_incoherent_slam_is_advisory(self):
        live,saved=self.sources()
        r=self.inspect(live,saved)
        self.assertEqual(r["archive_content_candidate"],"parter")
        self.assertTrue(r["archive_association_unique"])
        self.assertTrue(r["archived_floor_comparisons"][0]["raw_non_pose_sections_exact"])
        self.assertEqual(r["live_checkpoint"]["scheme_vs_finished_changed_cells"],1)
        self.assertEqual(r["checkpoint_reference_failed_checks"],["scheme_matches_finished_grid"])
        self.assertFalse(r["checkpoint_reference_gate_passed"])
        self.assertFalse(r["live_checkpoint"]["checkpoint_qualified_for_navigation"])
        # Check compatibility of the report shape only; this does not publish.
        wire=channel.sanitized(r,r["observed_at_epoch"])
        self.assertEqual(wire["archive_content_candidate"],"parter")
        self.assertFalse(wire["navigation_authorized"])

    def test_exact_match_with_coherent_slam_still_not_navigation(self):
        live,saved=self.sources(coherent=True)
        r=self.inspect(live,saved)
        self.assertEqual(r["archive_content_candidate"],"parter")
        self.assertTrue(r["checkpoint_reference_gate_passed"])
        self.assertFalse(r["live_checkpoint"]["checkpoint_qualified_for_navigation"])

    def test_numeric_equality_cannot_hide_static_byte_change(self):
        live,saved=self.sources(changed_scheme=fixture.scheme(path_x=-0.0))
        old=exact.observer.inspect(*live,saved,self.decoder)
        self.assertEqual(old["archive_content_candidate"],"parter")
        r=self.inspect(live,saved)
        self.assertIsNone(r["archive_content_candidate"])
        self.assertFalse(r["archived_floor_comparisons"][0]["raw_non_pose_sections_exact"])
        self.assertFalse(r["archive_association_unique"])
        with self.assertRaises(ValueError):
            channel.sanitized(r,r["observed_at_epoch"])

    def test_geometry_and_catalogue_changes_refuse_association(self):
        live,saved=self.sources(changed_scheme=fixture.scheme(area_id=5,path_x=0.0))
        self.assertIsNone(self.inspect(live,saved)["archive_content_candidate"])
        live,saved=self.sources()
        live[1][CAT]=b"other"
        self.rehash(*live)
        self.assertIsNone(self.inspect(live,saved)["archive_content_candidate"])

    def test_ambiguous_reference_missing_capture_or_tampered_member_refused(self):
        live,saved=self.sources()
        for bad in ({"parter":saved["parter"],"pietro":saved["parter"]},
                    {"parter":saved["parter"]}):
            with self.assertRaises(ValueError):
                self.inspect(live,bad)
        live[0]["matching_read_passes"]=1
        with self.assertRaises(ValueError):
            self.inspect(live,saved)
        live,saved=self.sources()
        live[1][CAT]=b"tamper"
        with self.assertRaises(ValueError):
            self.inspect(live,saved)
        live,saved=self.sources()
        saved["parter"][1][CAT]=b"tamper"
        with self.assertRaises(ValueError):
            self.inspect(live,saved)

    def test_unexpected_and_partial_inventory_refused(self):
        live,saved=self.sources()
        path=ROOT+"log/unfinished_data.info"
        live[1].pop(path)
        live[0]["inventory"]["candidates"].pop(path)
        self.rehash(*live)
        with self.assertRaises(ValueError):
            self.inspect(live,saved)
        live,saved=self.sources()
        live[1][ROOT+"log/unexpected.dat"]=b"unknown"
        self.rehash(*live)
        with self.assertRaises(ValueError):
            self.inspect(live,saved)

if __name__=="__main__":
    unittest.main()

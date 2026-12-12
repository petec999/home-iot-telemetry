#!/usr/bin/env python3
"""Synthetic publisher boundary checks, no actual MQTT or device access."""
import json
import struct
import unittest
from unittest import mock

import publish_archival_floor_exact as publisher
from test_mqtt_floor_advisory import fixture, NOW


def exact_fixture():
    r = fixture()
    r.update(identity_evidence_method=publisher.observer.METHOD,
             capture_provenance_verified_by_caller=True,
             owner_pinned_archives_unchanged=True,
             fresh_docked_guards_passed=2,
             archive_association_unique=True,
             firmware_map_write_authorized=False,
             persistence_verified=False,
             checkpoint_reference_gate_passed=False,
             checkpoint_reference_failed_checks=["scheme_matches_finished_grid"])
    for row in r["archived_floor_comparisons"]:
        row["raw_non_pose_sections_exact"] = row["archive_content_candidate"]
    return r


class PublishExactTests(unittest.TestCase):
    def run_report(self, report):
        publish=mock.Mock(return_value={"result":"synthetic"})
        result=publisher.run(observe=lambda:print(json.dumps(report)),
                             publish=publish, clock=lambda:NOW)
        return result,publish

    def test_publishes_only_sanitized_existing_sensor_contract(self):
        r=exact_fixture()
        r["private_name"]="PRIVATE_NEVER_EXPORT"
        r["archived_floor_comparisons"][0]["private_id"]="PRIVATE_NEVER_EXPORT"
        result,publish=self.run_report(r)
        self.assertEqual(result["outcome"],"completed")
        publish.assert_called_once()
        safe=publish.call_args.args[0]
        self.assertNotIn("PRIVATE_NEVER_EXPORT",repr(safe))
        self.assertEqual(publish.call_args.kwargs["now"],NOW)
        self.assertEqual(safe["archive_content_candidate"],"parter")
        self.assertFalse(safe["navigation_authorized"])
        self.assertEqual(result["scheme_vs_finished_changed_cells"],9965)
        self.assertFalse(result["floor_control_changed"])
        self.assertEqual(result["robot_commands"],0)

    def test_refuses_legacy_offline_stale_or_unsafe_report(self):
        variants=[fixture()]
        for key,value in (
            ("capture_provenance_verified_by_caller",False),
            ("owner_pinned_archives_unchanged",False),
            ("fresh_docked_guards_passed",1),
            ("archive_association_unique",False),
            ("firmware_map_write_authorized",True),
            ("persistence_verified",True),
            ("observed_at_epoch",NOW-181),
            ("checkpoint_reference_gate_passed",True),
            ("checkpoint_reference_failed_checks",[]),
        ):
            r=exact_fixture()
            r[key]=value
            variants.append(r)
        for r in variants:
            result,publish=self.run_report(r)
            self.assertEqual(result["outcome"],"refused")
            publish.assert_not_called()

    def test_raw_section_evidence_cannot_be_forged_or_ambiguous(self):
        for i,value in ((0,False),(1,True)):
            r=exact_fixture()
            r["archived_floor_comparisons"][i]["raw_non_pose_sections_exact"]=value
            result,publish=self.run_report(r)
            self.assertEqual(result["outcome"],"refused")
            publish.assert_not_called()

    def test_observer_failure_never_publishes(self):
        def fail():
            raise struct.error("PRIVATE_NEVER_EXPORT")
        publish=mock.Mock()
        result=publisher.run(observe=fail,publish=publish,clock=lambda:NOW)
        self.assertEqual(result["outcome"],"refused")
        self.assertNotIn("PRIVATE_NEVER_EXPORT",repr(result))
        publish.assert_not_called()

if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exact read-only archive association, independent of live SLAM readiness.

Reuse the existing observer's inventory, decoder, distinct-reference and
metric-frame guards. Require additional exact raw-section identity and
owner-pinned archive provenance. No MQTT publication or device control.
"""
from __future__ import annotations

import json
import struct
import audit_fresh_native_baseline as baseline
import audit_fresh_scheme_semantics as scheme
import observe_floor_identity as observer

METHOD = "exact_non_pose_sections_v2"


def inspect(live, files, saved, decoder):
    """Pure classifier; the trusted caller independently verifies archive pins.

    This cannot attest capture freshness or disk provenance by itself.
    Production main obtains the capture and rechecks pins under the existing
    lock, with the fresh docked guard before and after the two-pass read.
    """
    baseline.need(type(saved) is dict and set(saved) == set(baseline.LABELS))
    current = baseline.verified_members(live, files)
    refs = {label: baseline.verified_members(*saved[label])
            for label in baseline.LABELS}
    # The existing observer already requires distinct archive IDs/grids,
    # matching live raw finished grid SHA, an eligible decoded candidate
    # and recognized complete inventory, even if scheme and SLAM differ.
    old = observer.inspect(live, files, saved, decoder)
    details = baseline.qualification_details(live, files)
    matches = []
    records = []
    for row in old["archived_floor_comparisons"]:
        label = row["floor"]
        exact = scheme.compare(current, refs[label], decoder)
        raw_equal = (exact.get("status") == "complete_reconstructed_grammar"
                     and exact.get("raw_section_comparison_complete") is True
                     and exact.get("static_archival_association_supported") is True)
        qualified = row["stable_scheme_sections_qualified"] is True and raw_equal
        match = (row["same_map_id"] is True and
                 row["same_map_catalogue"] is True and
                 row["same_static_scheme_grid"] is True and qualified)
        if match:
            matches.append(label)
        records.append({
            **row,
            "stable_scheme_sections_qualified": qualified,
            "archive_content_candidate": match,
            "raw_non_pose_sections_exact": raw_equal,
            "two_pose_section_changed": (bool(exact["changed_sections"])
                                         if match else None),
        })
    candidate = matches[0] if len(matches) == 1 else None
    # Do not let stale derived fields from the previous observer survive.
    checkpoint = dict(old["live_checkpoint"])
    checkpoint["finished_grid_identical_to_archived"] = (
        checkpoint["scheme_vs_finished_same_cells"] and candidate is not None)
    return {
        **old,
        "outcome": "completed",
        "identity_evidence_method": METHOD,
        "archive_content_candidate": candidate,
        "archived_floor_comparisons": records,
        "live_checkpoint": checkpoint,
        "archive_association_unique": candidate is not None,
        "checkpoint_reference_gate_passed": details["all_reference_conditions_pass"],
        "checkpoint_reference_failed_checks": details["failed_checks"],
        "capture_provenance_verified_by_caller": False,
        "physical_floor_confirmed": False,
        "active_floor_confirmation": False,
        "firmware_map_write_authorized": False,
        "persistence_verified": False,
        "navigation_authorized": False,
        "restore_authorized": False,
        "room_cleaning_authorized": False,
        "robot_commands": 0,
        "robot_file_writes": 0,
        "ha_config_writes": 0,
    }


def main():
    import native_mrpt
    # Only this path can add provenance; baseline.main emits the result
    # after checking the original pins and archives again. No publishing.
    def verified_inspector(live, files, saved):
        out = inspect(live, files, saved, native_mrpt)
        out["capture_provenance_verified_by_caller"] = True
        out["owner_pinned_archives_unchanged"] = True
        out["fresh_docked_guards_passed"] = 2
        return out
    baseline.main(capture_inspector=verified_inspector, fresh_docked=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, TypeError, KeyError,
            ImportError, AttributeError, OverflowError, UnicodeError, struct.error):
        print(json.dumps({"outcome": "refused",
                          "reason": "exact_archive_observation_unqualified",
                          "archive_content_candidate": None,
                          "physical_floor_confirmed": False,
                          "navigation_authorized": False,
                          "firmware_map_write_authorized": False,
                          "robot_commands": 0, "robot_file_writes": 0,
                          "ha_config_writes": 0}, allow_nan=False))
        raise SystemExit(2) from None

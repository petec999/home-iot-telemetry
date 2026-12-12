#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One-shot exact archival observation -> existing local diagnostic sensor.

No discovery change, configuration edit, retained state, robot commands,
native writes, or Floor Control mutation. Only a fresh, unique, verified
association is eligible for the existing allowlisted MQTT publisher.
"""
from __future__ import annotations

import contextlib
import io
import json
import struct
import time

import observe_floor_identity_exact as observer
import mqtt_floor_advisory as channel


def checked_report(report, now):
    """Refuse legacy, pure/offline, ambiguous or stale observations."""
    channel.require(type(report) is dict and
                    report.get("identity_evidence_method") == observer.METHOD and
                    report.get("capture_provenance_verified_by_caller") is True and
                    report.get("owner_pinned_archives_unchanged") is True and
                    type(report.get("fresh_docked_guards_passed")) is int and
                    report["fresh_docked_guards_passed"] == 2 and
                    report.get("archive_association_unique") is True,
                    "Exact fresh archive association required")
    for key in ("firmware_map_write_authorized", "persistence_verified"):
        channel.require(report.get(key) is False, "Unexpected write or persistence flag")
    # Keep the existing freshness, identity, zero-mutation and privacy guard.
    safe = channel.sanitized(report, now)
    rows = report["archived_floor_comparisons"]
    for row in rows:
        channel.require(type(row.get("raw_non_pose_sections_exact")) is bool and
                        row["raw_non_pose_sections_exact"] ==
                        row["archive_content_candidate"],
                        "Conflicting exact section evidence")
    failures = report.get("checkpoint_reference_failed_checks")
    gate = report.get("checkpoint_reference_gate_passed")
    channel.require(type(failures) is list and
                    all(type(x) is str for x in failures) and
                    type(gate) is bool and gate == (not failures),
                    "Inconsistent checkpoint classification")
    channel.require(("scheme_matches_finished_grid" not in failures) ==
                    safe["live_checkpoint"]["scheme_vs_finished_same_cells"],
                    "Checkpoint grid evidence disagrees")
    return safe


def run(*, observe=observer.main, publish=channel.publish, clock=time.time):
    stream = io.StringIO()
    try:
        with contextlib.redirect_stdout(stream):
            observe()
        report = json.loads(stream.getvalue())
        now = int(clock())
        safe = checked_report(report, now)
        result = publish(safe, now=now)
        return {
            "outcome": "completed",
            "identity_evidence_method": observer.METHOD,
            "archive_content_candidate": safe["archive_content_candidate"],
            "scheme_vs_finished_changed_cells":
                safe["live_checkpoint"]["scheme_vs_finished_changed_cells"],
            "checkpoint_reference_gate_passed": report["checkpoint_reference_gate_passed"],
            "published": True,
            "publisher_result": result,
            "physical_floor_confirmed": False,
            "firmware_map_write_authorized": False,
            "navigation_authorized": False,
            "floor_control_changed": False,
            "robot_commands": 0,
            "robot_file_writes": 0,
            "ha_config_writes": 0,
        }
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, ImportError,
            AttributeError, OverflowError, UnicodeError, struct.error) as error:
        return {
            "outcome": "refused",
            "error_type": type(error).__name__,
            "publication_confirmed": False,
            "physical_floor_confirmed": False,
            "firmware_map_write_authorized": False,
            "navigation_authorized": False,
            "floor_control_changed": False,
            "robot_commands": 0,
            "robot_file_writes": 0,
            "ha_config_writes": 0,
        }


def main():
    report = run()
    print(json.dumps(report, allow_nan=False))
    return 0 if report["outcome"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())

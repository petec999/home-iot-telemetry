#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline classification of two independently captured native snapshots.

The caller must supply authentic, complete, independently acquired captures.
This module cannot attest acquisition provenance, freshness, physical floor,
idle state, writer isolation or persisted state. Equality is evidence only.
Never performs I/O, emits private bytes or authorizes a write or rollback.
"""
from __future__ import annotations

import native_map_catalogue as catalogue
import native_rename_preflight as archives
import native_rename_transaction as transaction


def classify(candidate, first, second, intent_raw, archive_raw, workspace_png,
             mrpt, **pins):
    """Classify exact bytes against a separately rebuilt private candidate.

    Compare the entire member inventory, including opaque lifecycle members.
    Do not infer native identity from a map label, similar grid, or catalogue
    alone. Both captures must agree. Unexpected post-operation data is never
    treated as permission to replace it with an archived copy.
    """
    transaction.recheck(candidate, intent_raw, archive_raw, workspace_png,
                        mrpt, **pins)
    baseline = dict(archives.archive_files(archive_raw))
    proposed = {**baseline, catalogue.NAME: candidate.proposed_catalogue}
    consistent = False
    relation = "invalid_capture"
    try:
        a = dict(catalogue.select(first))
        b = dict(catalogue.select(second))
        consistent = a == b
        if not consistent:
            relation = "captures_differ"
        elif a == baseline:
            relation = "exact_original"
        elif a == proposed:
            relation = "exact_proposed"
        elif set(a) != set(baseline):
            relation = "unexpected_member_inventory"
        elif any(a[k] != baseline[k] for k in baseline if k != catalogue.NAME):
            relation = "unexpected_non_catalogue_bytes"
        else:
            relation = "unexpected_catalogue_bytes"
    except (ValueError, TypeError, KeyError):
        pass
    return {
        "format": "viomi-native-rename-capture-comparison-v1",
        "capture_pair_byte_identical": consistent,
        "observed_snapshot_relation": relation,
        "exact_original_snapshot_observed": relation == "exact_original",
        "exact_proposed_snapshot_observed": relation == "exact_proposed",
        "capture_provenance_verified": False,
        "capture_freshness_verified": False,
        "physical_floor_verified": False,
        "writer_isolation_verified": False,
        "persistence_verified": False,
        "firmware_map_write_authorized": False,
        "rollback_authorized": False,
        "navigation_authorized": False,
        "robot_commands": 0,
        "filesystem_writes": 0,
    }

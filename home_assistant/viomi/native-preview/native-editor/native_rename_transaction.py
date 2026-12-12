#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Private in-memory preparation of a reversible single-catalogue rename.

NOT a firmware writer, restore archive, RPC or installation interface.
Nothing is read from disk, sent to a robot, or written. No candidate bytes
are returned by the existing public preview or HA service.

The caller supplies independently pinned archive/PNG bytes and a GUI
intent. Preserve EVERY captured member, including opaque lifecycle files.
The candidate deliberately has no public serialization or transport API.
A real installation requires separate fresh device identity, snapshot,
writer isolation, rollback journal, post-reboot evidence and authorization.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib

import customer_map_codec as customers
import native_map_catalogue as catalogue
import native_room_name_preview as preview
import native_workspace_rename_intent as intent
import native_rename_guard as guard


def need(ok):
    if not ok:
        raise ValueError("Unqualified private catalogue candidate")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprints(files):
    return tuple(sorted((k,sha(v)) for k,v in catalogue.select(files).items()))


@dataclass(frozen=True,slots=True,repr=False)
class PrivateCandidate:
    # Private evidence only; never embed in HA responses or GitHub.
    source_archive_sha256:str
    source_workspace_sha256:str
    source_intent_sha256:str
    baseline_fingerprints:tuple[tuple[str,str],...]
    proposed_fingerprints:tuple[tuple[str,str],...]
    original_catalogue:bytes=field(repr=False)
    proposed_catalogue:bytes=field(repr=False)
    exact_plan_name_mirror_updates:int=0


def _prepare(intent_raw,archive_raw,workspace_png,mrpt,*,archive_label,
             expected_archive_sha256,expected_workspace_sha256):
    files,args=intent._resolve(intent_raw,archive_raw,workspace_png,mrpt,
        archive_label=archive_label,expected_archive_sha256=expected_archive_sha256,
        expected_workspace_sha256=expected_workspace_sha256)
    before=dict(files)
    candidate,report=preview._evaluate(before,mrpt,**args)
    after={**before,catalogue.NAME:candidate}
    # Independent strict readback of the actual proposed bytes.
    checked=guard.verify(before,after,mrpt,
        **{k:v for k,v in args.items() if k!="update_exact_plan_name_mirrors"})
    need(checked["only_target_room_name_changed"] is True and
         checked["all_non_catalogue_files_byte_identical"] is True and
         checked["exact_mirror_name_updates"]==report["exact_plan_name_mirrors_previewed"] and
         checked["firmware_map_write_authorized"] is False and
         checked["navigation_authorized"] is False and
         files==before)
    original=before[catalogue.NAME]
    need(original!=candidate and
         customers.encode(customers.verified_roundtrip(candidate))==candidate)
    # Restoration simulation uses the exact original bytes rather than a
    # reverse rename, which could overwrite a preexisting plan-specific name.
    restored={**after,catalogue.NAME:original}
    need(restored==before and
         customers.encode(customers.verified_roundtrip(original))==original)
    return PrivateCandidate(sha(archive_raw),sha(workspace_png),sha(intent_raw),
                            fingerprints(before),fingerprints(after),original,
                            candidate,checked["exact_mirror_name_updates"])


def prepare(intent_raw,archive_raw,workspace_png,mrpt,*,archive_label,
            expected_archive_sha256,expected_workspace_sha256):
    """Return a private candidate, with no side effects or write authority."""
    return _prepare(intent_raw,archive_raw,workspace_png,mrpt,
        archive_label=archive_label,expected_archive_sha256=expected_archive_sha256,
        expected_workspace_sha256=expected_workspace_sha256)


def recheck(candidate,intent_raw,archive_raw,workspace_png,mrpt,**pins):
    """Rebuild from trusted source and reject any stale/modified candidate."""
    need(type(candidate) is PrivateCandidate)
    rebuilt=_prepare(intent_raw,archive_raw,workspace_png,mrpt,**pins)
    need(rebuilt==candidate)
    return {
        "format":"viomi-private-native-rename-candidate-review-v1",
        "hypothetical_catalogue_candidate_verified":True,
        "changed_native_file_count":1,
        "all_other_snapshot_members_preserved":True,
        "exact_original_restoration_simulated":True,
        "candidate_rebuilt_from_pinned_sources":True,
        "exact_plan_name_mirror_updates":rebuilt.exact_plan_name_mirror_updates,
        "candidate_is_restore_archive":False,
        "device_installation_verified":False,
        "physical_floor_verified":False,
        "persistence_verified":False,
        "firmware_map_write_authorized":False,
        "navigation_authorized":False,
        "robot_commands":0,"filesystem_writes":0,
    }


def recovery_preview(candidate,observed,intent_raw,archive_raw,workspace_png,mrpt,**pins):
    """Only simulate recovery from the EXACT proposed snapshot bytes.

    Recheck candidate from independently pinned original material first.
    Refuse even a single unrelated changed byte or file inventory change.
    A later real recovery protocol may need a different, explicitly approved
    procedure if a running firmware changes opaque state. Never overwrite
    it based on this offline check.
    """
    recheck(candidate,intent_raw,archive_raw,workspace_png,mrpt,**pins)
    files=dict(catalogue.select(observed))
    need(fingerprints(files)==candidate.proposed_fingerprints and
         files[catalogue.NAME]==candidate.proposed_catalogue)
    baseline,_=intent._resolve(intent_raw,archive_raw,workspace_png,mrpt,**pins)
    restored={**files,catalogue.NAME:candidate.original_catalogue}
    need(restored==baseline and fingerprints(restored)==candidate.baseline_fingerprints)
    return {"format":"viomi-native-rename-recovery-preview-v1",
            "expected_candidate_snapshot_matched":True,
            "original_snapshot_restored_in_memory_byte_exact":True,
            "firmware_map_write_authorized":False,
            "navigation_authorized":False,"persistence_verified":False,
            "robot_commands":0,"filesystem_writes":0}

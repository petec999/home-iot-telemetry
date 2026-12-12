#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline floor transfer model for a recognized but divergent source.

A source can be suitable for lossless evidence retention without being
suitable for navigation or restoration. Keep strict target qualification
and never boot the divergent source as an automatically approved rollback.
This is a pure byte/state model, not an installer or a live journal.
No SSH, filesystem writes, commands, firmware execution or HA API.
"""
from __future__ import annotations

import json
import struct
import zipfile

import native_rename_checkpoint_shadow as shadow
import native_map_catalogue as cat
import native_rename_preflight as preflight
import native_room_binding as binding

FORMAT="viomi-floor-transfer-shadow-v1"
MARKER=shadow.MARKER
CATALOGUE=cat.NAME


def need(ok):
    shadow.need(ok)


def reference(files,mrpt):
    f,obj,key,scheme=shadow.snapshot(files,mrpt)
    # A target is always a known coherent, complete five-member snapshot.
    need(set(f)=={CATALOGUE,key,MARKER}|shadow.FINISHED)
    need(f[MARKER]==b"")
    row=shadow.row_for(f,mrpt,obj.current.map_id)
    need(row["status"]=="qualified_read_only" and not row["issues"])
    sg=shadow.grid(scheme.grid_raw,mrpt)
    need(shadow.grid_difference(sg,shadow.grid(f[cat.SLAM],mrpt))==0)
    need(binding.match(obj.current,scheme,mrpt).cleaning_plan_rooms_reference_known_ids)
    return f,key,sg


def qualify(references,observed,mrpt):
    need(type(references) is dict and set(references)==set(shadow.LABELS))
    refs={k:reference(v,mrpt) for k,v in references.items()}
    a,b=(refs[k] for k in shadow.LABELS)
    need(a[1]!=b[1] and a[2]!=b[2] and a[0][CATALOGUE]!=b[0][CATALOGUE])
    source,obj,key,scheme=shadow.snapshot(observed,mrpt)
    need(set(source) in ({CATALOGUE,key,MARKER}|shadow.FINISHED,
                         {CATALOGUE,key,MARKER}|shadow.FINISHED|shadow.UNFINISHED))
    need(source[MARKER]==b"")
    matches=[k for k in shadow.LABELS if shadow.association(refs[k][0],source,mrpt)]
    need(len(matches)==1)
    label=matches[0]
    target_label=next(k for k in shadow.LABELS if k!=label)
    sg=shadow.grid(scheme.grid_raw,mrpt)
    delta=shadow.grid_difference(sg,shadow.grid(source[cat.SLAM],mrpt))
    unfinished=(shadow.grid_difference(sg,shadow.grid(source["log/unfinished_carto_slam.data"],mrpt))
                if shadow.UNFINISHED<=source.keys() else None)
    row=shadow.row_for(source,mrpt,obj.current.map_id)
    need(row["issues"]==([shadow.GRID_ISSUE] if delta else []) and
         row["status"]==("unqualified_read_only" if delta else "qualified_read_only"))
    need(binding.match(obj.current,scheme,mrpt).cleaning_plan_rooms_reference_known_ids)
    return source,refs[target_label][0],label,target_label,delta,unfinished


def state(live,staged,quarantined):
    return (dict(live),dict(staged),dict(quarantined))


def prefixes(source,target):
    """Enumerate exact expected states of a proposed isolated transfer.

    The marker is never a transfer member. Full original bytes already
    belong to a separately verified immutable backup BEFORE these steps.
    Target catalogue is published last; partial states are never bootable.
    """
    need(source.get(MARKER)==target.get(MARKER)==b"")
    need(CATALOGUE in source and CATALOGUE in target)
    live=dict(source)
    staged={k:v for k,v in target.items() if k!=MARKER}
    quarantined={}
    out=[state(live,staged,quarantined)]
    for name in sorted(set(staged)-{CATALOGUE}):
        if name in live:
            quarantined[name]=live[name]
        live[name]=staged.pop(name)
        out.append(state(live,staged,quarantined))
    for name in sorted(set(source)-set(target)):
        quarantined[name]=live.pop(name)
        out.append(state(live,staged,quarantined))
    quarantined[CATALOGUE]=live[CATALOGUE]
    live[CATALOGUE]=staged.pop(CATALOGUE)
    out.append(state(live,staged,quarantined))
    need(live==target and not staged and
         all(source[k]==v for k,v in quarantined.items()) and
         MARKER not in quarantined and
         all(x[0][MARKER]==b"" for x in out))
    return out


def classify(source,target,backup,observed):
    """Recognize only an exact prefix of this plan, never arbitrary mixtures.

    An exact prefix is a simulated resume point, NOT permission to run it.
    Require all original bytes, all remaining staged bytes and all saved
    old members. Unknown state is a hard refusal, not blind rollback.
    """
    if backup!=source:
        return None
    expected=prefixes(source,target)
    matched=[i for i,row in enumerate(expected) if row==observed]
    return matched[0] if len(matched)==1 else None


def simulate(source,target):
    source_before=dict(source);target_before=dict(target)
    backup=dict(source)
    expected=prefixes(source,target)
    trials=0;refused=0
    for cut,row in enumerate(expected):
        need(classify(source,target,backup,row)==cut)
        # Reconstruct the remaining steps as an abstract state sequence.
        # This is NOT a filesystem or crash-durability test.
        end=expected[-1]
        need(end[0]==target and not end[1])
        need(all(backup[k]==v for k,v in row[2].items()))
        need(row[0][MARKER]==b"")
        trials+=1
        for index,files in enumerate(row):
            for name in files:
                altered=state(*row)
                altered[index][name]=files[name]+b"\x00"
                need(classify(source,target,backup,altered) is None)
                refused+=1
        bad=dict(backup)
        bad[CATALOGUE]+=b"\x00"
        need(classify(source,target,bad,row) is None)
        refused+=1
    need(source==source_before and target==target_before and backup==source)
    return {"modeled_transfer_steps":len(expected)-1,
            "exact_interruption_prefixes_verified":trials,
            "altered_state_and_backup_refusals":refused,
            "original_all_members_preserved_in_memory":True,
            "marker_never_transferred":True,
            "catalogue_published_last_in_model":True,
            "target_bytes_exact_at_model_end":True,
            "filesystem_crash_durability_verified":False,
            "divergent_source_boot_qualified":False}


def run(mrpt, *, simulator=simulate):
    paths=shadow.stored_inventory()
    selected=paths[-1]
    pin_read=shadow.fixed_file(shadow.PINS,4096,private=True)
    pins=shadow.source_pins(pin_read[0])
    raw_refs={}
    refs={}
    for label in shadow.LABELS:
        path=shadow.FLOORS/(label+".zip")
        raw_refs[label]=shadow.fixed_file(path,preflight.MAX_ARCHIVE)
        need(shadow.sha(raw_refs[label][0])==pins[label]["archive_sha256"])
        refs[label]=preflight.archive_files(raw_refs[label][0])
    raw=shadow.fixed_file(selected,preflight.MAX_ARCHIVE)
    observed=preflight.archive_files(raw[0])
    source,target,label,destination,delta,unfinished=qualify(refs,observed,mrpt)
    result=simulator(source,target)
    need(shadow.stored_inventory()==paths and
         shadow.fixed_file(shadow.PINS,4096,private=True)==pin_read and
         shadow.fixed_file(selected,preflight.MAX_ARCHIVE)==raw and
         all(shadow.fixed_file(shadow.FLOORS/(k+".zip"),preflight.MAX_ARCHIVE)==v
             for k,v in raw_refs.items()))
    return {"outcome":"completed","source":"newest_stored_double_read_zip",
            "source_archive_candidate":label,"hypothetical_target":destination,
            "source_member_count":len(source),"target_member_count":len(target),
            "scheme_vs_finished_changed_cells":delta,
            "scheme_vs_unfinished_changed_cells":unfinished,
            "owner_pinned_reference_count":2,"strict_target_qualified":True,
            "source_checkpoint_coherent":delta==0,
            "source_and_reference_archives_unchanged":True,**result}


def main():
    flags={"format":FORMAT,"diagnostic_only":True,
           "stored_snapshot_is_live_capture":False,"physical_floor_confirmed":False,
           "writer_isolation_verified":False,"persistence_verified":False,
           "firmware_map_write_authorized":False,"restore_authorized":False,
           "navigation_authorized":False,"room_cleaning_authorized":False,
           "robot_commands":0,"ssh_connections":0,"robot_file_writes":0,
           "ha_config_writes":0,"private_bytes_exported":False}
    try:
        import native_mrpt
        result=run(native_mrpt)
        code=0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,
            OverflowError,UnicodeError,struct.error,zipfile.BadZipFile,ImportError):
        result={"outcome":"refused","reason":"stored_transfer_model_preconditions_not_met"}
        code=2
    print(json.dumps({**result,**flags},allow_nan=False))
    return code


if __name__=="__main__":
    raise SystemExit(main())

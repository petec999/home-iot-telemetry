#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline Viomi candidate evidence vs BOTH verified archival floor references.

No robot SSH, HA API, file edits, navigation permissions, private map hashes
or coordinates in output. Labels mean archival grid/catalog alignment ONLY;
they never certify where the physical robot was or which checkpoint is valid.
Exact per-cell three-way overlap statistics are derived solely from saved ZIPs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import audit_stored_checkpoint_timeline as previous
import audit_scheme_grid_consistency as grids

FLOORS=("parter","pietro")
FLOOR_DIR=Path("/config/viomi-map-manager/floor-control")
FORMAT="viomi-private-checkpoint-timeline-v2"


def require(ok,reason):
    if not ok: raise ValueError(reason)


def archive_reference(files):
    """Require one complete saved scheme and a matching completed grid."""
    names=previous.archive.catalogue(files)
    require(len(names)==1 and previous.CATALOG in files,
            "Incomplete stored floor reference")
    scheme=previous.grid(files,names[0],True)
    finished=previous.grid(files,previous.FINISHED)
    require(scheme is not None and finished is not None and
            previous.delta(scheme,finished).get("same_cells") is True,
            "Floor reference scheme/finished mismatch")
    return (names[0],hashlib.sha256(files[previous.CATALOG]).hexdigest(),
            hashlib.sha256(scheme["cells"]).hexdigest())


def parse_references():
    require(FLOOR_DIR.is_dir() and not FLOOR_DIR.is_symlink(),
            "Invalid private floor-reference directory")
    result={}
    ids=set()
    for floor in FLOORS:
        path=FLOOR_DIR/(floor+".zip")
        files=previous.verify_archive(path)
        key=archive_reference(files)
        require(key not in ids,"Ambiguous or duplicated saved floor reference")
        ids.add(key)
        result[floor]=files
    require(len(ids)==2 and len({previous.archive.catalogue(x)[0]
                                 for x in result.values()})==2,
            "Reference floor schemes are not distinct")
    return result


def map_statistics(files):
    names=previous.archive.catalogue(files)
    source=previous.grid(files,names[0],True) if len(names)==1 else None
    finished=previous.grid(files,previous.FINISHED)
    unfinished=previous.grid(files,previous.UNFINISHED)
    trio=grids.three_way_grid_patterns(source,finished,unfinished)
    if not trio["comparable"]:
        return {"comparable":False,"reason":"a_complete_three_way_grid_is_missing"}
    keys=("all_three_equal","only_finished_differs",
          "only_unfinished_differs",
          "finished_and_unfinished_changed_to_same_value",
          "all_three_values_differ","cell_count")
    return {"comparable":True,**{key:trio[key] for key in keys},
            "source_is_scheme_not_floor_confirmation":True}


def review_row(files,references):
    views={floor:previous.snapshot(files,reference)
           for floor,reference in references.items()}
    candidates=[floor for floor,report in views.items()
                if report["reference_grid_catalogue_aligned"]]
    require(len(candidates)<=1,
            "Current checkpoint matches both distinct references")
    chosen=candidates[0] if candidates else None
    # Compare raw current scheme/finished/unfinished even when the archives
    # do not match any reference. Never infer physical location from this.
    own=views["parter"]
    result={
        "status":"parsed",
        "checkpoint_state":own["state"],
        "archival_grid_catalogue_candidate":chosen,
        "archive_candidate_is_not_physical_floor_confirmation":True,
        "scheme_vs_finished":own["scheme_vs_finished"],
        "scheme_vs_unfinished":own["scheme_vs_unfinished"],
        "finished_vs_unfinished":own["finished_vs_unfinished"],
        "three_way_overlapping_changes":map_statistics(files),
    }
    result["reference_distances"]=(
        {role:views[chosen][role] for role in (
            "finished_vs_archived","unfinished_vs_archived")}
        if chosen else
        {"comparable":False,
         "reason":"neither_verified_archival_scheme_and_catalogue_matches"})
    return result


def review(references,snapshots):
    require(type(references) is dict and set(references)==set(FLOORS),
            "Need exactly two verified floor archives")
    require(1<=len(snapshots)<=previous.MAX_SNAPSHOTS,
            "Unsafe number of archived captures")
    # Verify both even when synthetic fixtures are directly supplied.
    keys={floor:archive_reference(files) for floor,files in references.items()}
    require(keys["parter"]!=keys["pietro"] and
            keys["parter"][0]!=keys["pietro"][0],
            "Saved floors are not distinct")
    rows=[]
    for timestamp,files in snapshots:
        require(type(timestamp) is str and
                timestamp.endswith("+00:00") and
                timestamp.count("T")==1,
                "Unrecognized capture UTC timestamp")
        try:row=review_row(files,references)
        except (ValueError,TypeError,KeyError):
            row={"status":"refused",
                 "reason":"snapshot_failed_reference_or_structure_validation"}
        rows.append({"capture_utc":timestamp,**row})
    counts={floor:sum(x.get("archival_grid_catalogue_candidate")==floor
                       for x in rows) for floor in FLOORS}
    return {
        "format":FORMAT,
        "source":"PREVIOUSLY_STORED_PRIVATE_ZIPS_ONLY",
        "capture_count":len(rows),
        "parsed_count":sum(x["status"]=="parsed" for x in rows),
        "archival_grid_catalogue_candidates_count":counts,
        "captures":rows,
        "physical_floor_confirmed":False,
        "active_floor_confirmation":False,
        "navigation_authorized":False,
        "restore_authorized":False,
        "room_cleaning_authorized":False,
        "ssh_connections":0,
        "robot_commands":0,
        "robot_file_writes":0,
        "ha_config_writes":0,
        "private_raw_data_in_output":False,
    }


def run(limit=previous.MAX_SNAPSHOTS):
    require(type(limit) is int and 1<=limit<=previous.MAX_SNAPSHOTS,
            "Unsafe capture count limit")
    require(previous.EVIDENCE.is_dir() and
            not previous.EVIDENCE.is_symlink(),
            "Missing private evidence directory")
    saved=parse_references()
    candidates=sorted(
        (p for p in previous.EVIDENCE.iterdir()
         if previous.STAMP.fullmatch(p.name)),
        key=lambda p:p.name)
    require(bool(candidates),"No stored checkpoint evidence")
    rows=[]
    for path in candidates[-limit:]:
        stamp=previous.utc_from_filename(path.name)
        try:files=previous.verify_archive(path)
        except (ValueError,KeyError,OSError,zipfile.BadZipFile):
            files={}
        rows.append((stamp,files))
    return review(saved,rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit",type=int,default=previous.MAX_SNAPSHOTS,
                        help="Up to 16 already stored evidence ZIPs")
    args=parser.parse_args()
    try:
        print(json.dumps(run(args.limit),allow_nan=False,
                         ensure_ascii=False,sort_keys=True))
    except (ValueError,KeyError,OSError,zipfile.BadZipFile):
        print(json.dumps({
            "format":FORMAT,"outcome":"refused",
            "reason":"private_archives_incomplete_or_not_supported",
            "ssh_connections":0,"robot_commands":0,
            "robot_file_writes":0,"navigation_authorized":False},
            sort_keys=True))
        return 2
    return 0


if __name__=="__main__":
    sys.exit(main())

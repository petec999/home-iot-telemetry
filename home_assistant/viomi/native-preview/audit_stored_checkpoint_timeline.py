#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline, private Viomi V8 checkpoint chronology: NO robot and NO HA writes.

Compare *already saved* two-pass candidate evidence ZIPs with the verified
parter reference ZIP. No SSH, no API requests, no vacuum services, no map
restoration and no mutation. Report ONLY redacted temporal states, grid cell
difference COUNTS, and safety flags; never output names, map IDs, hashes,
coordinates, geometry, raw bytes, or private map metadata.

An archival grid match is never proof of current physical floor or navigability.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

import diagnose_unfinished as archive
import audit_scheme_grid_consistency as grids

BASE=Path("/config/viomi-map-manager")
EVIDENCE=BASE/"evidence"
REFERENCE=BASE/"floor-control"/"parter.zip"
STAMP=re.compile(r"candidate-(\d{8})T(\d{6})(\d{6})Z-native\.zip\Z")
LOG="mnt/UDISK/log/"
CATALOG=LOG+"customer_map_list_path.plan"
FINISHED=LOG+"carto_slam.data"
UNFINISHED=LOG+"unfinished_carto_slam.data"
MAX_SNAPSHOTS=16
MAX_ZIP_BYTES=10*1024*1024
FORMAT="viomi-private-checkpoint-timeline-v1"


def require(ok,reason):
    if not ok: raise ValueError(reason)


def utc_from_filename(name):
    match=STAMP.fullmatch(name)
    require(match is not None, "Unrecognized candidate evidence name")
    day,clock,micros=match.groups()
    parsed=datetime.strptime(day+clock+micros,"%Y%m%d%H%M%S%f")
    return parsed.replace(tzinfo=timezone.utc).isoformat()


def verify_archive(path):
    """Reuse reviewed bounded ZIP parser and require full manifest provenance.

    Unlike a single-file ZIP read, require file hashes and sizes for EVERY raw
    entry plus remote_write_requested=False, not merely any matching count.
    """
    require(path.is_file() and not path.is_symlink() and
            path.stat().st_nlink==1 and
            0<path.stat().st_size<=MAX_ZIP_BYTES,
            "Unsafe private evidence archive")
    parsed=archive.read_evidence(path)
    require(parsed.get("capture_matches")==2 and
            parsed.get("archive_kind")=="private_double_read",
            "Archive is not a double-read capture")
    with zipfile.ZipFile(path,"r") as z:
        names=z.namelist()
        meta=[n for n in names if n.endswith("manifest.json")]
        require(len(meta)==1,"Ambiguous evidence manifest")
        with z.open(meta[0]) as stream:
            raw=stream.read(200001)
        require(0<len(raw)<=200000,"Excessive evidence manifest")
        manifest=json.loads(raw,object_pairs_hook=archive.no_duplicate_pairs,
                            parse_constant=lambda v: (_ for _ in ()).throw(
                                ValueError("Nonfinite JSON in manifest")))
    expected=manifest.get("files")
    files=parsed["files"]
    require(manifest.get("format")=="viomi-native-readonly-evidence-v1"
            and manifest.get("matching_read_passes")==2
            and manifest.get("remote_write_requested") is False
            and type(expected) is dict and set(expected)==set(files),
            "Archive manifest provenance is insufficient")
    for name,payload in files.items():
        entry=expected.get(name)
        require(type(entry) is dict
                and entry.get("bytes")==len(payload)
                and entry.get("sha256")==hashlib.sha256(payload).hexdigest(),
                "Archive contents differ from verified manifest")
    return files


def grid(files,key,is_scheme=False):
    data=files.get(key)
    if data is None: return None
    try: return grids.grid_prefix(data,scheme=is_scheme)
    except (ValueError,TypeError):return None


def delta(a,b):
    if a is None or b is None:
        return {"comparable":False,"reason":"grid_missing_or_unsupported"}
    found=grids.difference(a,b)
    if not found["comparable"]:
        return {"comparable":False,"reason":"metric_frame_changed"}
    return {"comparable":True,
            "same_cells":found["same_cells"],
            "changed_cells":found["changed_cells"],
            "fraction_changed":found["changed_fraction"]}


def snapshot(files,reference):
    names=archive.catalogue(files)
    # A scheme name and catalogue must agree with the verified archived
    # floor before comparing any finished/unfinished raster as its evolution.
    reference_schemes=archive.catalogue(reference)
    valid_scheme=(len(names)==len(reference_schemes)==1 and
                  names[0]==reference_schemes[0])
    matching_catalog=(CATALOG in files and CATALOG in reference and
                      files[CATALOG]==reference[CATALOG])
    anchored=bool(valid_scheme and matching_catalog)
    names_role="scheme" if valid_scheme else "unknown"
    ref_scheme=(grid(reference,reference_schemes[0],True)
                if len(reference_schemes)==1 else None)
    live_scheme=grid(files,names[0],True) if len(names)==1 else None
    archive_scheme_vs_live=(delta(ref_scheme,live_scheme)
                            if anchored else
                            {"comparable":False,"reason":"archive_scheme_unmatched"})
    # Same scheme name/catalog is only a static archival *hint*. Independently
    # require the archived grid cells and geometry to match before classifying
    # this capture as referencing that archival scheme.
    archive_align=(anchored and archive_scheme_vs_live["comparable"] and
                   archive_scheme_vs_live["same_cells"])
    finished=grid(files,FINISHED)
    unfinished=grid(files,UNFINISHED)
    reference_finished=grid(reference,FINISHED)
    present={name in files for name in (FINISHED,LOG+"resume_data.info")}
    unfinished_pair=[UNFINISHED in files,
                     LOG+"unfinished_data.info" in files]
    complete_finished=(FINISHED in files and
                       LOG+"resume_data.info" in files)
    incomplete_finished=(FINISHED in files)!=(LOG+"resume_data.info" in files)
    partial_unfinished=unfinished_pair[0]!=unfinished_pair[1]
    require(not incomplete_finished and not partial_unfinished,
            "Incomplete finished/unfinished pair")
    state=("finished_and_unfinished" if complete_finished and all(unfinished_pair)
           else "finished_only" if complete_finished
           else "unfinished_only" if all(unfinished_pair)
           else "no_complete_grid")
    require(state!="no_complete_grid","No complete native SLAM checkpoint")
    same_reference=bool(archive_align and
                        delta(reference_finished,ref_scheme).get("same_cells"))
    return {
        "state":state,
        "archive_scheme_reference_qualified":same_reference,
        "scheme_vs_saved":archive_scheme_vs_live if anchored
                           else {"comparable":False,"reason":"unmatched_catalogue_or_scheme"},
        "scheme_vs_finished":delta(live_scheme,finished),
        "scheme_vs_unfinished":delta(live_scheme,unfinished),
        "finished_vs_unfinished":delta(finished,unfinished),
        "finished_vs_archived":(delta(reference_finished,finished)
                                if same_reference else
                                {"comparable":False,"reason":"archive_reference_unqualified"}),
        "unfinished_vs_archived":(delta(reference_finished,unfinished)
                                  if same_reference else
                                  {"comparable":False,"reason":"archive_reference_unqualified"}),
        "_private":{ "finished":finished,"unfinished":unfinished,
                    "scheme":live_scheme,"anchor":same_reference },
    }


def describe_snapshots(reference, snapshots):
    require(type(reference) is dict and
            len(archive.catalogue(reference))==1,
            "Reference parter archive is incomplete")
    archive_scheme=grid(reference,archive.catalogue(reference)[0],True)
    archive_finished=grid(reference,FINISHED)
    require(archive_scheme is not None and archive_finished is not None and
            delta(archive_scheme,archive_finished).get("same_cells") is True,
            "Saved parter scheme and completed raster are inconsistent")
    require(1<=len(snapshots)<=MAX_SNAPSHOTS,"Unexpected snapshot count")
    result=[]
    prev=None
    for label,files in snapshots:
        require(type(label) is str and "T" in label and label.endswith("+00:00"),
                "Expected validated UTC observation label")
        try:
            row=snapshot(files,reference)
            private=row.pop("_private")
            row["previous_capture"]={
                role:(delta(private[role],prev[role])
                      if prev and private["anchor"] and prev["anchor"]
                      else {"comparable":False,
                            "reason":"different_or_unqualified_archive_reference"})
                for role in ("scheme","finished","unfinished")
            }
            row["status"]="parsed"
            prev=private
        except (ValueError,TypeError,KeyError):
            row={"status":"refused","reason":"unsupported_snapshot_structure"}
            prev=None
        result.append({"capture_utc":label,**row})
    anchored=sum(x.get("archive_scheme_reference_qualified") is True for x in result)
    changed_finished_pairs=sum(
        x.get("previous_capture",{}).get("scheme",{}).get("same_cells") is True
        and x.get("previous_capture",{}).get("finished",{}).get("comparable") is True
        and x["previous_capture"]["finished"].get("changed_cells",0)>0
        for x in result)
    return {
        "format":FORMAT,
        "source":"PREVIOUSLY_STORED_PRIVATE_EVIDENCE_ONLY",
        "capture_count":len(result),
        "parsed_capture_count":sum(x["status"]=="parsed" for x in result),
        "archival_parter_scheme_aligned_count":anchored,
        "preserved_scheme_but_finished_changed_consecutive_pairs":changed_finished_pairs,
        "captures":result,
        "checkpoint_evolution_is_not_physical_floor_confirmation":True,
        "active_floor_confirmation":False,
        "navigation_authorized":False,"restore_authorized":False,
        "room_cleaning_authorized":False,
        "robot_commands":0,"ssh_connections":0,
        "robot_file_writes":0,"ha_config_writes":0,
        "private_raw_data_in_output":False,
    }


def run(limit=MAX_SNAPSHOTS):
    require(type(limit) is int and 1<=limit<=MAX_SNAPSHOTS,
            "Unsafe snapshot limit")
    require(EVIDENCE.is_dir() and not EVIDENCE.is_symlink() and
            REFERENCE.parent.is_dir() and
            not REFERENCE.parent.is_symlink(),
            "Invalid private evidence location")
    candidates=sorted(
        (p for p in EVIDENCE.iterdir() if STAMP.fullmatch(p.name)),
        key=lambda p:p.name)
    require(candidates,"No private evidence archives")
    candidates=candidates[-limit:]
    reference=verify_archive(REFERENCE)
    snapshots=[]
    # Output UTC time only. Never disclose private ZIP filenames or path.
    for p in candidates:
        utc=utc_from_filename(p.name)
        try:
            files=verify_archive(p)
        except (ValueError,KeyError,OSError,zipfile.BadZipFile):
            files={}
        snapshots.append((utc,files))
    return describe_snapshots(reference,snapshots)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit",type=int,default=MAX_SNAPSHOTS,
                        help="Up to 16 most recent ALREADY STORED candidate archives")
    args=parser.parse_args()
    try: print(json.dumps(run(args.limit),ensure_ascii=False,
                          allow_nan=False,sort_keys=True))
    except (ValueError,KeyError,OSError,zipfile.BadZipFile):
        print(json.dumps({
            "format":FORMAT,"outcome":"refused",
            "reason":"private_evidence_incomplete_or_unrecognized",
            "robot_commands":0,"ssh_connections":0,
            "map_files_modified":False,"navigation_authorized":False},
            sort_keys=True))
        return 2
    return 0


if __name__=="__main__":
    raise SystemExit(main())

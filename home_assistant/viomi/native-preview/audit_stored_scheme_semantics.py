#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline full-grammar scheme comparison for already-stored Viomi V8 archives.

Read only the pre-existing double-read ZIPs, validated by two independent
saved floor references. Use the existing, independently reviewed reconstructed
CSchemeData v1 grammar (native_mrpt.py, separately SHA-pinned by the launcher)
and the existing independent MRPT grid-prefix cross-check.

NEVER connect to the robot / HA API, edit files, publish raw map IDs, SHA of
private map files, household names, geometry or coordinates. An archival match
is NOT physical floor confirmation, map restore permission or navigation proof.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile

import audit_scheme_semantic_sections as semantics
import audit_stored_checkpoint_timeline as timeline
import audit_stored_checkpoint_timeline_v2 as timeline_v2

FORMAT="viomi-private-scheme-semantics-timeline-v1"
LOG=timeline.LOG
STATIC_SECTIONS=("scheme_fields_4_8","pose_list","areas","walls",
                 "doors","extra_pose_list")
LISTS=("two_poses","pose_list","areas","walls","doors","extra_pose_list")
MAX_SNAPSHOTS=timeline.MAX_SNAPSHOTS


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def archive_scheme(files):
    """Retrieve exactly one scheme file after strict caller ZIP verification."""
    names=timeline.archive.catalogue(files)
    require(len(names)==1 and names[0] in files and type(files[names[0]]) is bytes,
            "Missing unique verified scheme")
    return files[names[0]]


def semantic_comparison(current, archived, decoder):
    """Return only booleans/lengths from a full, bounded, consumed scheme parse.

    This reuses the already-reviewed semantic reader, which independently
    confirms nested grid hashes against the occupancy-grid prefix. It refuses
    malformed/unsupported grammar without publishing exception messages.
    """
    parsed=semantics.parse_full_sections(current,archived,decoder)
    if parsed.get("status")!="recognized_complete_reconstructed_grammar":
        return {
            "parser_status":"unsupported_full_grammar",
            "full_static_match":False,
            "reason":"reconstructed_schema_not_qualified",
            "native_schema_corruption_proven":False,
        }
    values=parsed.get("section_values_equal")
    counts=parsed.get("section_counts_only")
    require(type(values) is dict and type(counts) is dict and
            set(semantics.SECTIONS)<=set(values) and
            set(LISTS)<=set(counts),
            "Full parser returned an unsupported comparison shape")
    # Two positions can legitimately change. Their identities/coordinates
    # never leave the private process, and even changes are just observations.
    count_summaries={}
    for section in LISTS:
        item=counts.get(section)
        require(type(item) is dict and
                type(item.get("current")) is int and
                type(item.get("saved")) is int and
                0<=item["current"]<=10000 and 0<=item["saved"]<=10000,
                "Invalid parsed section cardinality")
        count_summaries[section]={
            "current":item["current"],"reference":item["saved"]
        }
    sections={name:values.get(name) is True for name in STATIC_SECTIONS}
    grid_bytes=parsed.get("grid_cells_equal") is True
    grid_options=parsed.get("grid_non_cell_fields_equal") is True
    two_poses_count=(count_summaries["two_poses"]["current"]==
                     count_summaries["two_poses"]["reference"]==2)
    fully_static=(all(sections.values()) and grid_bytes and grid_options
                  and two_poses_count)
    return {
        "parser_status":"recognized_complete_reconstructed_grammar",
        "all_scheme_bytes_consumed":parsed.get("all_bytes_consumed_both") is True,
        "static_sections_equal":sections,
        "list_counts_only":count_summaries,
        "grid_cells_equal":grid_bytes,
        "grid_non_cell_settings_equal":grid_options,
        "two_poses_equal":values.get("two_poses") is True,
        "two_poses_count_is_two_for_both":two_poses_count,
        "full_static_match":fully_static,
        "two_poses_may_be_dynamic":True,
        "reconstructed_grammar_is_not_vendor_runtime_proof":True,
        "native_schema_corruption_proven":False,
    }


def inspect(files, references, decoder):
    """Compare the snapshot only to its *single* qualified archival reference."""
    candidate=timeline_v2.review_row(files,references)
    require(candidate.get("status")=="parsed",
            "Unrecognized native checkpoint inventory")
    floor=candidate.get("archival_grid_catalogue_candidate")
    if floor is None:
        return {
            "status":"no_archival_reference",
            "archival_grid_catalogue_candidate":None,
            "full_static_archival_candidate":None,
            "reconstructed_schema_qualified":False,
            "physical_floor_confirmation":False,
            "navigation_authorized":False,
        }
    require(floor in timeline_v2.FLOORS,"Unrecognized saved floor label")
    compare=semantic_comparison(archive_scheme(files),
                                archive_scheme(references[floor]),decoder)
    match=compare.get("full_static_match") is True
    return {
        "status":"parsed" if compare["parser_status"]==
                             "recognized_complete_reconstructed_grammar"
                 else "unsupported_full_grammar",
        "archival_grid_catalogue_candidate":floor,
        "full_static_archival_candidate":floor if match else None,
        "reconstructed_schema_qualified":match,
        "scheme_comparison":compare,
        "checkpoint_state":candidate["checkpoint_state"],
        "physical_floor_confirmation":False,
        "navigation_authorized":False,
    }


def evaluate(references, rows, decoder):
    require(type(references) is dict and
            set(references)==set(timeline_v2.FLOORS),
            "Need two independently verified archived references")
    # validate exact archived reference integrity in all code paths, not only
    # when launched against the real private filesystem.
    keys={floor:timeline_v2.archive_reference(files)
          for floor,files in references.items()}
    require(len(set(keys.values()))==2 and keys["parter"][0]!=keys["pietro"][0],
            "Saved archives are not independent")
    require(type(rows) is list and 1<=len(rows)<=MAX_SNAPSHOTS,
            "Unrecognized number of archived captures")
    result=[]
    for timestamp,files in rows:
        require(type(timestamp) is str and timestamp.endswith("+00:00")
                and timestamp.count("T")==1,
                "Unrecognized candidate UTC timestamp")
        try:
            item=inspect(files,references,decoder)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,
                UnicodeError,AttributeError):
            item={
                "status":"refused",
                "reason":"saved_checkpoint_or_scheme_failed_validation",
                "archival_grid_catalogue_candidate":None,
                "full_static_archival_candidate":None,
                "physical_floor_confirmation":False,
                "navigation_authorized":False,
            }
        result.append({"capture_utc":timestamp,**item})
    classifications={
        "full_static_matches":{
            floor:sum(x.get("full_static_archival_candidate")==floor
                      for x in result)
            for floor in timeline_v2.FLOORS
        },
        "valid_full_grammar":sum(
            x.get("scheme_comparison",{}).get("parser_status")==
            "recognized_complete_reconstructed_grammar"
            for x in result
        ),
        "static_mismatches":sum(
            x.get("scheme_comparison",{}).get("parser_status")==
            "recognized_complete_reconstructed_grammar" and
            x.get("reconstructed_schema_qualified") is False
            for x in result
        ),
        "unsupported_full_grammar":sum(
            x.get("status")=="unsupported_full_grammar"
            for x in result
        ),
        "refused":sum(x.get("status")=="refused" for x in result),
    }
    return {
        "format":FORMAT,
        "source":"PREVIOUSLY_STORED_PRIVATE_ZIPS_ONLY",
        "capture_count":len(result),
        "classifications":classifications,
        "captures":result,
        "full_static_archive_match_is_not_checkpoint_coherence":True,
        "physical_floor_confirmed":False,
        "active_floor_confirmation":False,
        "navigation_authorized":False,
        "restore_authorized":False,
        "room_cleaning_authorized":False,
        "ssh_connections":0,"robot_commands":0,"robot_file_writes":0,
        "ha_config_writes":0,"private_map_data_in_output":False,
    }


def run(limit=MAX_SNAPSHOTS,decoder=None):
    require(type(limit) is int and 1<=limit<=MAX_SNAPSHOTS,
            "Unsafe number of archived captures")
    if decoder is None:
        # Owner-run launcher SHA-verifies exact reviewed native_mrpt.py before
        # loading; direct offline test callers can pass an isolated FakeCodec.
        import native_mrpt
        decoder=native_mrpt
    # Both reference ZIPs are hash/size/provenance checked by the v2 auditor.
    references=timeline_v2.parse_references()
    require(timeline.EVIDENCE.is_dir() and not timeline.EVIDENCE.is_symlink(),
            "Invalid private stored evidence directory")
    candidates=sorted(
        (p for p in timeline.EVIDENCE.iterdir()
         if timeline.STAMP.fullmatch(p.name)),
        key=lambda p:p.name)
    require(bool(candidates),"No private captured evidence")
    rows=[]
    for path in candidates[-limit:]:
        stamp=timeline.utc_from_filename(path.name)
        try:
            files=timeline.verify_archive(path)
        except (ValueError,KeyError,OSError,zipfile.BadZipFile):
            files={}
        rows.append((stamp,files))
    return evaluate(references,rows,decoder)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit",type=int,default=MAX_SNAPSHOTS,
                        help="Up to 16 already saved private evidence archives")
    args=parser.parse_args()
    try:
        report=run(args.limit)
        print(json.dumps(report,ensure_ascii=False,allow_nan=False,
                         sort_keys=True))
    except (ValueError,KeyError,OSError,zipfile.BadZipFile,ImportError):
        print(json.dumps({
            "format":FORMAT,"outcome":"refused",
            "reason":"private_reference_or_decoder_not_qualified",
            "robot_commands":0,"ssh_connections":0,
            "ha_config_writes":0,"navigation_authorized":False,
            "private_map_data_in_output":False,
        },sort_keys=True))
        return 2
    return 0


if __name__=="__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Viomi V8 0017 scheme-vs-SLAM forensic comparison.

Two matching, docked, authorized SSH *reads* are compared with the already
validated private parter archive. Decode only a known MRPT grid PREFIX in each
file; never interpret that prefix as full scheme validity or navigation proof.
No robot map writes, commands, restore, HA config writes or public exports.
"""
from __future__ import annotations

from collections import Counter
import contextlib
import fcntl
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile

import compare_current_saved_floor as prior

MAGIC=b"\x93COccupancyGridMap2D\x05"
SCHEME_HEADER=b"\x8bCSchemeData\x01"
HEADER=struct.Struct("<BII5f")
LOG="mnt/UDISK/log/"
MAX_GRID_CELLS=2_000_000
MAX_NATIVE_BYTES=8*1024*1024


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def grid_prefix(raw, *, scheme=False):
    """Return bounded native grid bytes and metric frame, not full SLAM proof."""
    require(type(raw) is bytes and 0<len(raw)<=MAX_NATIVE_BYTES,
            "Missing or excessive native grid bytes")
    if scheme:
        require(raw.startswith(SCHEME_HEADER) and len(raw)>=len(SCHEME_HEADER)+8,
                "Unrecognized scheme v1 prefix")
        # Stock CSchemeData v1: object header, two uint32s, nested grid v5.
        raw=raw[len(SCHEME_HEADER)+8:]
    require(raw.startswith(MAGIC) and len(raw)>=len(MAGIC)+HEADER.size,
            "Unrecognized occupancy grid v5 prefix")
    bits,width,height,*metric=HEADER.unpack_from(raw,len(MAGIC))
    require(bits==8 and 0<width<=16384 and 0<height<=16384 and
            width*height<=MAX_GRID_CELLS and metric[4]>0 and
            metric[0]<metric[1] and metric[2]<metric[3],
            "Unsupported MRPT grid metric frame")
    off=len(MAGIC)+HEADER.size
    require(len(raw)>=off+width*height, "Truncated MRPT grid prefix")
    return {"size":(width,height),"metric_frame":tuple(metric),
            "cells":raw[off:off+width*height]}


def difference(a,b):
    """Never infer semantics of MRPT 8-bit values or navigation permissions."""
    if a is None or b is None:
        return {"comparable":False,"reason":"missing_or_unparsed_grid"}
    same_frame=(a["size"]==b["size"] and
                a["metric_frame"]==b["metric_frame"])
    if not same_frame:
        return {"comparable":False,"same_metric_frame":False,
                "reason":"different_grid_frame"}
    c1,c2=a["cells"],b["cells"]
    require(len(c1)==len(c2) and len(c1)>0,"Inconsistent grid lengths")
    changed=Counter((x,y) for x,y in zip(c1,c2) if x!=y)
    total=sum(changed.values())
    top=sorted(changed.items(),key=lambda x:(-x[1],x[0]))[:6]
    return {"comparable":True,"same_metric_frame":True,
            "same_cells":total==0,"changed_cells":total,
            "changed_fraction":round(total/len(c1),6),
            "raw_byte_transitions_top":[{"from":x,"to":y,"count":v}
                                        for (x,y),v in top],
            "transitions_are_occupancy_semantics":False}


def parsed_grid(files,name,*,scheme=False):
    payload=files.get(LOG+name)
    if payload is None:
        return None,"absent"
    try:
        return grid_prefix(payload,scheme=scheme),"parsed_prefix_only"
    except (ValueError,TypeError,struct.error):
        return None,"unsupported_or_incomplete_prefix"


def compare_scheme_sections(current,saved):
    """Compare scheme preamble, grid bytes and trailing serialization separately.

    Only a bounded prefix is decoded. The opaque trailing data may include
    additional grid settings, room data and paths: no semantics are inferred.
    """
    if current is None or saved is None:
        return {"comparable":False,"reason":"scheme_not_available"}
    a=grid_prefix(current,scheme=True)
    b=grid_prefix(saved,scheme=True)
    if a["size"]!=b["size"] or a["metric_frame"]!=b["metric_frame"]:
        return {"comparable":False,"reason":"scheme_grid_metric_frame_differs"}
    grid_start=len(SCHEME_HEADER)+8+len(MAGIC)+HEADER.size
    end_a=grid_start+len(a["cells"])
    end_b=grid_start+len(b["cells"])
    return {
        "comparable":True,
        "entire_scheme_file_equal":current==saved,
        "preamble_before_grid_cells_equal":current[:grid_start]==saved[:grid_start],
        "grid_cells_equal":a["cells"]==b["cells"],
        "opaque_suffix_after_grid_cells_equal":current[end_a:]==saved[end_b:],
        "opaque_suffix_lengths_equal":len(current)-end_a==len(saved)-end_b,
        "scheme_complete_object_validated":False,
    }


def three_way_grid_patterns(reference,finished,unfinished):
    """Count overlapping changes across three snapshots, with NO coordinates.

    This reveals whether two checkpoint grids have independent changes even
    when their pairwise Hamming distances look similar. It is not a timeline
    or a proof that any checkpoint is safe for navigation.
    """
    if reference is None or finished is None or unfinished is None:
        return {"comparable":False,"reason":"missing_or_unparsed_grid"}
    frame=(reference["size"],reference["metric_frame"])
    if any((v["size"],v["metric_frame"])!=frame for v in (finished,unfinished)):
        return {"comparable":False,"reason":"different_grid_frame"}
    counts={
        "all_three_equal":0,
        "only_finished_differs":0,
        "only_unfinished_differs":0,
        "finished_and_unfinished_changed_to_same_value":0,
        "all_three_values_differ":0,
    }
    for a,b,c in zip(reference["cells"],finished["cells"],unfinished["cells"]):
        if a==b==c:
            counts["all_three_equal"]+=1
        elif a==c:
            counts["only_finished_differs"]+=1
        elif a==b:
            counts["only_unfinished_differs"]+=1
        elif b==c:
            counts["finished_and_unfinished_changed_to_same_value"]+=1
        else:
            counts["all_three_values_differ"]+=1
    require(sum(counts.values())==len(reference["cells"]),
            "Grid cells not fully classified")
    return {"comparable":True,**counts,
            "cell_count":len(reference["cells"]),
            "reference_grid_is_saved_parter_scheme":True,
            "temporal_order_proven":False,
            "navigation_authorized":False}


def report(live,lfile,saved,sfile):
    lc=prior.status(live)
    sc=prior.status(saved)
    evidence=prior.finished_candidate_evidence(live,lfile,lc)
    require(live.get("matching_read_passes")==2 and
            live.get("transport")=="authorized-ssh" and
            live.get("remote_write_requested") is False,
            "Current native read has no stable provenance")
    require(evidence["inventory_consistent"] and
            evidence["unexpected_log_files_count"]==0 and
            evidence["unfinished_pair_state"] in ("absent","complete_pair") and
            evidence["finished_files_present"],
            "Unexpected or incomplete native file layout")
    map_id=lc["finished_map_id"]
    require(type(map_id) is int and 0<map_id<=0xffffffff,
            "Invalid finished map ID")
    live_scheme="scheme_data.info"+str(map_id)
    saved_id=sc["finished_map_id"]
    require(type(saved_id) is int and 0<saved_id<=0xffffffff,
            "Invalid saved map ID")
    saved_scheme="scheme_data.info"+str(saved_id)
    lfinished,lf_status=parsed_grid(lfile,"carto_slam.data")
    lunfinished,lu_status=parsed_grid(lfile,"unfinished_carto_slam.data")
    lscheme,ls_status=parsed_grid(lfile,live_scheme,scheme=True)
    sfinished,sf_status=parsed_grid(sfile,"carto_slam.data")
    sscheme,ss_status=parsed_grid(sfile,saved_scheme,scheme=True)
    require(lfinished is not None and sfinished is not None and
            sscheme is not None,"Finished or saved grid prefix not recognized")
    scheme_sections=(compare_scheme_sections(lfile[LOG+live_scheme],
                                              sfile[LOG+saved_scheme])
                     if lscheme is not None else
                     {"comparable":False,"reason":"current_scheme_prefix_not_recognized"})
    triad=three_way_grid_patterns(lscheme,lfinished,lunfinished)
    return {
        "format":"viomi-scheme-grid-forensics-v2",
        "source":"current_two_read_ssh_vs_verified_saved_parter",
        "decoder_status":lc["decoder"],
        "same_native_map_id_as_saved":map_id==saved_id,
        "decoder_scheme_matches_finished_grid":lc["scheme_matches_finished_grid"],
        "candidate_qualified":evidence["finished_candidate_evidence_qualified"],
        "current_files":{"finished":"present","unfinished":evidence["unfinished_pair_state"],
                         "scheme_prefix":ls_status},
        "grid_prefix_status":{"current_finished":lf_status,"current_unfinished":lu_status,
                              "saved_finished":sf_status,"saved_scheme":ss_status},
        "current_finished_vs_saved_finished":difference(lfinished,sfinished),
        "current_scheme_vs_current_finished":difference(lscheme,lfinished),
        "current_scheme_vs_current_unfinished":difference(lscheme,lunfinished),
        "current_unfinished_vs_current_finished":difference(lunfinished,lfinished),
        "saved_scheme_vs_saved_finished":difference(sscheme,sfinished),
        "three_way_grid_patterns":triad,
        "scheme_file_sections_vs_saved":scheme_sections,
        "checkpoint_file_bytes_vs_saved":{
            "map_catalog_equal":lfile.get(LOG+"customer_map_list_path.plan")==
                                sfile.get(LOG+"customer_map_list_path.plan"),
            "resume_data_info_equal":lfile.get(LOG+"resume_data.info")==
                                     sfile.get(LOG+"resume_data.info"),
            "full_finished_slam_file_equal":lfile.get(LOG+"carto_slam.data")==
                                            sfile.get(LOG+"carto_slam.data"),
            "full_scheme_file_equal":lfile.get(LOG+live_scheme)==
                                     sfile.get(LOG+saved_scheme),
            "byte_equality_is_not_navigation_proof":True,
        },
        "scheme_complete_object_validated":False,
        "map_files_modified":False,"robot_commands":0,"ha_config_writes":0,
        "active_floor_confirmation":False,"navigation_authorized":False,
        "restore_authorized":False,
    }


def main():
    prior.safe_code(prior.WRAPPER,prior.EXPECTED_CAPTURES,250000)
    prior.safe_code(prior.CONTROL,prior.EXPECTED_CONTROL,60000)
    require(prior.FLOORS.is_dir() and not prior.FLOORS.is_symlink(),
            "Invalid private floor-control directory")
    require(not (prior.FLOORS/"pending.json").exists(),
            "Pending native map transaction")
    wrapper=prior.load(prior.WRAPPER,"scheme_audit_native_capture")
    fc=prior.load(prior.CONTROL,"scheme_audit_floor_control")
    with contextlib.redirect_stdout(sys.stderr),tempfile.TemporaryDirectory(
            prefix="viomi-scheme-audit-") as work:
        reader=wrapper.load_modules(Path(work))
        with (prior.FLOORS/"lock").open("a") as lock:
            try: fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Floor operation already in progress") from None
            require(not (prior.FLOORS/"pending.json").exists(),
                    "Native map transaction started during inspection")
            wrapper.docked()
            transport=wrapper.ssh_transport(reader)
            live,livefiles=reader.c.collect(transport,"parter")
            wrapper.docked()
            saved,savedfiles=fc.read_saved(reader,prior.FLOORS,"parter")
            result=report(live,livefiles,saved,savedfiles)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__=="__main__":
    try: main()
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,struct.error) as error:
        raise SystemExit("ERROR: "+str(error)) from None

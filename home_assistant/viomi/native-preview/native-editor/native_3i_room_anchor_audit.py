#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline diagnostic: native room anchors versus historical 3i labels.

The occupancy fit uses only floor/wall masks, not room IDs or room anchors.
Project corroborated native CCleanRoom/CAreaGeneration anchor cells through
the two original best integer-cell poses. Do not refit using anchors.
A consistent 3x3 named-segment patch is evidence only about this archived
raster. Merged labels, unknown pixels and uncertain matches stay visible.
No active-floor, pointArr, firmware edit or navigation qualification.
"""
from __future__ import annotations

from collections import Counter
import math
import native_3i_geometry_match as geometry
import threeirobotix_segment_evidence as named
import threeirobotix_upload_inventory as inventory

MAX_ROOMS=64


def need(ok):
    if not ok:
        raise ValueError("Unqualified native/cloud anchor evidence")


def _anchors(listing,scheme,grid):
    keys=("width","height","bounds_and_resolution_raw","cells_sha256")
    need(listing["map_ids"]==[listing["current"]["map_id"]] and
         listing["current"]["map_id"]>0 and not listing["warnings"] and
         listing["current"]==listing["maps"][0] and
         scheme["all_bytes_consumed"] is True and
         all(scheme["grid"][k]==grid[k] for k in keys))
    rooms=listing["current"]["rooms"]
    areas=scheme["areas"]
    need(0<len(rooms)==len(areas)<=MAX_ROOMS)
    known={r["field_4"]:r["two_floats"] for r in rooms}
    need(len(known)==len(rooms) and
         all(type(i) is int and 0<=i<=255 for i in known))
    w,h=grid["width"],grid["height"]
    xmin,xmax,ymin,ymax,res=grid["bounds_and_resolution_raw"]
    need(res>0)
    out={}
    indices=set()
    for area in areas:
        number,rid=area["two_uints"]
        need(type(number) is int and 0<=number<len(areas) and
             number not in indices and rid in known and rid not in out)
        indices.add(number)
        x,y=area["pose"][:2]
        need(all(math.isfinite(v) for v in (x,y,*known[rid])) and
             math.dist((x,y),known[rid])<=res*.1 and
             xmin<=x<xmax and ymin<=y<ymax)
        cell=(math.floor((x-xmin)/res),math.floor((y-ymin)/res))
        need(0<=cell[0]<w and 0<=cell[1]<h)
        out[rid]=cell
    need(len(out)==len(known) and len(set(out.values()))==len(out))
    return out


def _inverse(fit,cell):
    a,b,c,d=geometry.ORIENTATIONS[fit.orientation]
    x,y=cell[0]-fit.dx,cell[1]-fit.dy
    # Inverse of the orthogonal integer orientation is its transpose.
    return a*x+c*y,b*x+d*y


def _label(raw,w,h,x,y,ids):
    if not (0<=x<w and 0<=y<h):
        return None
    v=raw[y*w+x]
    # Same conservative room-label profile as existing Viomi comparator;
    # explicitly exclude unassigned/discovery cells and unknown values.
    if not 10<=v<=109:
        return None
    rid=v-50 if v>=60 else v
    return rid if rid in ids else None


def _project(raw,w,h,ids,fit,native,anchors):
    out={}
    for rid,cell in anchors.items():
        x,y=_inverse(fit,cell)
        if cell not in native.floor:
            out[rid]=("native_anchor_not_free",None)
        elif not (0<=x<w and 0<=y<h):
            out[rid]=("outside_cloud_raster",None)
        else:
            label=_label(raw,w,h,x,y,ids)
            if label is None:
                out[rid]=("center_not_named",None)
            elif any(_label(raw,w,h,x+dx,y+dy,ids)!=label
                     for dx in (-1,0,1) for dy in (-1,0,1)):
                out[rid]=("mixed_or_incomplete_patch",None)
            else:
                out[rid]=("stable_named_patch",label)
    return out


def _summarize(projected):
    labels=[label for status,label in projected.values()
            if status=="stable_named_patch"]
    counts=Counter(labels)
    statuses=Counter(status for status,_ in projected.values())
    return {
        "native_anchor_count":len(projected),
        "native_anchor_not_free":statuses["native_anchor_not_free"],
        "outside_cloud_raster":statuses["outside_cloud_raster"],
        "center_not_named":statuses["center_not_named"],
        "mixed_or_incomplete_patch":statuses["mixed_or_incomplete_patch"],
        "stable_named_patch":len(labels),
        "distinct_named_labels_reached":len(counts),
        "anchors_sharing_named_labels":sum(v for v in counts.values() if v>1),
    }


def audit(inflated,index,finished_blob,catalog_blob,scheme_blob,mrpt):
    """Return sanitized counts only, using fully parsed original sources.

    Caller independently verifies archive manifest, checksums and unique
    catalogue/scheme filename. No filesystem/network or HA dependencies.
    """
    cloud=geometry.cloud_mask(inflated,index)
    evidence=named.inspect(inflated,index)
    named.public_summary(evidence)
    ids=frozenset(evidence.candidate_segment_ids)
    need(bool(ids))
    inventory.public_summary(index)
    block=next(b for b in index.candidate_blocks if b.block_type=="MAP_IMAGE")
    raw=inflated[block.offset+40:block.offset+block.length]
    need(len(raw)==cloud.width*cloud.height and
         geometry.sha(raw)==cloud.source_sha256)
    pair=geometry.native_masks(finished_blob,mrpt)
    grid=mrpt.grid_file(finished_blob)
    scheme=mrpt.scheme_file(scheme_blob)
    anchors=_anchors(mrpt.map_list(catalog_blob),scheme,grid)
    ranks=tuple(geometry._rank(cloud,n) for n in pair)
    best=tuple(rank[0] for rank in ranks)
    projected=tuple(_project(raw,cloud.width,cloud.height,ids,fit,n,anchors)
                    for fit,n in zip(best,pair))
    stable=[rid for rid in anchors
            if projected[0][rid]==projected[1][rid] and
            projected[0][rid][0]=="stable_named_patch"]
    label_counts=Counter(projected[0][rid][1] for rid in stable)
    return {
        "format":"viomi-private-room-anchor-projection-v1",
        "anchors_excluded_from_original_fit":True,
        "named_cloud_segment_count":len(ids),
        "threshold_results":[{"native_abs_threshold":threshold,
                              **_summarize(p)}
                             for threshold,p in zip(geometry.THRESHOLDS,projected)],
        "anchors_stable_across_both_thresholds":len(stable),
        "distinct_labels_stable_across_both_thresholds":len(label_counts),
        "stable_anchors_sharing_labels":sum(v for v in label_counts.values() if v>1),
        "stable_numeric_id_equal_count":sum(projected[0][rid][1]==rid for rid in stable),
        "same_integer_pose_across_thresholds":(
            (best[0].orientation,best[0].dx,best[0].dy)==
            (best[1].orientation,best[1].dx,best[1].dy)),
        "original_geometry_qualification":geometry.compare(cloud,pair)["distinct_geometry_candidate"],
        "physical_same_map_verified":False,
        "native_room_correspondence_verified":False,
        "stock_v8_point_arr_verified":False,
        "firmware_map_write_authorized":False,
        "navigation_authorized":False,
        "robot_commands":0,"filesystem_writes":0,
        "private_room_ids_labels_coordinates_omitted":True,
    }

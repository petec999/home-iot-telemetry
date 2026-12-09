#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Private historical MRPT candidate interiors vs 3i named raster regions.

Independent native masks are seeded from corroborated native room anchors
and existing packed boundaries, never repaired or inferred from cloud
labels. Compare complete pixel sets at the original occupancy-only poses.
No hardware operations, private coordinates or IDs in output.
"""
from __future__ import annotations

from collections import Counter, deque
import math
import struct
import native_3i_geometry_match as geometry
import native_3i_room_anchor_audit as anchor
import threeirobotix_segment_evidence as named
import threeirobotix_upload_inventory as inventory

THRESHOLDS=(0,16,32)
MIN_NATIVE_STABILITY=.90
MIN_MUTUAL_COVERAGE=.70
SUBSTANTIAL_FRACTION=.10
MAX_PACKED=200_000
MAX_POSES=50_000


def need(ok):
    if not ok:
        raise ValueError("Unqualified room-region evidence")


def _boundary(scheme,grid):
    w,h=grid["width"],grid["height"]
    xmin,xmax,ymin,ymax,res=grid["bounds_and_resolution_raw"]
    need(type(w) is int and type(h) is int and
         0<w*h<=geometry.MAX_CELLS and res>0)
    blocked=bytearray(w*h)
    total=poses=0
    for area in scheme["areas"]:
        packed=area["packed_cells"]
        raw=packed["raw"]
        need(type(raw) is bytes and 0<len(raw)==5*packed["count"] and
             geometry.sha(raw)==packed["sha256"])
        total+=packed["count"]
        need(total<=MAX_PACKED)
        seen=set()
        for x,y,_ in struct.iter_unpack("<hhb",raw):
            need(0<=x<w and 0<=y<h)
            seen.add((x,y))
            blocked[y*w+x]=1
        boundary=area["pose_lists"][0]
        poses+=len(boundary)
        need(bool(boundary) and poses<=MAX_POSES)
        for x,y,_ in boundary:
            need(math.isfinite(x) and math.isfinite(y) and
                 xmin<=x<xmax and ymin<=y<ymax)
            col,row=math.floor((x-xmin)/res),math.floor((y-ymin)/res)
            need((col,row) in seen and
                 abs(x-(xmin+(col+.5)*res))<=res*.1 and
                 abs(y-(ymin+(row+.5)*res))<=res*.1)
    return bytes(blocked)


def _flood(cells,blocked,w,h,seeds,threshold):
    need(type(cells) is bytes and type(blocked) is bytes and
         len(cells)==len(blocked)==w*h and 0<w*h<=geometry.MAX_CELLS and
         threshold in THRESHOLDS and 0<len(seeds)<=anchor.MAX_ROOMS and
         len(seeds)==len(set(seeds)))
    labels=bytearray(w*h)
    counts=[]
    for label,seed in enumerate(seeds,1):
        need(type(seed) is int and 0<=seed<w*h and not blocked[seed] and
             threshold<cells[seed]<128 and not labels[seed])
        labels[seed]=label
        pending=deque([seed])
        count=0
        while pending:
            i=pending.popleft()
            count+=1
            x=i%w
            for j in (i-1 if x else -1,i+1 if x+1<w else -1,
                      i-w if i>=w else -1,i+w if i+w<w*h else -1):
                if j>=0 and not labels[j] and not blocked[j] and threshold<cells[j]<128:
                    labels[j]=label
                    pending.append(j)
        counts.append(count)
    # If two seeds share a connected component, the next seed is already
    # labelled and the complete native mask construction refuses.
    return bytes(labels),tuple(counts)


def _native_interiors(cells,blocked,w,h,seeds):
    states=tuple(_flood(cells,blocked,w,h,seeds,t) for t in THRESHOLDS)
    weak,mid,strong=(s[0] for s in states)
    wc,mc,sc=(s[1] for s in states)
    need(all(0<s<=m<=v and s/v>=MIN_NATIVE_STABILITY
             for v,m,s in zip(wc,mc,sc)))
    need(all((not s or s==m) and (not m or m==v)
             for v,m,s in zip(weak,mid,strong)))
    return (states[1],states[2]),min(s/v for v,s in zip(wc,sc))


def _cloud_counts(raw,ids):
    counts=Counter()
    for v in raw:
        if 10<=v<=109:
            label=v-50 if v>=60 else v
            if label in ids:
                counts[label]+=1
    return counts


def _overlap(labels,w,h,raw,cw,ch,ids,fit):
    need(len(labels)==w*h and len(raw)==cw*ch)
    native_counts=Counter(v for v in labels if v)
    cloud_counts=_cloud_counts(raw,ids)
    intersections=Counter()
    for i,rid in enumerate(labels):
        if not rid:
            continue
        x,y=anchor._inverse(fit,(i%w,i//w))
        cid=anchor._label(raw,cw,ch,x,y,ids)
        if cid is not None:
            intersections[rid,cid]+=1
    need(sum(intersections.values())<=min(sum(native_counts.values()),
                                        sum(cloud_counts.values())))
    return native_counts,cloud_counts,intersections


def _unique_max(values):
    if not values:
        return None
    maximum=max(values.values())
    winners=[key for key,v in values.items() if v==maximum]
    return winners[0] if maximum>0 and len(winners)==1 else None


def _metrics(matrix):
    nc,cc,inter=matrix
    need(bool(nc) and bool(cc))
    def overlap(r,c):
        return inter.get((r,c),0)
    def jaccard(r,c):
        n=overlap(r,c)
        return n/(nc[r]+cc[c]-n)
    best_native={r:_unique_max({c:jaccard(r,c) for c in cc}) for r in nc}
    best_cloud={c:_unique_max({r:jaccard(r,c) for r in nc}) for c in cc}
    mutual={(r,c) for r,c in best_native.items() if c is not None and
            best_cloud[c]==r and
            overlap(r,c)/nc[r]>=MIN_MUTUAL_COVERAGE and
            overlap(r,c)/cc[c]>=MIN_MUTUAL_COVERAGE}
    best_ious=[max(jaccard(r,c) for c in cc) for r in nc]
    matched=sum(inter.values())
    return {
        "native_candidate_room_count":len(nc),
        "cloud_named_regions_with_pixels":len(cc),
        "native_candidate_cells_in_named_cloud_regions_fraction":round(matched/sum(nc.values()),6),
        "named_cloud_cells_in_native_candidate_rooms_fraction":round(matched/sum(cc.values()),6),
        "mean_native_best_region_jaccard":round(sum(best_ious)/len(best_ious),6),
        "minimum_native_best_region_jaccard":round(min(best_ious),6),
        "native_rooms_with_substantial_multiple_cloud_labels":sum(
            sum(overlap(r,c)/nc[r]>=SUBSTANTIAL_FRACTION for c in cc)>1 for r in nc),
        "cloud_labels_with_substantial_multiple_native_rooms":sum(
            sum(overlap(r,c)/cc[c]>=SUBSTANTIAL_FRACTION for r in nc)>1 for c in cc),
        "mutual_best_regions_passing_both_coverages":len(mutual),
    },mutual


def audit(inflated,index,finished_blob,catalog_blob,scheme_blob,mrpt):
    cloud=geometry.cloud_mask(inflated,index)
    evidence=named.inspect(inflated,index)
    named.public_summary(evidence)
    ids=frozenset(evidence.candidate_segment_ids)
    need(bool(ids))
    inventory.public_summary(index)
    block=next(b for b in index.candidate_blocks if b.block_type=="MAP_IMAGE")
    raw=inflated[block.offset+40:block.offset+block.length]
    need(len(raw)==cloud.width*cloud.height and geometry.sha(raw)==cloud.source_sha256)
    grid,cells=mrpt.grid_cells(finished_blob)
    scheme=mrpt.scheme_file(scheme_blob,include_area_cells=True)
    pair=geometry.native_masks(finished_blob,mrpt)
    anchors=anchor._anchors(mrpt.map_list(catalog_blob),scheme,grid)
    w,h=grid["width"],grid["height"]
    seeds=tuple(y*w+x for _,(x,y) in sorted(anchors.items()))
    blocked=_boundary(scheme,grid)
    states,stability=_native_interiors(cells,blocked,w,h,seeds)
    fits=tuple(geometry._rank(cloud,n)[0] for n in pair)
    reports=[]
    matches=[]
    for t,state,fit in zip(geometry.THRESHOLDS,states,fits):
        summary,mutual=_metrics(_overlap(state[0],w,h,raw,cloud.width,
                                         cloud.height,ids,fit))
        reports.append({"native_abs_threshold":t,**summary})
        matches.append(mutual)
    return {
        "format":"viomi-private-native-cloud-region-overlap-v1",
        "native_masks_are_inferred_candidates_only":True,
        "native_interiors_minimum_strong_to_weak_ratio":round(stability,6),
        "room_regions_excluded_from_original_pose_fit":True,
        "threshold_results":reports,
        "same_integer_pose_across_thresholds":(
            (fits[0].orientation,fits[0].dx,fits[0].dy)==
            (fits[1].orientation,fits[1].dx,fits[1].dy)),
        "mutual_region_pairs_stable_across_thresholds":len(matches[0]&matches[1]),
        "experimental_mutual_coverage_threshold":MIN_MUTUAL_COVERAGE,
        "experimental_multiple_region_fraction":SUBSTANTIAL_FRACTION,
        "original_geometry_qualification":geometry.compare(cloud,pair)["distinct_geometry_candidate"],
        "physical_same_map_verified":False,
        "native_room_correspondence_verified":False,
        "stock_v8_point_arr_verified":False,
        "firmware_map_write_authorized":False,
        "navigation_authorized":False,
        "robot_commands":0,"filesystem_writes":0,
        "private_room_ids_labels_coordinates_omitted":True,
    }

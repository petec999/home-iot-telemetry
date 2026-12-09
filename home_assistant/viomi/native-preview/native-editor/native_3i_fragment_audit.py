#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only fragmentation diagnosis for historically matched room masks.

Do not remove, fill, bridge or relabel disconnected cloud pixels. The
existing split preview still refuses disconnected source segments.
Only aggregate component and overlap counts leave this module.
"""
from __future__ import annotations

from collections import Counter, deque
import native_3i_dual_split_preview as preview
import native_3i_geometry_match as geometry

MAX_COMPONENTS=8192
TINY_CELLS=4 # Descriptive histogram bin, not a deletion threshold.


def _components(points,eight=False):
    remaining=set(points)
    preview.need(0<len(remaining)<=geometry.MAX_POINTS)
    offsets=tuple((dx,dy) for dx in (-1,0,1) for dy in (-1,0,1)
                  if (dx or dy) and (eight or abs(dx)+abs(dy)==1))
    groups=[]
    while remaining:
        preview.need(len(groups)<MAX_COMPONENTS,"component_limit")
        start=remaining.pop()
        pending=deque([start])
        group={start}
        while pending:
            x,y=pending.popleft()
            for dx,dy in offsets:
                p=(x+dx,y+dy)
                if p in remaining:
                    remaining.remove(p)
                    group.add(p)
                    pending.append(p)
        groups.append(frozenset(group))
    return groups


def _classify(pair,point,label):
    x,y=point
    if not (0<=x<pair.width and 0<=y<pair.height):
        return "outside_native_grid"
    index=y*pair.width+x
    mid,strong=(mask[index] for mask in pair.native_masks)
    if mid==strong==label:
        return "same_room_both_thresholds"
    if mid==label and strong==0:
        return "same_room_mid_only"
    if mid not in (0,label) or strong not in (0,label):
        return "other_candidate_native_room"
    return "unassigned_native_cells"


def inspect_prepared(pair):
    """Internal diagnostic on the freshly recomputed source-bound pair."""
    preview.need(type(pair) is preview._Pair and
                 len(pair.native_masks)==2 and
                 all(len(m)==pair.width*pair.height for m in pair.native_masks) and
                 len(pair.raw_cloud)==pair.cloud_width*pair.cloud_height and
                 0<pair.width*pair.height<=geometry.MAX_CELLS and
                 0<pair.cloud_width*pair.cloud_height<=geometry.MAX_CELLS)
    eligible=dict(pair.eligible)
    preview.need(bool(eligible) and len(eligible)==len(pair.eligible) and
                 len(set(eligible.values()))==len(eligible) and
                 all(r in pair.native_ids for r in eligible))
    clouds={c:set() for c in eligible.values()}
    for i,v in enumerate(pair.raw_cloud):
        if not 10<=v<=109:
            continue
        cid=v-50 if v>=60 else v
        if cid in clouds:
            clouds[cid].add(preview._forward(pair.fit,
                       (i%pair.cloud_width,i//pair.cloud_width)))
    count=Counter()
    shares=[]
    overlap=Counter()
    for rid,cid in eligible.items():
        points=clouds[cid]
        label=pair.native_ids.index(rid)+1
        four=_components(points)
        eight=_components(points,True)
        preview.need(sum(map(len,four))==sum(map(len,eight))==len(points))
        count["four_components"]+=len(four)
        count["eight_components"]+=len(eight)
        if len(four)==1:
            count["connected_rooms"]+=1
            continue
        count["fragmented_rooms"]+=1
        count["fragmented_but_eight_connected"]+=int(len(eight)==1)
        largest=max(map(len,four))
        shares.append(largest/len(points))
        winners=[g for g in four if len(g)==largest]
        if len(winners)!=1:
            # Ties are not resolved by arbitrary coordinates.
            count["tied_largest_rooms"]+=1
            continue
        count["unique_largest_rooms"]+=1
        secondary=[g for g in four if g is not winners[0]]
        count["secondary_components"]+=len(secondary)
        count["tiny_secondary_components"]+=sum(len(g)<=TINY_CELLS for g in secondary)
        count["secondary_cells"]+=sum(map(len,secondary))
        for group in secondary:
            for point in group:
                overlap[_classify(pair,point,label)]+=1
    total=count["secondary_cells"]
    preview.need(total==sum(overlap.values()))
    return {
        "format":"viomi-historical-room-fragment-diagnostic-v1",
        "eligible_room_count":len(eligible),
        "four_connected_room_count":count["connected_rooms"],
        "fragmented_room_count":count["fragmented_rooms"],
        "fragmented_but_eight_connected_room_count":count["fragmented_but_eight_connected"],
        "four_component_count":count["four_components"],
        "eight_component_count":count["eight_components"],
        "fragmented_rooms_with_tied_largest_component":count["tied_largest_rooms"],
        "fragmented_rooms_with_unique_largest_component":count["unique_largest_rooms"],
        "minimum_largest_component_share":round(min(shares),6) if shares else None,
        "secondary_components_excluding_ties":count["secondary_components"],
        "secondary_components_at_most_four_cells":count["tiny_secondary_components"],
        "secondary_cell_fractions_excluding_ties":{
            key:round(overlap[key]/total,6) if total else None
            for key in ("same_room_both_thresholds","same_room_mid_only",
                        "other_candidate_native_room","unassigned_native_cells",
                        "outside_native_grid")},
        "secondary_pixels_removed":0,
        "fragment_noise_semantics_verified":False,
        "existing_split_refusal_unchanged":True,
        "physical_same_map_verified":False,
        "stock_v8_room_split_verified":False,
        "firmware_map_write_authorized":False,
        "navigation_authorized":False,
        "robot_commands":0,"filesystem_writes":0,
        "private_room_ids_geometry_and_source_hashes_omitted":True,
    }


def audit(compressed,finished,catalog,scheme,mrpt,*,expected_source_sha256):
    return inspect_prepared(preview._prepare(compressed,finished,catalog,scheme,
                                              mrpt,expected_source_sha256))

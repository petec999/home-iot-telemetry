#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Private historical native/cloud split preview. NEVER a firmware edit.

Use SHA-pinned archived source bytes, independent occupancy alignment,
corroborated anchors, and whole-region reciprocal matches. One straight
horizontal or vertical grid-cell line must split BOTH candidate masks
into the same two nontrivial connected regions. Return ephemeral display
masks, not new room IDs or an arrange_room request.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections import deque
import math
import base64
import json
import native_3i_geometry_match as geometry
import native_3i_room_anchor_audit as anchor
import native_3i_region_overlap as region
import threeirobotix_upload_probe as upload
import threeirobotix_upload_inventory as inventory
import threeirobotix_segment_evidence as named

# Preview-only experimental thresholds. Do not modify the original geometry
# gate or interpret this policy as a current-map/navigation qualification.
MIN_WALL_COVERAGE_R2=.75
MIN_CHILD_COVERAGE=.70
MIN_CHILD_STABILITY=.90
MIN_CUT_CELLS=5
MIN_CHILD_CELLS=8
MIN_CHILD_FRACTION=.10
MAX_CUT_FRACTION=.20


REFUSAL_REASONS=frozenset((
    "unqualified_input","invalid_line","non_axis_aligned",
    "room_not_eligible","outside_cloud_frame","crosses_other_cloud_room",
    "crosses_other_native_room","cloud_room_too_small","native_room_too_small",
    "cloud_endpoint_inside","native_endpoint_inside",
    "cloud_disconnected_source","native_disconnected_source",
    "cloud_cut_size","native_cut_size","cloud_component_count",
    "native_component_count","cloud_small_child","native_small_child",
    "cloud_connectivity_disagrees","native_connectivity_disagrees",
    "child_overlap","child_threshold_instability","component_limit",
    "mask_integrity",
))


class PreviewRefusal(ValueError):
    def __init__(self,reason):
        if reason not in REFUSAL_REASONS:
            reason="unqualified_input"
        self.reason=reason
        super().__init__(reason)


def need(ok,reason="unqualified_input"):
    if not ok:
        raise PreviewRefusal(reason)


@dataclass(frozen=True,slots=True,repr=False)
class _Pair:
    fingerprints:tuple[str,str,str,str]
    width:int
    height:int
    cloud_width:int
    cloud_height:int
    raw_cloud:bytes
    native_masks:tuple[bytes,bytes]
    native_ids:tuple[int,...]
    eligible:tuple[tuple[int,int],...]
    fit:geometry.Fit
    original_geometry_qualification:bool


@dataclass(frozen=True,slots=True,repr=False)
class PrivatePreview:
    source_fingerprints:tuple[str,str,str,str]
    native_room_id:int
    cloud_label:int
    line:tuple[tuple[int,int],tuple[int,int]]
    native_width:int
    native_height:int
    cloud_width:int
    cloud_height:int
    # Pixel codes: 0 outside selected room; 1/2 preview children;
    # 3 temporary cut strip. No device ID or changed serialized map.
    native_preview:bytes
    cloud_preview:bytes
    minimum_child_iou:float
    original_geometry_qualification:bool


@dataclass(frozen=True,slots=True,repr=False)
class _NativeArchive:
    fingerprints:tuple[str,str,str]
    width:int
    height:int
    native_ids:tuple[int,...]
    anchors:tuple
    masks:tuple[bytes,bytes]
    occupancy:tuple[geometry.Mask,geometry.Mask]
    cells:bytes
    blocked:bytes


@dataclass(frozen=True,slots=True,repr=False)
class PrivateNativePreview:
    source_fingerprints:tuple[str,str,str]
    native_room_id:int
    line:tuple[tuple[int,int],tuple[int,int]]
    width:int
    height:int
    preview_cells:bytes
    minimum_child_stability:float


def _prepare_native(finished,catalog,scheme_blob,mrpt,expected):
    need(type(expected) is tuple and len(expected)==3 and
         all(type(x) is bytes and 0<len(x)<=upload.MAX_DECOMPRESSED_BYTES
             for x in (finished,catalog,scheme_blob)) and
         all(type(x) is str and upload.image.SHA256.fullmatch(x) for x in expected) and
         tuple(geometry.sha(x) for x in (finished,catalog,scheme_blob))==expected)
    grid,cells=mrpt.grid_cells(finished)
    scheme=mrpt.scheme_file(scheme_blob,include_area_cells=True)
    occupancy=geometry.native_masks(finished,mrpt)
    anchors=anchor._anchors(mrpt.map_list(catalog),scheme,grid)
    order=tuple(sorted(anchors))
    w,h=grid["width"],grid["height"]
    seeds=tuple(anchors[r][1]*w+anchors[r][0] for r in order)
    blocked=region._boundary(scheme,grid)
    states,_=region._native_interiors(cells,blocked,w,h,seeds)
    return _NativeArchive(expected,w,h,order,tuple(sorted(anchors.items())),
                          (states[0][0],states[1][0]),occupancy,cells,blocked)


def _prepare(compressed,finished,catalog,scheme_blob,mrpt,expected):
    need(type(expected) is tuple and len(expected)==4 and
         all(type(x) is bytes and 0<len(x)<=upload.MAX_DECOMPRESSED_BYTES
             for x in (compressed,finished,catalog,scheme_blob)) and
         all(type(x) is str and upload.image.SHA256.fullmatch(x)
             for x in expected) and
         tuple(geometry.sha(x) for x in
               (compressed,finished,catalog,scheme_blob))==expected)
    inflated=upload._decompress(compressed,expected[0])
    idx=inventory.inventory(inflated,expected_inflated_sha256=geometry.sha(inflated),
                            compressed_source_sha256=expected[0])
    cloud=geometry.cloud_mask(inflated,idx)
    ev=named.inspect(inflated,idx)
    named.public_summary(ev)
    ids=frozenset(ev.candidate_segment_ids)
    need(bool(ids))
    block=next(b for b in idx.candidate_blocks if b.block_type=="MAP_IMAGE")
    raw=inflated[block.offset+40:block.offset+block.length]
    need(len(raw)==cloud.width*cloud.height and geometry.sha(raw)==cloud.source_sha256)
    archive=_prepare_native(finished,catalog,scheme_blob,mrpt,expected[1:])
    native=archive.occupancy
    anchors=dict(archive.anchors)
    order=archive.native_ids
    w,h=archive.width,archive.height
    states=archive.masks
    ranks=tuple(geometry._rank(cloud,n) for n in native)
    fits=tuple(r[0] for r in ranks)
    need((fits[0].orientation,fits[0].dx,fits[0].dy)==
         (fits[1].orientation,fits[1].dx,fits[1].dy))
    for n,r,f in zip(native,ranks,fits):
        margin=f.score-max(v.score for v in r if v.orientation!=f.orientation)
        near=geometry._wall_proximity(cloud,n,f)[-1]
        need(f.floor_jaccard>=geometry.MIN_FLOOR_JACCARD and
             margin>=geometry.MIN_ORIENTATION_MARGIN and f.score>r[1].score and
             min(near["native_wall_coverage"],near["cloud_wall_coverage"])>=
             MIN_WALL_COVERAGE_R2)
    qualified=[]
    for state,fit,n in zip(states,fits,native):
        matrix=region._overlap(state,w,h,raw,cloud.width,cloud.height,ids,fit)
        _,matches=region._metrics(matrix)
        nc,cc,inter=matrix
        projected=anchor._project(raw,cloud.width,cloud.height,ids,fit,n,anchors)
        chosen=set()
        for label,cid in matches:
            rid=order[label-1]
            if projected[rid]!=("stable_named_patch",cid):
                continue
            # Refuse substantial competing labels/rooms for this pair,
            # even if it is still the reciprocal best match.
            if any(other!=cid and inter.get((label,other),0)/nc[label]>=
                   region.SUBSTANTIAL_FRACTION for other in cc):
                continue
            if any(other!=label and inter.get((other,cid),0)/cc[cid]>=
                   region.SUBSTANTIAL_FRACTION for other in nc):
                continue
            chosen.add((rid,cid))
        qualified.append(chosen)
    eligible=tuple(sorted(qualified[0]&qualified[1]))
    need(bool(eligible))
    return _Pair(expected,w,h,cloud.width,cloud.height,raw,
                 states,order,eligible,fits[1],
                 geometry.compare(cloud,native)["distinct_geometry_candidate"])


def _line(a,b,w,h):
    need(all(type(p) is tuple and len(p)==2 and
             all(type(n) is int for n in p) and 0<=p[0]<w and 0<=p[1]<h
             for p in (a,b)),"invalid_line")
    need(a!=b,"invalid_line")
    need(a[0]==b[0] or a[1]==b[1],"non_axis_aligned")
    if a[0]==b[0]:
        return frozenset((a[0],y) for y in range(min(a[1],b[1]),max(a[1],b[1])+1))
    return frozenset((x,a[1]) for x in range(min(a[0],b[0]),max(a[0],b[0])+1))


def _components(points,eight=False,*,overflow="component_limit"):
    remaining=set(points)
    need(len(remaining)<=geometry.MAX_POINTS,"component_limit")
    groups=[]
    deltas=tuple((dx,dy) for dx in (-1,0,1) for dy in (-1,0,1)
                 if (dx or dy) and (eight or abs(dx)+abs(dy)==1))
    while remaining:
        need(len(groups)<3,overflow)
        seed=remaining.pop()
        pending=deque([seed])
        group={seed}
        while pending:
            x,y=pending.popleft()
            for dx,dy in deltas:
                p=(x+dx,y+dy)
                if p in remaining:
                    remaining.remove(p)
                    group.add(p)
                    pending.append(p)
        groups.append(frozenset(group))
    return tuple(sorted(groups,key=min))


def _split(mask,line,a,b,*,source="native"):
    need(source in ("native","cloud"))
    need(len(mask)>=2*MIN_CHILD_CELLS+MIN_CUT_CELLS,source+"_room_too_small")
    need(a not in mask and b not in mask,source+"_endpoint_inside")
    need(len(_components(mask,overflow=source+"_disconnected_source"))==1,
         source+"_disconnected_source")
    removed=mask&line
    need(MIN_CUT_CELLS<=len(removed)<=MAX_CUT_FRACTION*len(mask),source+"_cut_size")
    retained=mask-removed
    four=_components(retained,overflow=source+"_component_count")
    eight=_components(retained,True,overflow=source+"_component_count")
    need(len(four)==len(eight)==2,source+"_component_count")
    need(four==eight,source+"_connectivity_disagrees")
    need(min(map(len,four))>=max(MIN_CHILD_CELLS,math.ceil(MIN_CHILD_FRACTION*len(mask))),
         source+"_small_child")
    need(sum(map(len,four))+len(removed)==len(mask),"mask_integrity")
    return four,removed


def _forward(fit,p):
    a,b,c,d=geometry.ORIENTATIONS[fit.orientation]
    x,y=p
    return a*x+b*y+fit.dx,c*x+d*y+fit.dy


def _align_children(native,cloud):
    candidates=[]
    for p in (cloud,cloud[::-1]):
        intersections=[len(a&b) for a,b in zip(native,p)]
        if all(n/len(a)>=MIN_CHILD_COVERAGE and n/len(b)>=MIN_CHILD_COVERAGE
               for n,a,b in zip(intersections,native,p)):
            ious=tuple(n/(len(a)+len(b)-n) for n,a,b in zip(intersections,native,p))
            candidates.append((p,ious))
    need(len(candidates)==1,"child_overlap")
    return candidates[0]


def _mask_bytes(groups,removed,w,h,convert=None):
    out=bytearray(w*h)
    for k,points in enumerate((*groups,removed),1):
        for p in points:
            x,y=convert(p) if convert else p
            need(0<=x<w and 0<=y<h and not out[y*w+x])
            out[y*w+x]=k
    return bytes(out)


def _preview(pair,native_room_id,a,b):
    need(type(pair) is _Pair and type(native_room_id) is int)
    cid=next((cid for rid,cid in pair.eligible if rid==native_room_id),None)
    need(cid is not None,"room_not_eligible")
    label=pair.native_ids.index(native_room_id)+1
    w,h=pair.width,pair.height
    cw,ch=pair.cloud_width,pair.cloud_height
    line=_line(a,b,w,h)
    for p in line:
        x,y=anchor._inverse(pair.fit,p)
        need(0<=x<cw and 0<=y<ch,"outside_cloud_frame")
        v=pair.raw_cloud[y*cw+x]
        if 10<=v<=109:
            need((v-50 if v>=60 else v)==cid,"crosses_other_cloud_room")
        need(all(mask[p[1]*w+p[0]] in (0,label) for mask in pair.native_masks),
             "crosses_other_native_room")
    cloud=frozenset(_forward(pair.fit,(i%cw,i//cw))
                    for i,v in enumerate(pair.raw_cloud)
                    if 10<=v<=109 and (v-50 if v>=60 else v)==cid)
    cg,cr=_split(cloud,line,a,b,source="cloud")
    native_results=[]
    for mask in pair.native_masks:
        points=frozenset((i%w,i//w) for i,v in enumerate(mask) if v==label)
        ng,nr=_split(points,line,a,b)
        aligned,ious=_align_children(ng,cg)
        if aligned!=cg:
            ng=ng[::-1]
            ious=ious[::-1]
        native_results.append((ng,nr,ious))
    weak,strong=native_results
    need(all(s<=m and len(s)/len(m)>=MIN_CHILD_STABILITY
             for m,s in zip(weak[0],strong[0])),"child_threshold_instability")
    return PrivatePreview(pair.fingerprints,native_room_id,cid,(a,b),w,h,cw,ch,
        _mask_bytes(strong[0],strong[1],w,h),
        _mask_bytes(cg,cr,cw,ch,lambda p:anchor._inverse(pair.fit,p)),
        min(*weak[2],*strong[2]),pair.original_geometry_qualification)


def preview(compressed,finished,catalog,scheme,mrpt,*,expected_source_sha256,
            native_room_id,start,end):
    """Rebuild from exact original bytes; never load a persisted transform."""
    return _preview(_prepare(compressed,finished,catalog,scheme,mrpt,
                            expected_source_sha256),native_room_id,start,end)


def _native_preview(archive,native_room_id,a,b):
    """Native-only candidate geometry. Never relax the two-source gate."""
    need(type(archive) is _NativeArchive and type(native_room_id) is int)
    need(native_room_id in archive.native_ids,"room_not_eligible")
    label=archive.native_ids.index(native_room_id)+1
    w,h=archive.width,archive.height
    line=_line(a,b,w,h)
    for x,y in line:
        need(all(mask[y*w+x] in (0,label) for mask in archive.masks),
             "crosses_other_native_room")
    children=[]
    strips=[]
    for mask in archive.masks:
        selected=frozenset((i%w,i//w) for i,v in enumerate(mask) if v==label)
        groups,strip=_split(selected,line,a,b)
        children.append(groups)
        strips.append(strip)
    mid,strong=children
    # Match the entire retained components, not just sizes or centroids.
    # Strong-threshold components must be contained in mid-threshold ones.
    choices=[]
    for candidate in (strong,strong[::-1]):
        if all(s<=m and len(s)/len(m)>=MIN_CHILD_STABILITY
               for m,s in zip(mid,candidate)):
            choices.append(candidate)
    need(len(choices)==1 and strips[1]<=strips[0],"child_threshold_instability")
    matched=choices[0]
    ratio=min(len(s)/len(m) for m,s in zip(mid,matched))
    return PrivateNativePreview(archive.fingerprints,native_room_id,(a,b),w,h,
                                _mask_bytes(matched,strips[1],w,h),ratio)


def native_preview(finished,catalog,scheme,mrpt,*,expected_source_sha256,
                   native_room_id,start,end):
    """Build an archive-only native preview without a cloud export."""
    return _native_preview(_prepare_native(finished,catalog,scheme,mrpt,
                                           expected_source_sha256),
                           native_room_id,start,end)


def native_public_summary(value):
    need(type(value) is PrivateNativePreview and
         type(value.minimum_child_stability) is float and
         math.isfinite(value.minimum_child_stability) and
         MIN_CHILD_STABILITY<=value.minimum_child_stability<=1 and
         type(value.preview_cells) is bytes and
         0<value.width*value.height<=geometry.MAX_CELLS and
         len(value.preview_cells)==value.width*value.height and
         set(value.preview_cells)<={0,1,2,3} and
         min(value.preview_cells.count(1),value.preview_cells.count(2))>=MIN_CHILD_CELLS and
         value.preview_cells.count(3)>=MIN_CUT_CELLS)
    return {"format":"viomi-private-native-first-split-preview-v1",
            "preview_only":True,"cloud_source_required":False,
            "two_children_in_native_masks":True,
            "minimum_child_stability":round(value.minimum_child_stability,6),
            "native_masks_are_inferred_candidates_only":True,
            "dual_source_split_verified":False,
            "cloud_fragments_resolved":False,
            "active_floor_confirmed":False,"physical_same_map_verified":False,
            "stock_v8_point_arr_verified":False,"firmware_map_write_authorized":False,
            "navigation_authorized":False,"robot_commands":0,"filesystem_writes":0}


def public_refusal(error):
    """Fixed vocabulary only; never exception text, coordinates or room IDs."""
    reason=(error.reason if type(error) is PreviewRefusal else "unqualified_input")
    if type(reason) is not str or reason not in REFUSAL_REASONS:
        reason="unqualified_input"
    return {"format":"viomi-historical-split-refusal-v1",
            "status":"refused","reason":reason,
            "firmware_map_write_authorized":False,
            "navigation_authorized":False,"robot_commands":0}


def public_summary(value):
    need(type(value) is PrivatePreview and
         type(value.original_geometry_qualification) is bool and
         type(value.minimum_child_iou) is float and
         math.isfinite(value.minimum_child_iou) and
         0<value.minimum_child_iou<=1)
    for mask,w,h in ((value.native_preview,value.native_width,value.native_height),
                     (value.cloud_preview,value.cloud_width,value.cloud_height)):
        need(type(mask) is bytes and 0<w*h<=geometry.MAX_CELLS and
             len(mask)==w*h and set(mask)<={0,1,2,3} and
             min(mask.count(1),mask.count(2))>=MIN_CHILD_CELLS and
             mask.count(3)>=MIN_CUT_CELLS)
    return {"format":"viomi-private-historical-dual-mask-split-preview-v1",
            "preview_only":True,"two_children_in_both_source_masks":True,
            "minimum_child_iou":round(value.minimum_child_iou,6),
            "original_geometry_qualification":value.original_geometry_qualification,
            "native_masks_are_inferred_candidates_only":True,
            "native_room_correspondence_verified":False,
            "physical_same_map_verified":False,"active_floor_confirmed":False,
            "stock_v8_point_arr_verified":False,
            "firmware_map_write_authorized":False,"navigation_authorized":False,
            "robot_commands":0,"filesystem_writes":0}

def private_display_bundle(value):
    """Serialize two cropped, independent archive-only display masks.

    Keep the bundle private: it contains room shape and source hashes.
    It has no room IDs, world offsets, write intent or navigation data.
    The browser verifies the mask bytes, not independent source provenance.
    This function returns bytes and never creates a file.
    """
    public_summary(value)
    need(type(value.source_fingerprints) is tuple and
         len(value.source_fingerprints)==4 and
         all(type(x) is str and upload.image.SHA256.fullmatch(x)
             for x in value.source_fingerprints))
    def crop(mask,w,h):
        left,top,right,bottom=w,h,-1,-1
        for i,v in enumerate(mask):
            if v:
                x,y=i%w,i//w
                left,top=min(left,x),min(top,y)
                right,bottom=max(right,x),max(bottom,y)
        need(left<=right and top<=bottom,"mask_integrity")
        data=b"".join(mask[y*w+left:y*w+right+1]
                      for y in range(top,bottom+1))
        return {"width":right-left+1,"height":bottom-top+1,
                "sha256":geometry.sha(data),
                "cells_base64":base64.b64encode(data).decode("ascii")}
    return json.dumps({
        "format":"viomi-private-dual-mask-display-v1",
        "preview_only":True,"navigation_authorized":False,
        "firmware_map_write_authorized":False,
        "source_fingerprints":list(value.source_fingerprints),
        "native":crop(value.native_preview,value.native_width,value.native_height),
        "cloud":crop(value.cloud_preview,value.cloud_width,value.cloud_height),
    },sort_keys=True,separators=(",",":"),allow_nan=False).encode("ascii")

def private_native_workspace(finished,catalog,scheme,mrpt,*,expected_source_sha256,
                             archive_label,archive_sha256):
    """Private, cropped, source-bound RGB workspace PNG for the offline UI.

    R/G = complete ordinal room masks at thresholds 16/32. B = diagnostic
    occupancy/background. Never include a device room ID or world offset.
    The caller verifies the outer archive SHA; this function verifies all
    three original native member hashes. A preview is NOT a native edit.
    """
    import struct
    import zlib
    need(archive_label in ("parter","pietro") and
         type(archive_sha256) is str and upload.image.SHA256.fullmatch(archive_sha256))
    a=_prepare_native(finished,catalog,scheme,mrpt,expected_source_sha256)
    w,h=a.width,a.height
    mid,strong=a.masks
    n=len(a.native_ids)
    need(0<n<=64 and len(mid)==len(strong)==len(a.cells)==len(a.blocked)==w*h)
    left,top,right,bottom=w,h,-1,-1
    counts_mid=[0]*(n+1)
    counts_strong=[0]*(n+1)
    for i,(m,s,v,b) in enumerate(zip(mid,strong,a.cells,a.blocked)):
        need(0<=m<=n and 0<=s<=n and b in (0,1) and
             (not m or (not b and 16<v<128)) and
             (not s or (s==m and 32<v<128)))
        counts_mid[m]+=1
        counts_strong[s]+=1
        if m:
            x,y=i%w,i//w
            left,top,right,bottom=min(left,x),min(top,y),max(right,x),max(bottom,y)
    need(all(0<s<=m and s/m>=MIN_CHILD_STABILITY
             for m,s in zip(counts_mid[1:],counts_strong[1:])))
    need(left<=right and top<=bottom)
    left,top=max(0,left-2),max(0,top-2)
    right,bottom=min(w-1,right+2),min(h-1,bottom+2)
    cw,ch=right-left+1,bottom-top+1
    rgb=bytearray(cw*ch*3)
    for y in range(ch):
        for x in range(cw):
            i=(y+top)*w+x+left
            v=a.cells[i] if a.cells[i]<128 else a.cells[i]-256
            bg=3 if a.blocked[i] else 1 if v< -32 else 2 if v>32 else 4 if v else 0
            j=(y*cw+x)*3
            rgb[j:j+3]=bytes((mid[i],strong[i],bg))
    meta={"format":"viomi-private-native-workspace-v1","archive_label":archive_label,
          "archive_sha256":archive_sha256,
          "source_fingerprints":list(a.fingerprints),"width":cw,"height":ch,
          "room_count":n,"pixels_sha256":geometry.sha(rgb),
          "preview_only":True,"navigation_authorized":False,
          "firmware_map_write_authorized":False}
    def chunk(tag,body):
        return struct.pack(">I",len(body))+tag+body+struct.pack(">I",zlib.crc32(tag+body))
    scan=b"".join(b"\0"+rgb[y*cw*3:(y+1)*cw*3] for y in range(ch))
    png=(b"\x89PNG\r\n\x1a\n"+
         chunk(b"IHDR",struct.pack(">IIBBBBB",cw,ch,8,2,0,0,0))+
         chunk(b"tEXt",b"ViomiWorkspace\0"+json.dumps(meta,sort_keys=True,
               separators=(",",":"),allow_nan=False).encode("ascii"))+
         chunk(b"IDAT",zlib.compress(scan,9))+chunk(b"IEND",b""))
    need(len(png)<=8*1024*1024)
    return png

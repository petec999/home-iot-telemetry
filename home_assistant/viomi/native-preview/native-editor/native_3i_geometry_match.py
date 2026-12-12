#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded private comparison of saved 3i and MRPT occupancy geometry.

Evaluate eight integer-cell orientations and a limited translation search at
two independent signed MRPT occupancy thresholds. Equal cell resolution is
required; no scale fitting, resampling, arbitrary rotation, floor identity,
navigation, or vendor RPC inference. Return only aggregate scores publicly.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import struct
import threeirobotix_upload_inventory as inventory

MAX_CELLS=2_000_000
MAX_POINTS=500_000
MAX_DIM=2048
SHIFT_RADIUS=3
THRESHOLDS=(16,32)
MIN_FLOOR_JACCARD=.72
MIN_WALL_JACCARD=.25
MIN_ORIENTATION_MARGIN=.04
WALL_PROXIMITY_RADII=(0,1,2)
ORIENTATIONS=((1,0,0,1),(0,-1,1,0),(-1,0,0,-1),(0,1,-1,0),
              (-1,0,0,1),(0,1,1,0),(1,0,0,-1),(0,-1,-1,0))


def need(ok,message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True,slots=True)
class Mask:
    floor:frozenset
    walls:frozenset
    width:int
    height:int
    resolution:float
    source_sha256:str


def make_mask(cells,width,height,resolution,source_sha256,*,native_threshold=None):
    need(type(cells) is bytes and type(width) is int and type(height) is int and
         2<=width<=MAX_DIM and 2<=height<=MAX_DIM and
         0<width*height<=MAX_CELLS and len(cells)==width*height and
         type(resolution) in (float,int) and math.isfinite(resolution) and
         0<resolution<=1 and sha(cells)==source_sha256,
         "Invalid source raster")
    need(native_threshold is None or native_threshold in THRESHOLDS,
         "Unknown signed occupancy threshold")
    floor=set()
    walls=set()
    for i,v in enumerate(cells):
        if native_threshold is None:
            # Conservative cloud floor convention from existing V8 comparator.
            # Exclude all unknown labels instead of silently interpreting them.
            kind=1 if v in (1,2) or 10<=v<=109 else 2 if v==255 else 0
        else:
            signed=v if v<128 else v-256
            kind=1 if signed>native_threshold else 2 if signed < -native_threshold else 0
        if kind:
            (floor if kind==1 else walls).add((i%width,i//width))
            need(len(floor)+len(walls)<=MAX_POINTS,"Too many explored cells")
    need(len(floor)>=16 and len(walls)>=8,"Insufficient independent geometry")
    return Mask(frozenset(floor),frozenset(walls),width,height,resolution,source_sha256)


def cloud_mask(inflated,index):
    inventory.public_summary(index)
    need(type(inflated) is bytes and sha(inflated)==index.inflated_source_sha256,
         "Stale cloud source")
    blocks=[b for b in index.candidate_blocks if b.block_type=="MAP_IMAGE"]
    need(len(blocks)==1,"No unique image block")
    block=blocks[0]
    raw=inflated[block.offset:block.offset+block.length]
    need(sha(raw)==block.sha256==index.prefix.image_block_sha256,
         "Cloud block hash mismatch")
    frame=index.prefix.image_frame
    res=struct.unpack_from("<f",raw,36)[0]
    return make_mask(raw[40:],frame.width_pixels,frame.height_pixels,res,
                     sha(raw[40:]))


def native_masks(blob,mrpt):
    grid,cells=mrpt.grid_cells(blob)
    need(grid.get("complete_grid_object_validated") is True and
         grid["bits_per_cell"]==8 and sha(cells)==grid["cells_sha256"],
         "Native grid is not fully validated")
    w,h=grid["width"],grid["height"]
    xmin,xmax,ymin,ymax,res=grid["bounds_and_resolution_raw"]
    need(math.isclose(xmax-xmin,w*res,rel_tol=1e-5,abs_tol=res*.05) and
         math.isclose(ymax-ymin,h*res,rel_tol=1e-5,abs_tol=res*.05),
         "Native extent does not match the grid")
    return tuple(make_mask(cells,w,h,res,grid["cells_sha256"],
                           native_threshold=t) for t in THRESHOLDS)


def _oriented(mask,matrix):
    a,b,c,d=matrix
    def transform(points):
        return [(a*x+b*y,c*x+d*y) for x,y in points]
    floor=transform(mask.floor)
    walls=transform(mask.walls)
    left=min(min(x for x,y in floor),min(x for x,y in walls))
    top=min(min(y for x,y in floor),min(y for x,y in walls))
    def rows(points):
        result={}
        for x,y in points:
            row=y-top
            result[row]=result.get(row,0)|(1<<(x-left))
        return result
    return rows(floor),rows(walls),(left,top)


def _intersection(left,right,dx,dy):
    total=0
    for y,bits in right.items():
        shifted=bits<<dx if dx>=0 else bits>>-dx
        total+=(left.get(y+dy,0)&shifted).bit_count()
    return total


def _jaccard(n,a,b):
    return n/(a+b-n)


@dataclass(frozen=True,slots=True)
class Fit:
    orientation:int
    dx:int
    dy:int
    floor_jaccard:float
    wall_jaccard:float
    score:float


def _rank(cloud,native):
    need(type(cloud) is Mask and type(native) is Mask and
         math.isclose(cloud.resolution,native.resolution,rel_tol=.005,abs_tol=.0001),
         "Different grid resolution; resampling is not qualified")
    left_f,left_w,origin=_oriented(native,ORIENTATIONS[0])
    fits=[]
    for i,matrix in enumerate(ORIENTATIONS):
        right_f,right_w,cloud_origin=_oriented(cloud,matrix)
        for dx in range(-SHIFT_RADIUS,SHIFT_RADIUS+1):
            for dy in range(-SHIFT_RADIUS,SHIFT_RADIUS+1):
                f=_jaccard(_intersection(left_f,right_f,dx,dy),
                            len(cloud.floor),len(native.floor))
                w=_jaccard(_intersection(left_w,right_w,dx,dy),
                            len(cloud.walls),len(native.walls))
                # Keep the real integer-cell translation privately.
                tx=origin[0]-cloud_origin[0]+dx
                ty=origin[1]-cloud_origin[1]+dy
                fits.append(Fit(i,tx,ty,f,w,.75*f+.25*w))
    return sorted(fits,key=lambda f:(-f.score,-f.floor_jaccard,
                                       -f.wall_jaccard,f.orientation,f.dx,f.dy))


def _near_count(left,right,dx,dy,radius):
    """Count original left wall pixels near transformed right wall pixels.

    Chebyshev distance in integer cells. Union neighbors first so that
    several nearby walls never double-count a source pixel. Negative
    shifted coordinates are outside the target bitset and are discarded.
    """
    need(type(radius) is int and radius in WALL_PROXIMITY_RADII,
         "Unknown wall comparison radius")
    total=0
    for y,bits in left.items():
        neighbors=0
        for row in range(y-dy-radius,y-dy+radius+1):
            source=right.get(row,0)
            if not source:
                continue
            for delta in range(-radius,radius+1):
                shift=dx+delta
                neighbors|=source<<shift if shift>=0 else source>>-shift
        total+=(bits&neighbors).bit_count()
    return total


def _wall_proximity(cloud,native,fit):
    """Diagnostic at the already chosen pose; never refit or authorize."""
    _,left,left_origin=_oriented(native,ORIENTATIONS[0])
    _,right,right_origin=_oriented(cloud,ORIENTATIONS[fit.orientation])
    dx=fit.dx+right_origin[0]-left_origin[0]
    dy=fit.dy+right_origin[1]-left_origin[1]
    result=[]
    for r in WALL_PROXIMITY_RADII:
        n=_near_count(left,right,dx,dy,r)/len(native.walls)
        c=_near_count(right,left,-dx,-dy,r)/len(cloud.walls)
        result.append({"radius_cells":r,
                       "native_wall_coverage":round(n,6),
                       "cloud_wall_coverage":round(c,6),
                       "symmetric_f1":round(2*n*c/(n+c) if n+c else 0.,6)})
    return result


def compare(cloud,native_pair):
    need(type(native_pair) is tuple and len(native_pair)==len(THRESHOLDS) and
         native_pair[0].source_sha256==native_pair[1].source_sha256 and
         (native_pair[0].width,native_pair[0].height,native_pair[0].resolution)==
         (native_pair[1].width,native_pair[1].height,native_pair[1].resolution),
         "Native threshold masks must come from the same grid")
    ranks=tuple(_rank(cloud,n) for n in native_pair)
    best=tuple(r[0] for r in ranks)
    margins=tuple(b.score-max(f.score for f in r if f.orientation!=b.orientation)
                  for b,r in zip(best,ranks))
    # Do not silently select among similarly scoring poses, including shifts.
    pose_margins=tuple(r[0].score-r[1].score for r in ranks)
    stable=(best[0].orientation==best[1].orientation and
            abs(best[0].dx-best[1].dx)<=1 and abs(best[0].dy-best[1].dy)<=1)
    good=(stable and min(margins)>=MIN_ORIENTATION_MARGIN and
          min(pose_margins)>1e-8 and
          all(f.floor_jaccard>=MIN_FLOOR_JACCARD and
              f.wall_jaccard>=MIN_WALL_JACCARD for f in best))
    return {"format":"viomi-private-3i-mrpt-geometry-candidate-v1",
            "tested_orientations":len(ORIENTATIONS),
            "tested_translations_per_orientation":(2*SHIFT_RADIUS+1)**2,
            "thresholds":[{"native_abs_threshold":t,
                           "floor_jaccard":round(f.floor_jaccard,6),
                           "wall_jaccard":round(f.wall_jaccard,6),
                           "weighted_score":round(f.score,6),
                           "orientation_margin":round(m,6),
                           "next_pose_margin":round(p,6),
                           "wall_proximity":_wall_proximity(cloud,n,f)}
                          for t,n,f,m,p in zip(THRESHOLDS,native_pair,best,margins,pose_margins)],
            "wall_proximity_distance":"chebyshev_cells_at_original_best_pose",
            "wall_proximity_changes_qualification":False,
            "threshold_pose_stable":stable,
            "distinct_geometry_candidate":good,
            "physical_same_map_verified":False,
            "native_coordinate_registration_verified":False,
            "firmware_map_write_authorized":False,
            "navigation_authorized":False,
            "private_pose_and_source_geometry_omitted":True,
            "robot_commands":0,"filesystem_writes":0}

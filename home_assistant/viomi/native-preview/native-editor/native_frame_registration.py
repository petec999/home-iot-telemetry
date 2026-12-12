#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""OFFLINE registration of a rendered Viomi floor map to its native MRPT grid.

This is a map-agnostic, NO-DEVICE-COMMAND prerequisite for converting a
user-drawn line on the HA map into native occupancy-grid reference cells.
It is NOT a conversion to Viomi pointArr/vendor wire coordinates.

Require >=4 independently corroborated, same-snapshot landmark pairs:
  rendered (UI/canvas pixel) -> native MRPT grid (cell-center coordinates).
Estimate a uniform-scale, rotated similarity transform, also considering
mirrored screen axes. Pick the farthest-apart pair, validate two or more
non-collinear held-out landmarks, and refuse large residuals, stale map
identity, missing grid, or points outside the verified grid.

This does not assume K11, 'parter', image dimensions, floors or map count;
every new native map identity requires its own independent qualification.
No geometry, house names, native map IDs or actual private coordinates
leave the caller. No I/O, network, HA or robot APIs. Never authorize
firmware map writes or fabricate a split room ID.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

MAX_LANDMARKS=32
MIN_LANDMARKS=4
MIN_NONCOLLINEAR=0.005
MAX_RESIDUAL_CELLS=0.35
SHA=re.compile(r"[0-9a-f]{64}\Z")


class UnregisteredMap(ValueError):
    """The rendered map and native grid are not independently aligned."""


def need(ok,why):
    if not ok:
        raise UnregisteredMap(why)


def _point(value):
    need(type(value) is tuple and len(value)==2 and
         all(type(x) in (float,int) and math.isfinite(x) and abs(x)<=1e6
             for x in value),
         "Invalid bounded map reference point")
    return float(value[0]),float(value[1])


@dataclass(frozen=True,slots=True)
class Witness:
    rendered:tuple[float,float]
    native_cell:tuple[float,float]
    source_identity_sha256:str


@dataclass(frozen=True,slots=True)
class NativeFrame:
    width:int
    height:int
    bounds:tuple[float,float,float,float,float]
    source_identity_sha256:str


@dataclass(frozen=True,slots=True)
class Registration:
    identity:str
    frame:NativeFrame
    # Native-grid center coordinates. Not vendor pointArr coordinates.
    scale_a:float
    scale_b:float
    offset_x:float
    offset_y:float
    mirrored:bool
    witness_count:int
    held_out_count:int
    max_error_cells:float
    native_grid_registration_verified:bool=True
    vendor_point_arr_registration_verified:bool=False
    actual_room_split_verified:bool=False
    firmware_map_write_authorized:bool=False


def _frame(frame):
    need(type(frame) is NativeFrame and type(frame.width) is int and
         type(frame.height) is int and 2<=frame.width<=16384 and
         2<=frame.height<=16384 and
         type(frame.bounds) is tuple and len(frame.bounds)==5 and
         type(frame.source_identity_sha256) is str and
         SHA.fullmatch(frame.source_identity_sha256) is not None,
         "Unknown complete native grid reference frame")
    xmin,xmax,ymin,ymax,res=frame.bounds
    need(all(type(v) in (float,int) and math.isfinite(v) for v in
             frame.bounds) and
         xmin<xmax and ymin<ymax and 0<res<=100 and
         math.isclose(xmax-xmin,frame.width*res,rel_tol=1e-5,abs_tol=res*.05) and
         math.isclose(ymax-ymin,frame.height*res,rel_tol=1e-5,abs_tol=res*.05),
         "Native grid bounds and dimensions do not agree")
    return frame


def _transform(screen,a,b,ox,oy,mirrored):
    x,y=screen
    if mirrored:
        # x'=a*x+b*y+ox; y'=b*x-a*y+oy
        return (a*x+b*y+ox,b*x-a*y+oy)
    return (a*x-b*y+ox,b*x+a*y+oy)


def _fit_pair(first,second,mirrored):
    p,q=first.rendered,second.rendered
    native_a,native_b=first.native_cell,second.native_cell
    dx=q[0]-p[0];dy=q[1]-p[1]
    nx=native_b[0]-native_a[0]
    ny=native_b[1]-native_a[1]
    denominator=dx*dx+dy*dy
    need(denominator>1e-5,"Landmark points are too close")
    if mirrored:
        a=(nx*dx-ny*dy)/denominator
        b=(nx*dy+ny*dx)/denominator
    else:
        a=(nx*dx+ny*dy)/denominator
        b=(ny*dx-nx*dy)/denominator
    scale=math.hypot(a,b)
    need(1e-5<scale<100,"Implausible screen to native grid scale")
    pred=_transform(p,a,b,0,0,mirrored)
    ox=native_a[0]-pred[0]
    oy=native_a[1]-pred[1]
    return a,b,ox,oy


def qualify(frame:NativeFrame,witnesses:tuple[Witness,...],
            expected_map_identity:str) -> Registration:
    _frame(frame)
    need(type(expected_map_identity) is str and
         SHA.fullmatch(expected_map_identity) is not None and
         frame.source_identity_sha256==expected_map_identity,
         "Native map identity has changed")
    need(type(witnesses) is tuple and
         MIN_LANDMARKS<=len(witnesses)<=MAX_LANDMARKS,
         "At least four bounded landmarks required")
    pts=[]
    for w in witnesses:
        need(type(w) is Witness and
             w.source_identity_sha256==expected_map_identity,
             "Landmark belongs to a different source map")
        screen=_point(w.rendered)
        grid=_point(w.native_cell)
        need(0<=grid[0]<frame.width and 0<=grid[1]<frame.height,
             "Independent native landmark outside grid")
        pts.append(Witness(screen,grid,expected_map_identity))
    # Repeated points are not independent calibration evidence. Reject
    # duplicates on BOTH sides rather than counting them as held-out checks.
    # Quantization only detects sub-microcell duplicates; the strict residual
    # and non-collinearity checks below remain responsible for alignment.
    need(len({(round(p.rendered[0],6),round(p.rendered[1],6))
              for p in pts})==len(pts),
         "Repeated rendered landmark is not independent evidence")
    need(len({(round(p.native_cell[0],6),round(p.native_cell[1],6))
              for p in pts})==len(pts),
         "Repeated native landmark is not independent evidence")

    # Farthest known pair gives the most stable scale/rotation estimate.
    _,i,j=max(
        ((math.dist(pts[a].rendered,pts[b].rendered),a,b)
         for a in range(len(pts)) for b in range(a+1,len(pts))),
        key=lambda obj:obj[0]
    )
    selected=(pts[i],pts[j])
    size=math.dist(selected[0].rendered,selected[1].rendered)
    need(size>=3,"Reference landmarks too close")
    # Require at least one third, independent NON-collinear witness, so
    # reflection/rotation cannot be chosen from a one-dimensional sample.
    x0,y0=selected[0].rendered
    x1,y1=selected[1].rendered
    need(any(
        abs((x1-x0)*(p.rendered[1]-y0)-
            (y1-y0)*(p.rendered[0]-x0))>MIN_NONCOLLINEAR*size*size
        for k,p in enumerate(pts) if k not in (i,j)),
        "Native map landmarks are degenerate/collinear")
    proposals=[]
    for mirror in (False,True):
        a,b,ox,oy=_fit_pair(selected[0],selected[1],mirror)
        errors=[math.dist(
            _transform(p.rendered,a,b,ox,oy,mirror),
            p.native_cell) for p in pts]
        heldout=[errors[k] for k in range(len(pts)) if k not in (i,j)]
        proposals.append((max(heldout),sum(x*x for x in heldout),
                          mirror,a,b,ox,oy,errors))
    chosen=min(proposals,key=lambda x:(x[0],x[1]))
    max_error,_,mirror,a,b,ox,oy,errors=chosen
    need(max_error<=MAX_RESIDUAL_CELLS,
         "Rendered and native map landmarks cannot be registered")
    return Registration(
        expected_map_identity,frame,a,b,ox,oy,mirror,
        len(pts),len(pts)-2,max(errors))


def validate_registration(registration:Registration,
                          expected_map_identity:str)->None:
    """Revalidate an offline calibration before any later geometry use.

    This checks internal consistency, not authenticity of source witnesses.
    """
    need(type(registration) is Registration and
         registration.native_grid_registration_verified is True and
         registration.vendor_point_arr_registration_verified is False and
         registration.actual_room_split_verified is False and
         registration.firmware_map_write_authorized is False and
         type(expected_map_identity) is str and
         SHA.fullmatch(expected_map_identity) is not None and
         registration.identity==expected_map_identity,
         "Native map registration is missing/stale/overqualified")
    _frame(registration.frame)
    need(registration.frame.source_identity_sha256==expected_map_identity and
         type(registration.witness_count) is int and
         MIN_LANDMARKS<=registration.witness_count<=MAX_LANDMARKS and
         type(registration.held_out_count) is int and
         registration.held_out_count==registration.witness_count-2 and
         type(registration.mirrored) is bool and
         type(registration.max_error_cells) in (float,int) and
         math.isfinite(registration.max_error_cells) and
         0<=registration.max_error_cells<=MAX_RESIDUAL_CELLS and
         all(type(x) in (float,int) and math.isfinite(x) and abs(x)<=1e7
             for x in (registration.scale_a,registration.scale_b,
                       registration.offset_x,registration.offset_y)) and
         1e-5<math.hypot(registration.scale_a,registration.scale_b)<100,
         "Invalid stored native map registration evidence")


def native_cell(registration:Registration,
                rendered:tuple[float,float],
                *,expected_map_identity:str) -> tuple[float,float]:
    validate_registration(registration,expected_map_identity)
    point=_point(rendered)
    x,y=_transform(point,
                   registration.scale_a,registration.scale_b,
                   registration.offset_x,registration.offset_y,
                   registration.mirrored)
    need(-1e-8<=x<registration.frame.width and
         -1e-8<=y<registration.frame.height,
         "Cut endpoint outside native occupancy grid")
    return max(0,x),max(0,y)


def cut_preview(registration:Registration,
                rendered_a:tuple[float,float],
                rendered_b:tuple[float,float],
                *,expected_map_identity:str) -> dict:
    a=native_cell(registration,rendered_a,
                  expected_map_identity=expected_map_identity)
    b=native_cell(registration,rendered_b,
                  expected_map_identity=expected_map_identity)
    need(math.dist(a,b)>=2,"Candidate cut is shorter than two grid cells")
    # Contains private native coordinates: this return must NEVER be
    # serialized to a public GitHub issue/log or /config/www path.
    return {
        "format":"viomi-private-rendered-native-cut-preview-v1",
        "source_identity_sha256":expected_map_identity,
        "native_grid_endpoints":(a,b),
        "native_grid_registration_verified":True,
        "vendor_coordinate_transform_verified":False,
        "native_room_geometry_split_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
    }


def privacy_summary(registration:Registration) -> dict:
    validate_registration(registration,registration.identity)
    return {
        "format":"viomi-native-rendered-frame-registration-v1",
        "native_grid_alignment_qualified":True,
        "landmark_count":registration.witness_count,
        "independent_heldout_count":registration.held_out_count,
        "max_residual_grid_cells":round(registration.max_error_cells,4),
        "mirroring_detected":registration.mirrored,
        "private_native_map_sha_omitted":True,
        "private_coordinates_omitted":True,
        "vendor_point_arr_registration_verified":False,
        "room_split_geometry_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
    }

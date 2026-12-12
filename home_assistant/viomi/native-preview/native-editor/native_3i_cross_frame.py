#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""PRIVATE inert geometry candidate: 3i uploaded-map -> native MRPT grid.

This module DOES NOT infer image provenance from similar-looking rooms.
It requires >=4 separately supplied, double-SHA-bound image/native landmark
pairs and independent reference frames. It fits the geometrical transform
using native_frame_registration, and converts native cells back to uploaded
3i image units for *reference math only*.

The authenticity/independence of landmark measurements, equality of a
3i uploaded vendorMapId and the native customer map ID, and the stock V8
pointArr coordinate contract are NOT proved by supplying paired numbers.
No RPC, persistence, network, filesystem or device operations exist here.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import native_frame_registration as native
import threeirobotix_frame_reference as threei
import threeirobotix_cut_geometry as cut
import threeirobotix_upload_inventory as inventory

MIN_LANDMARKS=native.MIN_LANDMARKS


class UnqualifiedCrossFrame(ValueError):
    """The two independent map source frames cannot be geometrically fit."""


def need(ok,message):
    if not ok:
        raise UnqualifiedCrossFrame(message)


@dataclass(frozen=True,slots=True)
class PairedLandmark:
    image_point:tuple[float,float]
    native_cell:tuple[float,float]
    image_source_sha256:str
    native_source_sha256:str


@dataclass(frozen=True,slots=True)
class PrivateCrossFrame:
    image_frame:threei.ImageFrame
    native_registration:native.Registration
    image_source_sha256:str
    native_source_sha256:str
    paired_landmarks:tuple[PairedLandmark,...]
    # Authenticated landmark provenance is an external, uncompleted gate.
    independent_landmark_provenance_verified:bool=False
    native_customer_vendor_map_id_equivalence_verified:bool=False
    stock_v8_point_arr_verified:bool=False
    firmware_map_write_authorized:bool=False


def qualify_geometry(image:threei.ImageFrame,
                     frame:native.NativeFrame,
                     anchors:tuple[PairedLandmark,...],*,
                     expected_image_sha256:str,
                     expected_native_sha256:str)->PrivateCrossFrame:
    threei._frame(image,expected_image_sha256)
    native._frame(frame)
    need(frame.source_identity_sha256==expected_native_sha256 and
         expected_image_sha256!=expected_native_sha256 and
         type(anchors) is tuple and
         MIN_LANDMARKS<=len(anchors)<=native.MAX_LANDMARKS,
         "Wrong native image or insufficient independent landmarks")
    paired=[]
    for p in anchors:
        need(type(p) is PairedLandmark and
             p.image_source_sha256==expected_image_sha256 and
             p.native_source_sha256==expected_native_sha256,
             "Cross-frame landmark belongs to another snapshot")
        img=threei._image_point(image,p.image_point)
        cell=native._point(p.native_cell)
        paired.append(native.Witness(img,cell,expected_native_sha256))
    reg=native.qualify(frame,tuple(paired),expected_native_sha256)
    native.validate_registration(reg,expected_native_sha256)
    return PrivateCrossFrame(
        image,reg,expected_image_sha256,expected_native_sha256,anchors)


def _check(fitted:PrivateCrossFrame)->None:
    need(type(fitted) is PrivateCrossFrame and
         fitted.independent_landmark_provenance_verified is False and
         fitted.native_customer_vendor_map_id_equivalence_verified is False and
         fitted.stock_v8_point_arr_verified is False and
         fitted.firmware_map_write_authorized is False and
         type(fitted.image_source_sha256) is str and
         type(fitted.native_source_sha256) is str and
         fitted.image_source_sha256!=fitted.native_source_sha256,
         "Unexpected cross-frame evidence or hardware authority")
    threei._frame(fitted.image_frame,fitted.image_source_sha256)
    native.validate_registration(fitted.native_registration,
                                 fitted.native_source_sha256)
    # A plausible-looking restored coefficient is not enough. Reconstruct
    # the deterministic fit from the original private, SHA-paired witnesses.
    rebuilt=qualify_geometry(
        fitted.image_frame,fitted.native_registration.frame,
        fitted.paired_landmarks,
        expected_image_sha256=fitted.image_source_sha256,
        expected_native_sha256=fitted.native_source_sha256)
    need(rebuilt==fitted,"Restored calibration disagrees with its witnesses")


def raw_cell_center(image:threei.ImageFrame,
                    point:tuple[int,int],*,
                    expected_image_sha256:str)->tuple[float,float]:
    """Raw row-major (column,row) -> center in Valetudo map units.

    Public parser uses (column,height-row-1) for raster indices.
    The half-pixel offset is our explicit CELL CENTER convention, not a
    stock-firmware or screen/canvas coordinate assertion.
    """
    threei._frame(image,expected_image_sha256)
    col,row=cut._pixel_point(point,image.width_pixels,image.height_pixels)
    size=image.pixel_size
    return threei._image_point(image,(
        (col+0.5)*size,(image.height_pixels-row-0.5)*size))


@dataclass(frozen=True,slots=True)
class RawCellLandmark:
    raw_cell:tuple[int,int]
    native_cell:tuple[float,float]
    image_source_sha256:str
    native_source_sha256:str


def qualify_raw_geometry(image:threei.ImageFrame,frame:native.NativeFrame,
                         anchors:tuple[RawCellLandmark,...],*,
                         expected_image_sha256:str,
                         expected_native_sha256:str)->PrivateCrossFrame:
    """Explicitly convert raw source cells before the independent fit."""
    need(type(anchors) is tuple and
         MIN_LANDMARKS<=len(anchors)<=native.MAX_LANDMARKS,
         "Insufficient bounded raw-cell landmarks")
    paired=[]
    for anchor in anchors:
        need(type(anchor) is RawCellLandmark and
             anchor.image_source_sha256==expected_image_sha256 and
             anchor.native_source_sha256==expected_native_sha256,
             "Raw-cell witness belongs to another source")
        paired.append(PairedLandmark(
            raw_cell_center(image,anchor.raw_cell,
                            expected_image_sha256=expected_image_sha256),
            anchor.native_cell,anchor.image_source_sha256,
            anchor.native_source_sha256))
    return qualify_geometry(
        image,frame,tuple(paired),
        expected_image_sha256=expected_image_sha256,
        expected_native_sha256=expected_native_sha256)


def native_cell_to_image(fitted:PrivateCrossFrame,
                         point:tuple[float,float])->tuple[float,float]:
    """Inverse of a synthetic geometric fit, not a confirmed V8 wire pose."""
    _check(fitted)
    p=native._point(point)
    frame=fitted.native_registration.frame
    need(0<=p[0]<frame.width and 0<=p[1]<frame.height,
         "Native cell outside its verified source grid")
    reg=fitted.native_registration
    dx=p[0]-reg.offset_x
    dy=p[1]-reg.offset_y
    denom=reg.scale_a*reg.scale_a+reg.scale_b*reg.scale_b
    need(1e-10<denom<1e4,"Degenerate cross-frame transform")
    x=(reg.scale_a*dx+reg.scale_b*dy)/denom
    y=((reg.scale_b*dx-reg.scale_a*dy)/denom if reg.mirrored
       else (-reg.scale_b*dx+reg.scale_a*dy)/denom)
    return threei._image_point(fitted.image_frame,(x,y))


def reference_line_from_native(fitted:PrivateCrossFrame,
                               native_a:tuple[float,float],
                               native_b:tuple[float,float],
                               )->threei.PrivateReferenceLine:
    """No map ID, pointArr or type serialization; private diagnostic only."""
    a=native_cell_to_image(fitted,native_a)
    b=native_cell_to_image(fitted,native_b)
    return threei.private_line(
        fitted.image_frame,a,b,
        expected_image_sha256=fitted.image_source_sha256)


def project_source_cut(inflated:bytes,source_index:inventory.PrivateInventory,
                       simulation:cut.PrivateCutSimulation,
                       fitted:PrivateCrossFrame)->dict:
    """Revalidate the original bytes and project a qualified raw cut.

    The output contains PRIVATE coordinates; no stock RPC is constructed.
    Matching both source hashes does not prove a shared physical map.
    """
    _check(fitted)
    inventory.public_summary(source_index)
    cut.public_summary(simulation)
    need(source_index.prefix.image_frame==fitted.image_frame and
         source_index.prefix.image_block_sha256==fitted.image_source_sha256 and
         simulation.topology_source.source_inflated_sha256==
             source_index.inflated_source_sha256 and
         simulation.topology_source.source_image_block_sha256==
             fitted.image_source_sha256,
         "Raw cut and registered image are not the same source")
    # Replay against original immutable bytes, not just stored metadata.
    rebuilt=cut.simulate(
        inflated,source_index,simulation.candidate_segment_id,
        simulation.image_line_cells[0],simulation.image_line_cells[-1])
    need(rebuilt==simulation,"Restored cut disagrees with original pixels")
    endpoints=tuple(raw_cell_center(
        fitted.image_frame,p,expected_image_sha256=fitted.image_source_sha256)
        for p in (simulation.image_line_cells[0],
                  simulation.image_line_cells[-1]))
    projected=native.cut_preview(
        fitted.native_registration,*endpoints,
        expected_map_identity=fitted.native_source_sha256)
    return {
        "format":"viomi-private-3i-raw-cut-native-projection-v1",
        "source_image_sha256":fitted.image_source_sha256,
        "source_native_sha256":fitted.native_source_sha256,
        "native_grid_endpoints":projected["native_grid_endpoints"],
        "raw_cell_center_projection_only":True,
        "physical_same_map_verified":False,
        "stock_v8_point_arr_verified":False,
        "native_room_split_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
    }


def public_summary(fitted:PrivateCrossFrame)->dict:
    _check(fitted)
    r=fitted.native_registration
    return {
        "format":"viomi-private-native-3i-geometry-fit-v1",
        "source_sha_pair_checked":True,
        "distinct_landmarks_geometrically_fit":r.witness_count,
        "held_out_reference_landmarks":r.held_out_count,
        "max_fit_residual_native_cells":round(r.max_error_cells,4),
        "independent_landmark_source_provenance_verified":False,
        "native_customer_vendor_map_id_equivalence_verified":False,
        "stock_v8_point_arr_frame_verified":False,
        "private_source_id_map_id_and_geometry_omitted":True,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

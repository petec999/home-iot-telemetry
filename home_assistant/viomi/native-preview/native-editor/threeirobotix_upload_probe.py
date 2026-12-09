#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded OFFLINE inspection of a SAVED zlib 3iRobotix uploaded-map stream.

The pinned public Valetudo 3iRobotix parser uses zlib.inflate(), reads its
two-byte flags and 'uniqueMapId' at bytes 4..7, and discovers fixed-order
blocks using the repeated unique ID. Both ROBOT_STATUS (flag 1) and MAP_IMAGE
(flag 2) are required. The fallback parser assumes a 48-byte status record
on TEMPORARY maps, but regular nonzero-ID maps use repeated ID boundaries,
NOT a known fixed status length. This stricter audit locates the FIRST
repeated ID in a bounded span and verifies the 40-byte image header/pixels
via threeirobotix_frame_reference. No complete-map claim is made.

This deliberately recognizes only the first two blocks and verifies the
image's byte-exact computed end. When other flags are present, remaining
blocks are NOT decoded or considered proof of a complete map. It refuses
ambiguous/mismatched image boundaries. Unknown later blocks are never
scanned heuristically for room data.

Both the entire compressed blob and the extracted image block are SHA-bound.
No private IDs, pixels or coordinates appear in public_summary(). Image
header 'mapId' matching the upload unique ID is observational ONLY, not
identity of the native customer map or stock V8 pointArr coordinates.
No filesystem, network, HA, firmware or robot access exists in this module.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct
import zlib

import threeirobotix_frame_reference as image

MAX_COMPRESSED_BYTES=16*1024*1024
MAX_DECOMPRESSED_BYTES=32*1024*1024
# Valetudo fallback uses 48 status bytes; REGULAR maps use ID repeats.
# Keep the fixture constant as documentation, never as parser authority.
FALLBACK_STATUS_BLOCK_BYTES=48
IMAGE_BLOCK_OFFSET=4+FALLBACK_STATUS_BLOCK_BYTES
MIN_STATUS_BLOCK_BYTES=16
MAX_STATUS_BLOCK_BYTES=4096
MIN_MAP_BYTES=4+MIN_STATUS_BLOCK_BYTES+40+4
REQUIRED_FLAGS=0x0003


class UnqualifiedUpload(ValueError):
    """The saved 3i upload is incomplete, ambiguous or exceeds limits."""


def need(ok,message):
    if not ok:
        raise UnqualifiedUpload(message)


@dataclass(frozen=True,slots=True)
class PrivateUpload:
    compressed_source_sha256:str
    inflated_source_sha256:str
    image_block_sha256:str
    image_frame:image.ImageFrame
    uploaded_unique_map_id:int
    image_header_map_id:int
    map_flags:int
    status_block_span_bytes:int
    image_block_length:int
    decoded_length:int
    # These are OBSERVATIONS within one source, not vendor/native equality.
    image_header_id_equals_upload_unique_id:bool
    additional_blocks_present:bool
    additional_blocks_undecoded:bool=True
    actual_native_map_identity_verified:bool=False
    actual_3i_mrpt_landmarks_verified:bool=False
    stock_v8_rpc_frame_verified:bool=False
    firmware_map_write_authorized:bool=False


def _decompress(compressed:bytes,expected_compressed_sha256:str)->bytes:
    need(type(compressed) is bytes and
         1<=len(compressed)<=MAX_COMPRESSED_BYTES and
         type(expected_compressed_sha256) is str and
         image.SHA256.fullmatch(expected_compressed_sha256) is not None and
         hashlib.sha256(compressed).hexdigest()==expected_compressed_sha256,
         "Unknown/stale compressed 3i map source")
    try:
        stream=zlib.decompressobj()
        decoded=stream.decompress(compressed,MAX_DECOMPRESSED_BYTES+1)
        need(len(decoded)<=MAX_DECOMPRESSED_BYTES and
             stream.eof and
             not stream.unconsumed_tail and
             not stream.unused_data,
             "Incomplete/oversized/trailing compressed 3i stream")
    except zlib.error as exc:
        raise UnqualifiedUpload("Unrecognized 3i zlib stream") from exc
    return decoded


def inspect_decompressed(decoded:bytes,*,expected_inflated_sha256:str,
                         compressed_source_sha256:str)->PrivateUpload:
    """Inspect private bytes, but emit only source-bound private structure."""
    need(type(decoded) is bytes and
         MIN_MAP_BYTES<=len(decoded)<=MAX_DECOMPRESSED_BYTES and
         type(expected_inflated_sha256) is str and
         image.SHA256.fullmatch(expected_inflated_sha256) is not None and
         hashlib.sha256(decoded).hexdigest()==expected_inflated_sha256 and
         type(compressed_source_sha256) is str and
         image.SHA256.fullmatch(compressed_source_sha256) is not None,
         "Unknown/stale 3i inflated stream")
    flags=struct.unpack_from("<H",decoded,0)[0]
    unique_id=struct.unpack_from("<I",decoded,4)[0]
    need(flags&REQUIRED_FLAGS==REQUIRED_FLAGS and unique_id>0,
         "Required stock 3i status/image flags and unique ID missing")
    # Regular map parser locates blocks by repeated unique ID, unlike
    # the 48-byte status offset used only in its temporary-map fallback.
    # Do NOT skip over an earlier repeated ID: upstream would see that
    # as a block start, making a later plausible image ambiguous.
    uid_bytes=decoded[4:8]
    search_limit=min(len(decoded),4+MAX_STATUS_BLOCK_BYTES+4)
    first_image_start=decoded.find(uid_bytes,8,search_limit)
    status_span=first_image_start-4
    need(MIN_STATUS_BLOCK_BYTES<=status_span<=MAX_STATUS_BLOCK_BYTES and
         first_image_start+40<=len(decoded),
         "Missing/unqualified first 3i image block delimiter")
    width,height=struct.unpack_from("<2I",decoded,first_image_start+12)
    need(2<=width<=image.MAX_DIMENSION and
         2<=height<=image.MAX_DIMENSION and
         width*height<=image.MAX_BLOCK_BYTES-40,
         "Unsupported image block size in upload")
    image_length=40+width*height
    end=first_image_start+image_length
    need(end<=len(decoded),"Truncated first 3i image block")
    additional=bool(flags & ~REQUIRED_FLAGS)
    need((additional and end+4<=len(decoded) and
          decoded[end:end+4]==uid_bytes) or
         (not additional and end==len(decoded)),
         "Unmatched uploaded-map flag/block boundary")
    block=decoded[first_image_start:end]
    block_sha=hashlib.sha256(block).hexdigest()
    frame=image.frame_from_image_block(block,expected_block_sha256=block_sha)
    need(frame.width_pixels==width and frame.height_pixels==height,
         "Unexpected image frame width/height")
    return PrivateUpload(
        compressed_source_sha256,expected_inflated_sha256,block_sha,frame,unique_id,
        frame.observed_vendor_map_id,flags,status_span,image_length,len(decoded),
        frame.observed_vendor_map_id==unique_id,additional)


def inspect_zlib(compressed:bytes,*,expected_compressed_sha256:str
                 )->PrivateUpload:
    decoded=_decompress(compressed,expected_compressed_sha256)
    value=inspect_decompressed(
        decoded,
        expected_inflated_sha256=hashlib.sha256(decoded).hexdigest(),
        compressed_source_sha256=expected_compressed_sha256)
    # Nested image SHA and the compressed hash must be separate.
    need(value.image_block_sha256!=value.compressed_source_sha256,
         "Ambiguous uploaded and image source checksums")
    return value


def public_summary(value:PrivateUpload)->dict:
    need(type(value) is PrivateUpload and
         value.firmware_map_write_authorized is False and
         value.stock_v8_rpc_frame_verified is False and
         value.actual_native_map_identity_verified is False and
         value.actual_3i_mrpt_landmarks_verified is False and
         value.additional_blocks_undecoded is True and
         type(value.compressed_source_sha256) is str and
         type(value.inflated_source_sha256) is str and
         type(value.image_block_sha256) is str and
         all(image.SHA256.fullmatch(x) is not None for x in
             (value.compressed_source_sha256,value.inflated_source_sha256,
              value.image_block_sha256)) and
         type(value.map_flags) is int and
         0<=value.map_flags<=0xffff and
         value.map_flags&REQUIRED_FLAGS==REQUIRED_FLAGS and
         type(value.uploaded_unique_map_id) is int and
         0<value.uploaded_unique_map_id<=0xffffffff and
         type(value.image_header_map_id) is int and
         0<value.image_header_map_id<=0xffffffff and
         type(value.image_frame) is image.ImageFrame and
         type(value.image_header_id_equals_upload_unique_id) is bool and
         value.image_header_id_equals_upload_unique_id==
            (value.image_header_map_id==value.uploaded_unique_map_id) and
         value.image_frame.observed_vendor_map_id==value.image_header_map_id and
         value.image_frame.source_image_sha256==value.image_block_sha256 and
         type(value.additional_blocks_present) is bool and
         value.additional_blocks_present==bool(value.map_flags&~REQUIRED_FLAGS) and
         type(value.status_block_span_bytes) is int and
         MIN_STATUS_BLOCK_BYTES<=value.status_block_span_bytes<=MAX_STATUS_BLOCK_BYTES and
         type(value.image_block_length) is int and
         value.image_block_length==
             40+value.image_frame.width_pixels*value.image_frame.height_pixels and
         type(value.decoded_length) is int and
         value.decoded_length<=MAX_DECOMPRESSED_BYTES and
         (value.decoded_length>=4+value.status_block_span_bytes+
                                    value.image_block_length+4
           if value.additional_blocks_present else
           value.decoded_length==4+value.status_block_span_bytes+
                                    value.image_block_length),
         "Unexpected 3i upload authority or structural inconsistency")
    image._frame(value.image_frame,value.image_block_sha256)
    return {
        "format":"viomi-private-3i-upload-prefix-audit-v1",
        "compressed_stream_and_image_sha_bound":True,
        "required_status_and_image_flags_observed":True,
        "first_3i_image_boundary_consistent":True,
        "status_span_inferred_from_first_repeated_id":True,
        "status_span_is_device_firmware_verified":False,
        "image_header_id_matches_upload_unique_id":
            value.image_header_id_equals_upload_unique_id,
        "additional_blocks_present_but_not_interpreted":
            value.additional_blocks_present,
        "full_uploaded_map_qualified":False,
        "actual_native_map_identity_verified":False,
        "actual_3i_mrpt_landmarks_verified":False,
        "stock_v8_rpc_frame_verified":False,
        "private_upload_ids_bytes_and_geometry_omitted":True,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "files_modified":False,
    }

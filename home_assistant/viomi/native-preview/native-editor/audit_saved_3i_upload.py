#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""READ-ONLY local file audit for an ALREADY SAVED 3iRobotix zlib map.

The user must supply both the exact absolute path to the SAVED raw zlib
upload and its independently recorded SHA-256. This program never polls a
robot, discovers HA devices, fetches cloud maps or creates any input capture.

Only opens one regular file for reading (no symlinks and bounded at 16 MiB).
It verifies the supplied digest, inflates the single complete zlib stream,
and runs the independent, strictly offline 3i block inventory. If the
SEGMENT_NAMES block exists, it also checks the candidate room name-table
structure and raster topology. No raw image, name, ID, coordinates, source
paths, SHA-256 values or file bytes are printed.

Parsing failures produce a constant refusal with no private exception text.
A successful audit is NOT firmware write authorization or a verified match
against the native MRPT scheme. The payload is NEVER published to a network.
"""
from __future__ import annotations

import sys

# A direct CLI run must not write Python bytecode into the source directory.
# Library imports do not change the embedding process's interpreter settings.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import stat

import threeirobotix_upload_probe as upload
import threeirobotix_upload_inventory as inventory
import threeirobotix_segment_evidence as segments
import threeirobotix_segment_raster as raster
import threeirobotix_segment_topology as topology

FORMAT="viomi-saved-3i-offline-file-audit-v1"
MAX_FILE_BYTES=upload.MAX_COMPRESSED_BYTES


class RefusedAuditStage(ValueError):
    """Fixed public stage label; never retain raw exception data."""

    def __init__(self,stage:str):
        if stage not in ("compressed_stream","threei_block_index",
                         "segment_evidence","segment_raster","segment_topology"):
            raise ValueError("Invalid public audit stage")
        self.stage=stage
        super().__init__("Offline map evidence refused")


def _read_pinned_regular_file(filename:str,expected_sha256:str)->bytes:
    """Open one explicit local regular file, without following a final symlink."""
    if type(filename) is not str or not filename.startswith("/") or (
            type(expected_sha256) is not str or
            upload.image.SHA256.fullmatch(expected_sha256) is None):
        raise ValueError("Unqualified local file selection")
    # O_NONBLOCK prevents waiting forever on an unexpected FIFO/device
    # before the fstat regular-file check. It has no effect on regular files.
    flags=os.O_RDONLY | getattr(os,"O_CLOEXEC",0) | os.O_NONBLOCK
    # Linux/HA uses O_NOFOLLOW. Reject unsafe platforms rather than silently
    # ignoring the no-symlink requirement.
    if not hasattr(os,"O_NOFOLLOW"):
        raise ValueError("No safe local no-follow open is available")
    flags |= os.O_NOFOLLOW
    descriptor=os.open(filename,flags)
    try:
        info=os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or not (
                1<=info.st_size<=MAX_FILE_BYTES):
            raise ValueError("Unsupported local binary file")
        with os.fdopen(os.dup(descriptor),"rb") as handle:
            payload=handle.read(info.st_size+1)
        if len(payload)!=info.st_size or (
                hashlib.sha256(payload).hexdigest()!=expected_sha256):
            raise ValueError("Saved source changed or did not match SHA")
        # Reject modifications during the read (e.g. concurrent truncation).
        after=os.fstat(descriptor)
        if (after.st_ino!=info.st_ino or after.st_dev!=info.st_dev or
                after.st_size!=info.st_size or
                after.st_mtime_ns!=info.st_mtime_ns):
            raise ValueError("Local file changed during audit")
        return payload
    finally:
        os.close(descriptor)


def summarize_saved_zlib(compressed:bytes,expected_sha256:str)->dict:
    """All parsing is in memory; return privacy-safe descriptive metadata."""
    try:
        inflated=upload._decompress(compressed,expected_sha256)
    except Exception:
        raise RefusedAuditStage("compressed_stream") from None
    inflated_sha=hashlib.sha256(inflated).hexdigest()
    try:
        parsed=inventory.inventory(
            inflated,expected_inflated_sha256=inflated_sha,
            compressed_source_sha256=expected_sha256)
        basic=inventory.public_summary(parsed)
    except Exception:
        raise RefusedAuditStage("threei_block_index") from None
    result={
        "format":FORMAT,
        "mode":"offline_source_file_only",
        "source_sha256_supplied_and_verified":True,
        "threei_index":{
            "declared_block_count":basic["declared_block_count"],
            "repeated_ids_correspond_to_declared_flags":True,
            "image_block_sha_matches_prefix":True,
            "path_header_length_checked_if_present":True,
            "other_blocks_remain_uninterpreted":True,
        },
        "segment_table_present":False,
        "segment_raster_audited":False,
        "authentic_device_capture_provenance_verified":False,
        "same_native_mrpt_map_verified":False,
        "stock_v8_arrange_room_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
        "filesystem_writes":0,
        "private_source_paths_hashes_ids_names_and_geometry_omitted":True,
    }
    if any(b.block_type=="SEGMENT_NAMES" for b in parsed.candidate_blocks):
        try:
            room=segments.inspect(inflated,parsed)
            seg=segments.public_summary(room)
        except Exception:
            raise RefusedAuditStage("segment_evidence") from None
        try:
            private_topology=topology.inspect(inflated,parsed)
            raster_summary=raster.public_summary(private_topology.raster_evidence)
        except segments.UnqualifiedSegments:
            raise RefusedAuditStage("segment_evidence") from None
        except raster.UnqualifiedRaster:
            raise RefusedAuditStage("segment_raster") from None
        except Exception:
            raise RefusedAuditStage("segment_topology") from None
        try:
            topo=topology.public_summary(private_topology)
        except Exception:
            raise RefusedAuditStage("segment_topology") from None
        result["segment_table_present"]=True
        result["segment_raster_audited"]=True
        result["segments"]={
            "candidate_segment_count":seg["candidate_segment_count"],
            "layout_profile":seg["layout_profile"],
            "map_name_record_count":seg["map_name_record_count"],
            "candidate_raster_component_count":
                topo["candidate_connected_component_count"],
            "fragmented_candidate_segment_count":
                topo["fragmented_candidate_segment_count"],
            "raster_segment_count":
                raster_summary["raster_segment_count"],
            "raster_segments_with_name_record_count":
                raster_summary["raster_segments_with_name_record_count"],
            "raster_segments_without_name_record_count":
                raster_summary["raster_segments_without_name_record_count"],
            "name_records_without_raster_pixels_count":
                raster_summary["name_records_without_raster_pixels_count"],
        }
    return result


def main(args=None)->int:
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input",required=True,
                     help="absolute local path to existing raw 3i zlib map")
    cli.add_argument("--sha256",required=True,
                     help="independently recorded SHA-256 of that exact file")
    options=cli.parse_args(args)
    stage="local_file"
    try:
        payload=_read_pinned_regular_file(options.input,options.sha256)
        report=summarize_saved_zlib(payload,options.sha256)
    except Exception as error:
        # Only a fixed, non-private stage label is exposed. Source path,
        # parser exception messages, IDs, SHA values and bytes are omitted.
        phase=(error.stage if type(error) is RefusedAuditStage else stage)
        report={
            "format":FORMAT,
            "status":"source_refused",
            "refusal_phase":phase,
            "firmware_map_write_authorized":False,
            "robot_commands":0,
            "filesystem_writes":0,
            "private_source_details_omitted":True,
        }
        sys.stdout.write(json.dumps(report,sort_keys=True)+"\n")
        return 2
    sys.stdout.write(json.dumps(report,sort_keys=True)+"\n")
    return 0


if __name__=="__main__":
    raise SystemExit(main())

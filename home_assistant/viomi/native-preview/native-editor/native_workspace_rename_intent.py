#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate a private GUI room-name intent against independently pinned sources.

The trusted caller MUST obtain the expected workspace PNG SHA from an
independent, exact regeneration of the reviewed native workspace exporter,
NOT from the intent or an uploaded PNG. The expected archive SHA likewise
comes from trusted capture provenance. No device, filesystem or network I/O.
The v1 exporter labels rooms by ascending native room ID (_prepare_native).
This module independently rechecks the native catalogue and room/area
correspondence before mapping the ordinal. Only a hypothetical MRPT delta
is evaluated; no native bytes, private names, IDs or hashes are returned.
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import zlib

import customer_map_codec as customers
import native_map_catalogue as catalogue
import native_rename_guard as guard
import native_rename_preflight as archives
import native_room_name_preview as preview
import native_room_binding as binding
import native_scheme_container as schemes

FORMAT="viomi-private-native-rename-intent-v1"
WORKSPACE="viomi-private-native-workspace-v1"
SHA=re.compile(r"[a-f0-9]{64}\Z")
MAX_PNG=8*1024*1024
MAX_INTENT=4096
MAX_PIXELS=2_000_000
KEYS={"format","archive_label","archive_sha256","source_fingerprints",
      "workspace_png_sha256","pixels_sha256","room_count","room_ordinal",
      "requested_name","update_exact_plan_name_mirrors","preview_only",
      "native_delta_verified","navigation_authorized","firmware_map_write_authorized"}
META_KEYS={"format","archive_label","archive_sha256","source_fingerprints",
           "width","height","room_count","pixels_sha256","preview_only",
           "navigation_authorized","firmware_map_write_authorized"}


def need(ok):
    if not ok:
        raise ValueError("Unqualified native workspace rename intent")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def valid_sha(v):
    return type(v) is str and SHA.fullmatch(v) is not None


def _unique(items):
    result={}
    for k,v in items:
        need(k not in result)
        result[k]=v
    return result


def _json(raw):
    return json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,
                      parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))


def _base(value,keys,kind):
    need(type(value) is dict and set(value)==keys and value["format"]==kind and
         value["archive_label"] in ("parter","pietro") and
         valid_sha(value["archive_sha256"]) and valid_sha(value["pixels_sha256"]) and
         type(value["source_fingerprints"]) is list and
         len(value["source_fingerprints"])==3 and
         all(valid_sha(x) for x in value["source_fingerprints"]) and
         type(value["room_count"]) is int and 1<=value["room_count"]<=64 and
         value["preview_only"] is True and value["navigation_authorized"] is False and
         value["firmware_map_write_authorized"] is False)


def parse_intent(raw):
    need(type(raw) is bytes and 0<len(raw)<=MAX_INTENT)
    v=_json(raw)
    _base(v,KEYS,FORMAT)
    need(valid_sha(v["workspace_png_sha256"]) and
         type(v["room_ordinal"]) is int and 1<=v["room_ordinal"]<=v["room_count"] and
         type(v["update_exact_plan_name_mirrors"]) is bool and
         v["native_delta_verified"] is False)
    guard.name_bytes(v["requested_name"])
    return v


def workspace_metadata(raw,*,expected_sha):
    need(type(raw) is bytes and 60<=len(raw)<=MAX_PNG and valid_sha(expected_sha) and
         sha(raw)==expected_sha and raw[:8]==b"\x89PNG\r\n\x1a\n")
    # The reviewed exporter produces exactly four chunks in this order.
    pos=8
    chunks={}
    for tag in (b"IHDR",b"tEXt",b"IDAT",b"IEND"):
        need(pos+12<=len(raw))
        size=struct.unpack_from(">I",raw,pos)[0]
        end=pos+12+size
        need(end<=len(raw) and raw[pos+4:pos+8]==tag)
        data=raw[pos+8:pos+8+size]
        need(zlib.crc32(tag+data)==struct.unpack_from(">I",raw,pos+8+size)[0])
        chunks[tag]=data
        pos=end
    need(pos==len(raw) and len(chunks[b"IHDR"])==13 and not chunks[b"IEND"])
    w,h,depth,color,compression,filtering,interlace=struct.unpack(">IIBBBBB",chunks[b"IHDR"])
    need(2<=w<=2048 and 2<=h<=2048 and w*h<=MAX_PIXELS and
         (depth,color,compression,filtering,interlace)==(8,2,0,0,0))
    data=chunks[b"tEXt"]
    prefix=b"ViomiWorkspace\0"
    need(0<len(data)<=1024 and data.startswith(prefix) and data.isascii())
    meta=_json(data[len(prefix):])
    _base(meta,META_KEYS,WORKSPACE)
    need(type(meta["width"]) is int and type(meta["height"]) is int and
         (meta["width"],meta["height"])==(w,h))
    # Bound zlib output before inspecting RGB. Reject trailing streams.
    stream=zlib.decompressobj()
    length=h*(1+3*w)
    raw_pixels=stream.decompress(chunks[b"IDAT"],length+1)
    need(len(raw_pixels)==length and stream.eof and
         not stream.unconsumed_tail and not stream.unused_data)
    pixels=bytearray()
    count=meta["room_count"]
    mid=[0]*(count+1);strong=[0]*(count+1)
    for y in range(h):
        start=y*(1+3*w)
        need(raw_pixels[start]==0)
        row=raw_pixels[start+1:start+1+3*w]
        pixels.extend(row)
        for m,s,b in struct.iter_unpack("BBB",row):
            need(m<=count and s<=count and b<=4 and
                 (not s or (s==m and b==2)) and (not m or b in (2,4)))
            mid[m]+=1;strong[s]+=1
    need(sha(pixels)==meta["pixels_sha256"] and w*h-mid[0]<=500_000 and
         all(0<s<=m and 10*s>=9*m for m,s in zip(mid[1:],strong[1:])))
    return meta


def _resolve(intent_raw,archive_raw,workspace_png,mrpt,*,archive_label,
             expected_archive_sha256,expected_workspace_sha256):
    """Private immutable-source resolution shared by offline callers."""
    intent=parse_intent(intent_raw)
    need(archive_label in ("parter","pietro") and valid_sha(expected_archive_sha256) and
         valid_sha(expected_workspace_sha256) and
         type(archive_raw) is bytes and 0<len(archive_raw)<=archives.MAX_ARCHIVE and
         sha(archive_raw)==expected_archive_sha256==intent["archive_sha256"] and
         intent["archive_label"]==archive_label and
         intent["workspace_png_sha256"]==expected_workspace_sha256)
    meta=workspace_metadata(workspace_png,expected_sha=expected_workspace_sha256)
    need(all(intent[k]==meta[k] for k in ("archive_label","archive_sha256",
             "source_fingerprints","pixels_sha256","room_count")))
    files=archives.archive_files(archive_raw)
    obj=customers.verified_roundtrip(files[catalogue.NAME])
    need(len(obj.maps)==1 and obj.current==obj.maps[0] and obj.current.map_id>0)
    plan=obj.current
    key="log/scheme_data.info"+str(plan.map_id)
    need(key in files and catalogue.SLAM in files)
    fingerprints=[sha(files[k]) for k in (catalogue.SLAM,catalogue.NAME,key)]
    need(fingerprints==meta["source_fingerprints"])
    qualification=catalogue.decoded_catalogue(files,mrpt)
    rows=qualification["maps"]
    need(len(rows)==1 and rows[0]["status"]=="qualified_read_only" and
         rows[0]["map_id"]==plan.map_id)
    scheme=schemes.verified_roundtrip(files[key],mrpt)
    evidence=binding.match(plan,scheme,mrpt)
    ordered=tuple(sorted(r.room_id for r in evidence.records))
    # Mirror the reviewed workspace exporter's ascending native ID order;
    # neither catalogue order nor area index is used as the label.
    need(len(ordered)==len(set(ordered))==len(plan.rooms)==intent["room_count"] and
         ordered==tuple(sorted(r.field_4 for r in plan.rooms)) and
         evidence.cleaning_plan_rooms_reference_known_ids)
    rid=ordered[intent["room_ordinal"]-1]
    return files,dict(target_map_id=plan.map_id,room_id=rid,
        expected_source_identity=rows[0]["source_identity_sha256"],
        requested_name=intent["requested_name"],
        update_exact_plan_name_mirrors=intent["update_exact_plan_name_mirrors"])


def validate(intent_raw,archive_raw,workspace_png,mrpt,*,archive_label,
             expected_archive_sha256,expected_workspace_sha256):
    files,args=_resolve(intent_raw,archive_raw,workspace_png,mrpt,
        archive_label=archive_label,expected_archive_sha256=expected_archive_sha256,
        expected_workspace_sha256=expected_workspace_sha256)
    result=preview.preview(files,mrpt,**args)
    need(result["only_target_room_name_changed"] is True and
         result["all_non_name_room_fields_preserved"] is True and
         result["firmware_map_write_authorized"] is False and
         result["navigation_authorized"] is False)
    return {**result,"format":"viomi-native-workspace-rename-validation-v1",
            "source_bound_ordinal_resolved":True,
            "trusted_source_pins_matched":True,
            "hypothetical_native_delta_verified":True,
            "private_inputs_exported":False}

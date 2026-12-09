#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only fragmentation diagnosis for historically matched room masks.

Do not remove, fill, bridge or relabel disconnected cloud pixels. The
existing split preview still refuses disconnected source segments.
Only aggregate component and overlap counts leave this module.
"""
from __future__ import annotations

import sys
if __name__=="__main__":
    sys.dont_write_bytecode=True
from collections import Counter, deque
import re
import native_3i_dual_split_preview as preview
import native_3i_geometry_match as geometry

MAX_COMPONENTS=8192
TINY_CELLS=4 # Descriptive histogram bin, not a deletion threshold.

# Same archive bounds and member allowlist as the reviewed
# diagnose_unfinished reader. Keep this dedicated, in-memory reader
# independent of the larger floor-diagnostic module.
MAX_ARCHIVE=10*1024*1024
MAX_MEMBER=4*1024*1024
MAX_TOTAL=18*1024*1024
MAX_FILES=32
NATIVE_FILE=re.compile(
    r"(?:mnt/UDISK/log/(?:carto_slam\.data|unfinished_carto_slam\.data|"
    r"resume_data\.info|unfinished_data\.info|customer_map_list_path\.plan|"
    r"scheme_data\.info[1-9][0-9]{0,9})|mnt/UDISK/config/memory_map_specail\.ini)\Z")
SCHEME_FILE=re.compile(r"mnt/UDISK/log/scheme_data\.info[1-9][0-9]{0,9}\Z")
MANIFEST_NAME=re.compile(r"(?:[a-zA-Z0-9_.-]+/){0,6}[a-zA-Z0-9_.-]*manifest\.json\Z")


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


OCCUPANCY_KEYS=("free_gt32","free_17_to32","free_1_to16","zero",
                "occupied_minus1_to16","occupied_minus17_to32","occupied_lt_minus32")


def _signed_category(value):
    preview.need(type(value) is int and 0<=value<=255)
    signed=value if value<128 else value-256
    if signed>32: return OCCUPANCY_KEYS[0]
    if signed>16: return OCCUPANCY_KEYS[1]
    if signed>0: return OCCUPANCY_KEYS[2]
    if signed==0: return OCCUPANCY_KEYS[3]
    if signed>=-16: return OCCUPANCY_KEYS[4]
    if signed>=-32: return OCCUPANCY_KEYS[5]
    return OCCUPANCY_KEYS[6]


def inspect_prepared(pair,*,native_archive=None):
    """Internal diagnostic on the freshly recomputed source-bound pair."""
    if native_archive is not None:
        preview.need(type(native_archive) is preview._NativeArchive and
                     native_archive.fingerprints==pair.fingerprints[1:] and
                     native_archive.native_ids==pair.native_ids and
                     native_archive.masks==pair.native_masks and
                     (native_archive.width,native_archive.height)==(pair.width,pair.height) and
                     len(native_archive.cells)==len(native_archive.blocked)==pair.width*pair.height and
                     set(native_archive.blocked)<={0,1})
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
    unassigned_occupancy=Counter()
    boundary_cells=0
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
                classification=_classify(pair,point,label)
                overlap[classification]+=1
                if native_archive is not None and classification=="unassigned_native_cells":
                    x,y=point
                    i=y*pair.width+x
                    unassigned_occupancy[_signed_category(native_archive.cells[i])]+=1
                    boundary_cells+=native_archive.blocked[i]
    total=count["secondary_cells"]
    preview.need(total==sum(overlap.values()))
    unassigned=overlap["unassigned_native_cells"]
    if native_archive is not None:
        preview.need(sum(unassigned_occupancy.values())==unassigned and
                     0<=boundary_cells<=unassigned)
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
        "native_occupancy_breakdown_available":native_archive is not None,
        "unassigned_secondary_signed_occupancy_fractions":{
            key:round(unassigned_occupancy[key]/unassigned,6)
                if native_archive is not None and unassigned else None
            for key in OCCUPANCY_KEYS},
        "unassigned_secondary_on_packed_boundary_fraction":
            round(boundary_cells/unassigned,6)
                if native_archive is not None and unassigned else None,
        "boundary_fraction_is_independent_of_occupancy_bins":True,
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
    pair=preview._prepare(compressed,finished,catalog,scheme,mrpt,
                          expected_source_sha256)
    native=preview._prepare_native(finished,catalog,scheme,mrpt,
                                   expected_source_sha256[1:])
    return inspect_prepared(pair,native_archive=native)


def native_demo(archive):
    """Bounded sample lines, not user edit intents. No cloud source needed."""
    attempts=0
    successes=[]
    reasons=Counter()
    for rid in archive.native_ids:
        label=archive.native_ids.index(rid)+1
        points={(i%archive.width,i//archive.width)
                for i,v in enumerate(archive.masks[0]) if v==label}
        preview.need(bool(points))
        seen=set()
        found=False
        for axis in (0,1):
            lo=min(p[axis] for p in points)
            hi=max(p[axis] for p in points)
            for fraction in (.5,.333,.667,.4,.6):
                position=round(lo+(hi-lo)*fraction)
                if (axis,position) in seen:
                    continue
                seen.add((axis,position))
                cross=[p[1-axis] for p in points if p[axis]==position]
                if not cross:
                    continue
                ends=(min(cross)-1,max(cross)+1)
                a,b=((position,ends[0]),(position,ends[1])) if axis==0 else ((ends[0],position),(ends[1],position))
                attempts+=1
                try:
                    value=preview._native_preview(archive,rid,a,b)
                    summary=preview.native_public_summary(value)
                    successes.append(summary["minimum_child_stability"])
                    found=True
                    break
                except ValueError as exc:
                    reasons[preview.public_refusal(exc)["reason"]]+=1
            if found:
                break
    return {"candidate_native_rooms":len(archive.native_ids),
            "rooms_with_native_only_preview":len(successes),
            "attempted_sample_lines":attempts,"refusals":dict(reasons),
            "lowest_successful_child_stability":min(successes) if successes else None,
            "sample_lines_not_user_edit_intents":True,
            "cloud_source_required":False,"dual_source_split_verified":False,
            "firmware_map_write_authorized":False,"navigation_authorized":False,
            "robot_commands":0,"filesystem_writes":0}

# Direct owner-run CLI, allowing the reviewed ten-dependency bridge limit.
# All private paths and SHA values are supplied at runtime, never in source.
def _read_pinned(path,digest,limit):
    import os
    import stat
    preview.need(type(path) is str and path.startswith("/") and
                 type(digest) is str and
                 preview.upload.image.SHA256.fullmatch(digest))
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|getattr(os,"O_CLOEXEC",0))
    try:
        before=os.fstat(fd)
        preview.need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and
                     0<before.st_size<=limit)
        with os.fdopen(os.dup(fd),"rb") as stream:
            raw=stream.read(before.st_size+1)
        after=os.fstat(fd)
        preview.need(len(raw)==before.st_size and geometry.sha(raw)==digest)
        preview.need((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)==
                     (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns))
        return raw
    finally:
        os.close(fd)


def _unique_pairs(items):
    result={}
    for key,value in items:
        preview.need(key not in result)
        result[key]=value
    return result


def _member_payload(z,info):
    import stat
    import zipfile
    preview.need(0<=info.file_size<=MAX_MEMBER and
                 info.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) and
                 not info.is_dir() and not info.flag_bits&1 and
                 stat.S_IFMT(info.external_attr>>16) in (0,stat.S_IFREG))
    with z.open(info) as handle:
        raw=handle.read(MAX_MEMBER+1)
    preview.need(len(raw)==info.file_size)
    return raw


def _native_zip(raw):
    """Bounded, manifest-verified in-memory ZIP; never extract to disk."""
    import io
    import json
    import zipfile
    preview.need(type(raw) is bytes and 0<len(raw)<=MAX_ARCHIVE)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        names=[i.filename for i in infos]
        preview.need(len(names)==len(set(names)) and len(names)<=MAX_FILES+1)
        manifests=[n for n in names if n.endswith("manifest.json")]
        preview.need(len(manifests)==1 and
                     MANIFEST_NAME.fullmatch(manifests[0]) and
                     all(part not in (".","..") for part in manifests[0].split("/")))
        name=manifests[0]
        manifest=json.loads(_member_payload(z,z.getinfo(name)),
                            object_pairs_hook=_unique_pairs,
                            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        preview.need(type(manifest) is dict and
                     manifest.get("format")=="viomi-native-readonly-evidence-v1" and
                     manifest.get("matching_read_passes")==2 and
                     manifest.get("remote_write_requested") is False)
        files={}
        total=0
        for info in infos:
            if info.filename==name:
                continue
            preview.need(info.filename.startswith("raw/") and
                         NATIVE_FILE.fullmatch(info.filename[4:]))
            total+=info.file_size
            preview.need(total<=MAX_TOTAL)
            files[info.filename[4:]]=_member_payload(z,info)
        expected=manifest.get("files")
        preview.need(type(expected) is dict and set(expected)==set(files))
        for key,payload in files.items():
            entry=expected[key]
            preview.need(type(entry) is dict and entry.get("bytes")==len(payload)
                         and entry.get("sha256")==geometry.sha(payload))
    return files,expected


def _native_reference(raw,mrpt):
    log="mnt/UDISK/log/"
    files,expected=_native_zip(raw)
    schemes=sorted(name for name in files if SCHEME_FILE.fullmatch(name))
    preview.need(len(schemes)==1 and log+"resume_data.info" in files)
    catalog=files[log+"customer_map_list_path.plan"]
    listing=mrpt.map_list(catalog)
    mid=listing["current"]["map_id"]
    preview.need(type(mid) is int and mid>0 and listing["map_ids"]==[mid] and
                 not listing["warnings"] and listing["current"]==listing["maps"][0] and
                 schemes[0]==log+"scheme_data.info"+str(mid))
    keys=(log+"carto_slam.data",log+"customer_map_list_path.plan",schemes[0])
    return mid,tuple(files[k] for k in keys),tuple(expected[k]["sha256"] for k in keys)


def main(args):
    import json
    import re
    import native_mrpt as mrpt
    result={"format":"viomi-historical-fragment-audit-v1","robot_commands":0,
            "ssh_connections":0,"map_files_modified":False,"ha_config_writes":0,
            "physical_floor_confirmed":False,"navigation_authorized":False,
            "firmware_map_write_authorized":False,"private_geometry_exported":False}
    try:
        # Fixed positional triples: 2 dated cloud sources, then 2 archive
        # labels. Never echo user-provided filenames or exception text.
        preview.need(len(args)==12)
        clouds=[args[0:3],args[3:6]]
        natives=[args[6:9],args[9:12]]
        preview.need(all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",r[0])
                         for r in clouds) and len({r[0] for r in clouds})==2 and
                     {r[0] for r in natives}=={"parter","pietro"})
        native={}
        seen=set()
        for floor,path,digest in natives:
            ident,files,hashes=_native_reference(
                _read_pinned(path,digest,MAX_ARCHIVE),mrpt)
            preview.need(ident not in seen)
            seen.add(ident)
            native[floor]=(files,hashes)
        native_only=[]
        for floor,(files,hashes) in native.items():
            try:
                prepared=preview._prepare_native(*files,mrpt,hashes)
                native_only.append({"archive_label":floor,"status":"compared",
                                    **native_demo(prepared)})
            except (ValueError,TypeError,KeyError,IndexError):
                native_only.append({"archive_label":floor,"status":"unqualified_native_source"})
        rows=[]
        for date,path,digest in clouds:
            raw=_read_pinned(path,digest,preview.upload.MAX_COMPRESSED_BYTES)
            comparisons=[]
            for floor,(files,hashes) in native.items():
                try:
                    summary=audit(raw,*files,mrpt,expected_source_sha256=(digest,*hashes))
                    comparisons.append({"archive_label":floor,"status":"compared",**summary})
                except (ValueError,TypeError,KeyError,IndexError):
                    comparisons.append({"archive_label":floor,"status":"unqualified_preview_pair"})
            rows.append({"export_date":date,"comparisons":comparisons})
        result["comparisons"]=rows
        result["native_only_demonstrations"]=native_only
        result["status"]="completed"
        status=0
    except Exception:
        result["status"]="input_or_reference_refused"
        status=2
    print(json.dumps(result,sort_keys=True,allow_nan=False))
    return status


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1:]))

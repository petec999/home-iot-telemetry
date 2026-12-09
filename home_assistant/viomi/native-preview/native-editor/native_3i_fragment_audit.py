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


def _native_reference(raw,mrpt):
    import io
    import json
    import stat
    import zipfile
    import diagnose_unfinished as archive
    log="mnt/UDISK/log/"
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        names=[i.filename for i in infos]
        preview.need(len(names)==len(set(names)) and len(names)<=archive.MAX_FILES+1)
        manifests=[n for n in names if n.endswith("manifest.json")]
        preview.need(len(manifests)==1)
        name=manifests[0]
        preview.need(not z.getinfo(name).is_dir())
        manifest=json.loads(archive.member_payload(z,z.getinfo(name)),
                            object_pairs_hook=archive.no_duplicate_pairs,
                            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        preview.need(manifest.get("format")=="viomi-native-readonly-evidence-v1" and
                     manifest.get("matching_read_passes")==2 and
                     manifest.get("remote_write_requested") is False)
        files={}
        total=0
        for info in infos:
            if info.filename==name:
                continue
            preview.need(info.filename.startswith("raw/") and
                         archive.FILE.fullmatch(info.filename[4:]) and
                         not info.is_dir() and not info.flag_bits&1 and
                         stat.S_IFMT(info.external_attr>>16) in (0,stat.S_IFREG))
            total+=info.file_size
            preview.need(total<=archive.MAX_TOTAL)
            files[info.filename[4:]]=archive.member_payload(z,info)
        expected=manifest.get("files")
        preview.need(type(expected) is dict and set(expected)==set(files))
        for key,payload in files.items():
            entry=expected[key]
            preview.need(type(entry) is dict and entry.get("bytes")==len(payload)
                         and entry.get("sha256")==geometry.sha(payload))
    schemes=archive.catalogue(files)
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
    import diagnose_unfinished as archive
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
                _read_pinned(path,digest,archive.MAX_ARCHIVE),mrpt)
            preview.need(ident not in seen)
            seen.add(ident)
            native[floor]=(files,hashes)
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
        result["status"]="completed"
        status=0
    except Exception:
        result["status"]="input_or_reference_refused"
        status=2
    print(json.dumps(result,sort_keys=True,allow_nan=False))
    return status


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1:]))

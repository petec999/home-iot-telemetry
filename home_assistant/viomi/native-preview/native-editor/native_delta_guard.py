#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""OFFLINE, IN-MEMORY structural diff gate for a single proposed room split.

Not a native room split algorithm and NEVER a device write/restore API.
Checks candidate bytes against verified immutable original native snapshots.
No "write-ready" status is ever returned: unknown firmware/new-room semantics,
doors and cleaning-plan migration remain unresolved.

Works by native map identity/ID, not by "parter"/"pietro", K11 or fixed maps.
An edited customer catalogue necessarily changes its full-source SHA; the
unchanged per-map scheme/grid and other map entries are compared separately.
"""
from __future__ import annotations

from collections import Counter
import struct
from typing import Mapping

import customer_map_codec as customers
import native_area_codec as areas
import native_room_binding as binding
import native_scheme_container as schemes
import native_map_catalogue as catalogue


class UnsafeDelta(ValueError):
    """This candidate cannot be accepted even for an offline preview."""


def need(ok,why):
    if not ok:
        raise UnsafeDelta(why)


def packed_records(raw:bytes):
    need(type(raw) is bytes and len(raw)%5==0,
         "Invalid 5-byte native cell records")
    return Counter(raw[i:i+5] for i in range(0,len(raw),5))


def _map_pair(obj,mid):
    candidates=[x for x in obj.maps if x.map_id==mid]
    need(len(candidates)==1 and obj.current.map_id in
         [x.map_id for x in obj.maps],"Invalid native map selection")
    return candidates[0]


def _area_by_id(scheme):
    result={}
    for area in scheme.native_areas:
        index,rid=struct.unpack("<2I",area.two_fields_raw)
        need(rid not in result,"Duplicate native area room ID")
        result[rid]=area
    return result


def _room_by_id(plan):
    result={}
    for room in plan.rooms:
        rid=room.field_4
        need(rid not in result,"Duplicate native customer room ID")
        result[rid]=room
    return result


def evaluate(original:Mapping[str,bytes],
             proposed:Mapping[str,bytes],
             target_map_id:int,
             source_room_id:int,
             mrpt)->dict:
    """Validate a *supplied* candidate split; never fabricate its native bytes.

    Enforces:
    - same native device map IDs, active map ID, files and non-target plans;
    - only customer catalogue and target scheme may change;
    - target-only +1 room and +1 CAreaGeneration record, unique IDs;
    - native grid/other maps/pose traces/restrictions unchanged;
    - all non-target rooms/areas unchanged, and source+new packed records
      conserve the original source's records as a multiset;
    - candidate binds all room IDs/anchors/boundary cells on its native grid.

    This is NECESSARY but NOT SUFFICIENT for safe firmware mapping.
    """
    need(type(target_map_id) is int and 0<target_map_id<=0xffffffff and
         type(source_room_id) is int and 0<=source_room_id<=255,
         "Invalid target native room or map")
    first=catalogue.select(original)
    second=catalogue.select(proposed)
    need(set(first)==set(second),"Proposed map set changes files")
    target_path="log/scheme_data.info"+str(target_map_id)
    need(target_path in first and target_path in second,
         "Target native scheme missing")
    allowed={catalogue.NAME,target_path}
    changed={name for name in first if first[name]!=second[name]}
    need(changed==allowed,
         "Candidate changed unexpected native files or did not change target scheme and catalogue")

    oldcat=customers.verified_roundtrip(first[catalogue.NAME])
    newcat=customers.verified_roundtrip(second[catalogue.NAME])
    need(oldcat.flag_4==newcat.flag_4 and
         oldcat.current.map_id==newcat.current.map_id and
         len(oldcat.maps)==len(newcat.maps) and
         [x.map_id for x in oldcat.maps]==[x.map_id for x in newcat.maps] and
         len(set(x.map_id for x in oldcat.maps))==len(oldcat.maps),
         "Native map identities or current map changed")
    oldmap=_map_pair(oldcat,target_map_id)
    newmap=_map_pair(newcat,target_map_id)

    # This candidate must modify exactly one *map*, not a second map's rooms.
    for a,b in zip(oldcat.maps,newcat.maps):
        if a.map_id!=target_map_id:
            need(a==b,"Other native map's customer plan changed")
    if target_map_id==oldcat.current.map_id:
        need(newcat.current==newmap and oldcat.current==oldmap,
             "Active customer map was not synchronously updated")
    else:
        need(newcat.current==oldcat.current,
             "Inactive edit changed the currently active map plan")

    need(oldmap.field_4==newmap.field_4 and
         oldmap.name_bytes==newmap.name_bytes and
         oldmap.field_28==newmap.field_28 and
         oldmap.field_30==newmap.field_30 and
         oldmap.current_plan_id==newmap.current_plan_id and
         oldmap.plans==newmap.plans,
         "Unexpected customer-plan fields changed or cleaning plans altered")
    need(len(newmap.rooms)==len(oldmap.rooms)+1,
         "Split must add exactly one new native room record")

    oldroom=_room_by_id(oldmap)
    newroom=_room_by_id(newmap)
    need(source_room_id in oldroom and source_room_id in newroom and
         set(oldroom).issubset(newroom) and
         len(set(newroom)-set(oldroom))==1,
         "Native room identity collision or missing old room")
    created=next(iter(set(newroom)-set(oldroom)))
    need(all(oldroom[rid]==newroom[rid] for rid in oldroom if rid!=source_room_id),
         "Unrelated room fields changed")

    oldscheme=schemes.verified_roundtrip(first[target_path],mrpt)
    newscheme=schemes.verified_roundtrip(second[target_path],mrpt)
    need(len(newscheme.native_areas)==len(oldscheme.native_areas)+1,
         "Split must add exactly one native area record")
    for field in ("fields_raw","grid_raw","first_pose","second_pose",
                  "path_poses","native_walls","native_doors","extra_poses"):
        need(getattr(oldscheme,field)==getattr(newscheme,field),
             "Candidate changed native grid, pose history, doors or restrictions")
    before=binding.match(oldmap,oldscheme,mrpt)
    after=binding.match(newmap,newscheme,mrpt)
    need(before.native_room_count+1==after.native_room_count and
         before.native_area_count+1==after.native_area_count,
         "Native room/area correspondence changed unexpectedly")

    oldareas=_area_by_id(oldscheme)
    newareas=_area_by_id(newscheme)
    need(source_room_id in oldareas and source_room_id in newareas and
         set(oldareas).issubset(newareas) and
         set(newareas)-set(oldareas)=={created},
         "Native source and newly created area do not correspond to rooms")
    for rid in oldareas:
        if rid!=source_room_id:
            need(areas.encode(oldareas[rid])==areas.encode(newareas[rid]),
                 "Candidate changed another native room's CAreaGeneration data")
    source_before=oldareas[source_room_id]
    source_after=newareas[source_room_id]
    need(source_before.two_fields_raw==source_after.two_fields_raw and
         source_before.anchor_pose==source_after.anchor_pose and
         source_before.pose_groups[1:]==source_after.pose_groups[1:] and
         source_before.doors==source_after.doors and
         source_before.integer_blocks==source_after.integer_blocks,
         "Unexpected source native room metadata changed")
    # Conservative losslessness gate: candidate cells may be redistributed
    # between old and new area but MUST NOT be erased/duplicated.
    oldpack=packed_records(source_before.packed_cells)
    afterpack=(packed_records(source_after.packed_cells)+
               packed_records(newareas[created].packed_cells))
    need(oldpack==afterpack and
         len(source_after.packed_cells)>0 and
         len(newareas[created].packed_cells)>0,
         "Native packed cell records were added, lost or duplicated")
    need(len(newmap.plans)==len(oldmap.plans),
         "Unqualified cleaning plan rewrite detected")
    # The source area index is unchanged. The new one must be a new valid
    # index (all other original area indices are untouched).
    old_index={rid:struct.unpack("<II",a.two_fields_raw)[0]
               for rid,a in oldareas.items()}
    new_index={rid:struct.unpack("<II",a.two_fields_raw)[0]
               for rid,a in newareas.items()}
    need(all(old_index[rid]==new_index[rid] for rid in oldareas) and
         new_index[created]==len(oldareas),
         "Candidate reordered native area indices or reused an index")

    # Source map qualification flags are checked but never converted into
    # permission to manipulate the hardware.
    pre=catalogue.decoded_catalogue(first,mrpt)
    post=catalogue.decoded_catalogue(second,mrpt)
    get=lambda catalog:next((row for row in catalog["maps"]
                              if row["map_id"]==target_map_id),None)
    need(get(pre) is not None and get(post) is not None and
         get(pre)["status"]=="qualified_read_only" and
         get(post)["status"]=="qualified_read_only",
         "Source or changed map is not qualified for read-only inspection")

    return {
        "format":"viomi-native-split-structural-dryrun-v1",
        "only_one_native_map_modified":True,
        "other_maps_bitwise_unchanged":True,
        "active_map_identity_preserved":True,
        "occupancy_grid_bitwise_unchanged":True,
        "native_walls_and_doors_unchanged":True,
        "unchanged_room_records_identical":True,
        "source_packed_boundary_records_conserved":True,
        "native_room_and_area_counts_incremented_by":1,
        "new_native_room_record_count":len(newmap.rooms),
        "native_binding_revalidated":True,
        "cleaning_plan_semantics_verified":False,
        "native_room_id_creation_semantics_verified":False,
        "firmware_native_room_split_supported":False,
        "firmware_write_authorized":False,
        "navigation_actions_allowed":False,
        "robot_commands":0,
        "filesystem_writes":0,
    }

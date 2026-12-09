#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""READ-ONLY qualification of native room codecs on authentic saved floor ZIPs.

Uses the already verified household /config/viomi-map-manager/floor-control/
archives, never connects to the robot and never modifies a saved map or HA.
The existing independent household reader checks the double-read native ZIP
and floor-control lock. Pinned public native_mrpt.py is checked by exact SHA.

Output is deliberately PRIVACY-REDUCED: no map IDs, geometry, names,
coordinate points, SHA hashes of private maps, credentials or filenames.
No native/device/map write is authorized, even if every test returns PASS.

The script is NOT a native-map editor.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile

import customer_map_codec as customers
import native_area_codec as areas
import native_map_catalogue as catalogues
import native_scheme_container as schemes

NATIVE_PUBLIC_PIN="ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4"
FLOORS=("parter","pietro")
FORMAT="viomi-native-room-codec-archival-audit-v1"


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def pinned_decoder(dirpath):
    code=dirpath/"native_mrpt.py"
    need(code.is_file() and not code.is_symlink() and
         hashlib.sha256(code.read_bytes()).hexdigest()==NATIVE_PUBLIC_PIN,
         "Reference reconstructed grammar changed")
    spec=importlib.util.spec_from_file_location("_pinned_readonly_mrpt",code)
    need(spec is not None and spec.loader is not None,"Cannot open pinned parser")
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def review_bytes(files: dict, decoder, slot: str) -> dict:
    need(slot in FLOORS and isinstance(files,dict),
         "Unknown private archive floor")
    base=files.get("log/customer_map_list_path.plan")
    need(type(base) is bytes and base,"Native map catalogue absent")

    # Entire customer map list is reconstructed, not only a fingerprint.
    record=customers.verified_roundtrip(base)
    catalog=catalogues.decoded_catalogue(files,decoder)

    inspected=0
    scheme_checks=[]
    for row in catalog["maps"]:
        mid=row["map_id"]
        blob=files.get("log/scheme_data.info"+str(mid))
        if blob is None:
            scheme_checks.append(False)
            continue
        need(type(blob) is bytes,"Unrecognized scheme")
        doc=schemes.verified_roundtrip(blob,decoder)
        # Each CAreaGeneration is separately re-encoded by our new writer.
        # The scheme container writer also validates every area's hash.
        need(len(doc.native_areas)==row["observed_native_area_records"],
             "Area record count changed during replay")
        inspected+=1
        scheme_checks.append(True)

    # Report only counts and statuses. Even the native numeric map IDs are
    # not printed; no household geometry is committed to public GitHub.
    return {
        "slot":slot,
        "map_count":len(record.maps),
        "native_room_record_count":sum(len(p.rooms) for p in record.maps),
        "native_area_record_count":sum(
            x["observed_native_area_records"] or 0 for x in catalog["maps"]),
        "customer_list_byte_exact":True,
        "scheme_container_byte_exact":all(scheme_checks) and bool(scheme_checks),
        "qualified_read_only_map_count":sum(
            x["status"]=="qualified_read_only" for x in catalog["maps"]),
        "map_count_with_supported_full_scheme":inspected,
        "all_maps_fully_recognized":bool(catalog["maps"]) and all(
            x["status"]=="qualified_read_only" for x in catalog["maps"]),
        "area_to_native_room_semantics_verified":False,
        "native_room_write_supported":False,
        "robot_commands":0,
        "existing_files_modified":False,
    }


def run(*,floor="both",backend=None,decoder=None):
    need(floor in (*FLOORS,"both"),"Unknown requested floor")
    selected=FLOORS if floor=="both" else (floor,)
    if backend is None:
        import native_room_diagnostics as backend
    result=[]
    if decoder is not None:
        for slot in selected:
            try:
                _,_,files=backend.read_household_floor(slot)
                result.append({"status":"read_only_qualification",**review_bytes(files,decoder,slot)})
            except (ValueError,TypeError,KeyError,AttributeError,OSError) as exc:
                result.append({"slot":slot,"status":"unqualified_snapshot",
                               "reason_type":type(exc).__name__,
                               "native_room_write_supported":False})
    else:
        with tempfile.TemporaryDirectory(prefix="viomi-native-room-codec-audit-") as tmp:
            toolkit=backend.toolkit_path(Path(tmp),None)
            decoder=pinned_decoder(toolkit)
            for slot in selected:
                try:
                    _,_,files=backend.read_household_floor(slot)
                    result.append({"status":"read_only_qualification",**review_bytes(files,decoder,slot)})
                except (ValueError,TypeError,KeyError,AttributeError,OSError) as exc:
                    result.append({"slot":slot,"status":"unqualified_snapshot",
                                   "reason_type":type(exc).__name__,
                                   "native_room_write_supported":False})
    return {
        "format":FORMAT,
        "source":"previously_verified_archival_floor_zip",
        "mode":"read_only",
        "floors":result,
        "all_floors_byte_exact":bool(result) and all(
            row.get("status")=="read_only_qualification" and
            row.get("customer_list_byte_exact") and
            row.get("scheme_container_byte_exact") for row in result),
        "native_room_write_supported":False,
        "robot_accessed":False,
        "robot_commands":0,
        "existing_files_modified":False,
        "no_navigation_authorization":True,
        "private_map_identifiers_reported":False,
        "private_coordinates_reported":False,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--floor",choices=(*FLOORS,"both"),default="both")
    args=parser.parse_args()
    output=run(floor=args.floor)
    print(json.dumps(output,ensure_ascii=False,sort_keys=True,allow_nan=False))
    return 0 if output["all_floors_byte_exact"] else 2


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (ValueError,TypeError,KeyError,AttributeError,OSError) as exc:
        # Never echo exception content: it may contain private filenames,
        # room names, device IDs or other source-derived bytes.
        print(json.dumps({"format":FORMAT,"status":"refused",
                          "reason_type":type(exc).__name__,
                          "robot_accessed":False,
                          "native_room_write_supported":False}))
        raise SystemExit(2)

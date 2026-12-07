#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a guarded Viomi V8 0017 decoder ZIP JSON-roundtrip fix.

The CLI is READ ONLY: produces checksums and test verdicts; does not alter HA,
the robot, maps or the running floor bridge. Installation is a separate step.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

INSTALLED=Path("/config/viomi-map-manager/viomi-native-ssh-capture.py")
EXPECTED_INSTALLED_SHA="7719d3aff7976abda5eb4a8be1a8768ea425c621a65b51fce9ae174c9235b4f9"
OLD_BUNDLE_SHA="dcc42da004e816daea58eb20fdd6a957cc8b6bba6199c6c2a138507a95093581"
TARGET="collect-native-snapshot.py"
OLD=b"    require(analyze(files,checked)==manifest.get('analysis'),'Stored structural analysis differs from current decoder')"
NEW=(b"    recalculated=json.loads(json.dumps(analyze(files,checked),ensure_ascii=False,allow_nan=False))\n"
     b"    require(recalculated==manifest.get('analysis'),'Stored structural analysis differs from current decoder')")
REQUIRED=("Evidence checksum mismatch","Unexpected or inconsistent inventory fields",
          "Evidence files do not match inventory","Stored structural analysis differs from current decoder")
REVIEWED_NAMES=("inspect-viomi-native-snapshot.py","viomi-map-manager.py",
                "collect-native-snapshot.py","runtime-preflight.py",
                "boot-lifecycle-review.py","prepare-native-evidence.py")


def require(ok,why):
    if not ok: raise ValueError(why)


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def assignments(text):
    tree=ast.parse(text)
    result={}
    for node in tree.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            if node.targets[0].id in ("BUNDLE","BUNDLE_SHA256","SOURCE_FILES"):
                result[node.targets[0].id]=ast.literal_eval(node.value)
    require(set(result)=={"BUNDLE","BUNDLE_SHA256","SOURCE_FILES"},
            "Original wrapper bundle declarations not recognized")
    return result


def zip_contents(payload):
    result={}
    with zipfile.ZipFile(io.BytesIO(payload),"r") as z:
        items=z.infolist()
        require(len(items)==len(REVIEWED_NAMES) and
                [i.filename for i in items]==list(REVIEWED_NAMES) and
                len({i.filename for i in items})==len(REVIEWED_NAMES),
                "Unknown embedded collector files")
        for item in items:
            require(not item.is_dir() and not item.flag_bits&1 and
                    0<item.file_size<=128000 and
                    item.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED),
                    "Invalid embedded module")
            result[item.filename]=z.read(item)
    return result


def build(raw,expected_sha=EXPECTED_INSTALLED_SHA):
    require(type(raw) is bytes and sha(raw)==expected_sha,
            "Installed collector wrapper differs from reviewed source")
    text=raw.decode("utf-8")
    a=assignments(text)
    require(a["BUNDLE_SHA256"]==OLD_BUNDLE_SHA and
            tuple(a["SOURCE_FILES"])==REVIEWED_NAMES,
            "Unexpected v0.16 wrapper identity")
    bundle=base64.b64decode(a["BUNDLE"],validate=True)
    require(sha(bundle)==OLD_BUNDLE_SHA,
            "Embedded v0.16 module digest mismatch")
    modules=zip_contents(bundle)
    original=modules[TARGET]
    require(original.count(OLD)==1 and all(k.encode() in original for k in REQUIRED),
            "Native reader safety checks have changed")
    modified=original.replace(OLD,NEW,1)
    require(modified.replace(NEW,OLD,1)==original,
            "Mutation is not exact/isolated")
    compile(modified,TARGET,"exec")
    newzip=io.BytesIO()
    # ZipFile.writestr(str, data) uses current wall-clock time in the
    # member header. That made every build produce a different ZIP digest
    # even with identical module bytes. Pin each header explicitly.
    with zipfile.ZipFile(newzip,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name in REVIEWED_NAMES:
            item=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            item.compress_type=zipfile.ZIP_DEFLATED
            item.create_system=3
            item.external_attr=0o600<<16
            z.writestr(item,modified if name==TARGET else modules[name],
                       compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
    newbundle=newzip.getvalue()
    check=zip_contents(newbundle)
    require(check[TARGET]==modified and
            all(check[name]==modules[name] for name in REVIEWED_NAMES if name!=TARGET),
            "Other bundled module changed during packaging")
    encoded=base64.b64encode(newbundle).decode("ascii")
    lines=[f"    '{encoded[i:i+116]}'" for i in range(0,len(encoded),116)]
    new_assignment="BUNDLE = (\n"+"\n".join(lines)+"\n)"
    start=text.find("BUNDLE = (\n")
    finish=text.find("\n)\n",start)
    require(start>0 and finish>start and text.count("BUNDLE = (\n")==1,
            "Original base64 assignment does not match source")
    output=text[:start]+new_assignment+text[finish+2:]
    oldline="BUNDLE_SHA256 = '"+OLD_BUNDLE_SHA+"'"
    require(output.count(oldline)==1,"Original bundle digest declaration mismatch")
    output=output.replace(oldline,"BUNDLE_SHA256 = '"+sha(newbundle)+"'",1)
    final=output.encode("utf-8")
    compile(final,"viomi-native-ssh-capture.py","exec")
    checked=assignments(output)
    require(sha(base64.b64decode(checked["BUNDLE"],validate=True))==checked["BUNDLE_SHA256"],
            "Rebuilt embedded ZIP checksum mismatch")
    require(zip_contents(base64.b64decode(checked["BUNDLE"],validate=True))==check,
            "Repacked embedded ZIP changed content")
    return final,{"original_sha256":sha(raw),"patched_sha256":sha(final),
                  "original_bundle_sha256":OLD_BUNDLE_SHA,
                  "patched_bundle_sha256":sha(newbundle),
                  "changed_embedded_modules":[TARGET],
                  "only_change":"strict_json_roundtrip_of_recomputed_analysis",
                  "manifest_checksum_validation_preserved":True,
                  "inventory_validation_preserved":True,
                  "native_floor_actions_unmodified":True,
                  "robot_control_commands":0,"robot_file_writes":0}


def main():
    require(INSTALLED.is_file() and not INSTALLED.is_symlink() and
            INSTALLED.stat().st_nlink==1 and
            10000<INSTALLED.stat().st_size<250000,
            "Unsafe installed Viomi wrapper")
    output,report=build(INSTALLED.read_bytes())
    # No filesystem writes: installation requires separately approved plan.
    print(json.dumps({"result":"dry_run_success","report":report,
                      "checked_bytes":len(output),"installed":False},
                      sort_keys=True))


if __name__=="__main__":
    try:main()
    except (ValueError,OSError) as exc:
        raise SystemExit("ERROR: "+str(exc)) from None

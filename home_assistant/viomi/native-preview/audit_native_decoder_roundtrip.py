#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only Viomi V8 0017 diagnostic: why a native ZIP fails replayed analysis.

Uses the *installed* stock collector, not an altered decoder. Inspects the last
private evidence archive and optionally takes two SSH read passes while docked.
NEVER saves/restores map files, issues robot commands or modifies HA config.
Output omits raw geometry, map IDs, credentials, pixel data and room names.
"""
from __future__ import annotations

import argparse
import io
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import stat
import tempfile
import zipfile

BASE=Path("/config/viomi-map-manager")
WRAPPER=BASE/"viomi-native-ssh-capture.py"
EVIDENCE=BASE/"evidence"
CAP=32
M_BYTES=200000
FILE_BYTES=8*1024*1024
ZIP_BYTES=12*1024*1024
HEX=re.compile(r"[0-9a-f]{64}\Z")
SIMPLE=re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}\Z")
SCHEME=re.compile(r"scheme_data\.info[0-9]{1,10}\Z")

def check(ok,why):
    if not ok: raise ValueError(why)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def distinct_pairs(pairs):
    out={}
    for k,v in pairs:
        check(k not in out,"Duplicate manifest key")
        out[k]=v
    return out

def no_constants(x):
    raise ValueError("Nonfinite JSON constant")

def read_regular(path,limit):
    check(path.is_file() and not path.is_symlink() and
          0<path.stat().st_size<=limit and path.stat().st_nlink==1,
          "Unsafe private input")
    return path.read_bytes()

def reader():
    check(WRAPPER.is_file() and not WRAPPER.is_symlink() and
          10000<WRAPPER.stat().st_size<250000,
          "Unrecognized installed Viomi SSH collector")
    spec=importlib.util.spec_from_file_location("viomi_audit_original_wrapper",WRAPPER)
    wrapper=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wrapper)
    return wrapper

def zip_evidence(path,collector):
    data=read_regular(path,ZIP_BYTES)
    with zipfile.ZipFile(io.BytesIO(data),"r") as z:
        entries=z.infolist()
        names=[i.filename for i in entries]
        check(1<len(names)<=CAP+1 and len(names)==len(set(names)),
              "Unexpected archive member count")
        check("capture-manifest.json" in names and
              all(n=="capture-manifest.json" or
                  (n.startswith("raw/") and collector.allowed(n[4:])) for n in names),
              "Unexpected native archive member")
        check(sum(i.file_size for i in entries)<=CAP*FILE_BYTES+M_BYTES,
              "Archive expanded size exceeds limits")
        manifest=None;files={}
        for i in entries:
            check(not i.is_dir() and not (i.flag_bits&1) and
                  stat.S_IFMT(i.external_attr>>16) in (0,stat.S_IFREG),
                  "Unexpected archive member type")
            maxlen=M_BYTES if i.filename=="capture-manifest.json" else FILE_BYTES
            check(0<=i.file_size<=maxlen and i.compress_type in
                  (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED),
                  "Invalid archive payload")
            with z.open(i) as h:raw=h.read(maxlen+1)
            check(len(raw)==i.file_size,"Truncated archive payload")
            if i.filename=="capture-manifest.json":
                manifest=json.loads(raw,object_pairs_hook=distinct_pairs,
                                    parse_constant=no_constants)
            else:files[i.filename[4:]]=raw
    check(isinstance(manifest,dict) and
          manifest.get("format")=="viomi-native-readonly-evidence-v1" and
          manifest.get("matching_read_passes")==2 and
          manifest.get("remote_write_requested") is False,
          "Archive lacks strict read-only two-pass identity")
    expected=manifest.get("files",{})
    check(set(expected)==set(files) and all(type(expected[k]) is dict and
          expected[k].get("sha256")==sha(raw) and
          expected[k].get("bytes")==len(raw) for k,raw in files.items()),
          "Archive file hashes do not match")
    return manifest,files

def safe_path(k):
    if isinstance(k,str) and SIMPLE.fullmatch(k):return k
    if isinstance(k,int):return "{integer_key}"
    return "{dynamic_key}"

def mismatches(left,right,cap=18):
    diff=[]
    def visit(a,b,path,depth):
        if len(diff)>=cap:return
        if type(a) is not type(b):
            diff.append({"at":path,"kind":"type", "stored":type(a).__name__,
                         "recomputed":type(b).__name__})
            return
        if depth>=9:
            if a!=b:diff.append({"at":path,"kind":"nested_difference"})
            return
        if isinstance(a,dict):
            aa,bb=set(a),set(b)
            if aa!=bb:
                diff.append({"at":path,"kind":"key_type_or_key_set",
                             "stored_keys":len(aa),"recomputed_keys":len(bb)})
            for k in sorted(aa&bb,key=lambda x:(type(x).__name__,str(x)))[:128]:
                visit(a[k],b[k],path+"/"+safe_path(k),depth+1)
            return
        if isinstance(a,(tuple,list)):
            if len(a)!=len(b):
                diff.append({"at":path,"kind":"length","stored_len":len(a),
                             "recomputed_len":len(b)})
            for i,(l,r) in enumerate(zip(a[:64],b[:64])):
                visit(l,r,path+"/index_"+str(i),depth+1)
            return
        if a!=b:diff.append({"at":path,"kind":"value","value_type":type(a).__name__})
    visit(left,right,"analysis",0)
    return diff[:cap]

def roundtrip(value):
    return json.loads(json.dumps(value,ensure_ascii=False,allow_nan=False))

def roles(files):
    out=set()
    for path in files:
        base=path.rsplit("/",1)[-1]
        if SCHEME.fullmatch(base):out.add("scheme_data.info<MASKED>")
        elif base in ("carto_slam.data","resume_data.info","unfinished_carto_slam.data",
                      "unfinished_data.info","customer_map_list_path.plan",
                      "memory_map_specail.ini"):out.add(base)
    return sorted(out)

def report(manifest,files,collector,tag):
    check(isinstance(manifest.get("analysis"),dict) and
          isinstance(manifest.get("inventory"),dict),
          "Malformed analysis/inventory")
    previous=manifest["analysis"]
    current=collector.analyze(files,manifest["inventory"])
    prevwire=roundtrip(previous);curwire=roundtrip(current)
    return {"source":tag, "structure_status":str(current.get("structure_status"))[:40],
            "two_pass_capture":manifest.get("matching_read_passes")==2,
            "file_roles":roles(files),
            "stored_equals_recomputed_raw":previous==current,
            "stored_equals_recomputed_after_json":prevwire==curwire,
            "serialized_stored_equals_raw_recomputed":prevwire==current,
            "json_only_type_mismatch":previous==current and
                                      prevwire==curwire and prevwire!=current,
            "stored_vs_raw_differences":mismatches(previous,current),
            "serialized_stored_vs_raw_recomputed":mismatches(prevwire,current),
            "stored_json_vs_recomputed_json_differences":mismatches(prevwire,curwire),
            "navigation_authorized":False,"restore_authorized":False,
            "robot_writes":0}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true",help="Two SSH read passes only while docked")
    parser.add_argument("--latest",action="store_true",help="Inspect last private candidate ZIP")
    a=parser.parse_args()
    if not (a.live or a.latest):
        # The approved Maintenance Bridge V4 Python entry has no argv facility.
        # Its explicitly scoped default is the saved archive + two live READS.
        a.latest=True
        a.live=True
    wrapper=reader()
    output=[]
    with tempfile.TemporaryDirectory(prefix="viomi-roundtrip-audit-") as temp:
        loaded=wrapper.load_modules(Path(temp))
        if a.latest:
            check(EVIDENCE.is_dir() and not EVIDENCE.is_symlink(),"Missing private evidence")
            candidates=sorted(EVIDENCE.glob("candidate-*-native.zip"))
            check(bool(candidates),"No private evidence archives")
            manifest,files=zip_evidence(candidates[-1],loaded.c)
            output.append(report(manifest,files,loaded.c,"last_saved_evidence"))
        if a.live:
            try:
                wrapper.docked()
                transport=wrapper.ssh_transport(loaded)
                manifest,files=loaded.c.collect(transport,"parter")
                wrapper.docked()
                output.append(report(manifest,files,loaded.c,"current_stationary_two_pass"))
            except (OSError,ValueError,RuntimeError,TimeoutError) as error:
                # Preserve the already-completed saved-archive result without
                # claiming a successful device read.
                output.append({"source":"current_stationary_two_pass",
                               "read_succeeded":False,
                               "error_type":type(error).__name__,
                               "navigation_authorized":False,
                               "restore_authorized":False})
    print(json.dumps({"format":"viomi-roundtrip-audit-v1","reports":output,
                      "performed":"read_only","robot_control_commands":0,
                      "raw_data_disclosed":False,"robot_map_file_writes":0},allow_nan=False))

if __name__=="__main__":
    try:main()
    except (OSError,ValueError,RuntimeError,zipfile.BadZipFile) as e:
        raise SystemExit("ERROR: "+str(e)) from None

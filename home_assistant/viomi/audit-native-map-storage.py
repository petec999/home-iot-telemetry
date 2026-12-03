#!/usr/bin/env python3
"""Static persistence evidence audit for an already recovered Viomi V8 image.
Reads SquashFS and ELF files only; never mounts, executes firmware, or contacts a robot.
Output is deliberately compact, with string offsets and symbol addresses as evidence.
A symbol/string is not proof of a callable restore operation.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

LIMIT=48*1024*1024
PERSIST=re.compile(r"save|load|backup|restore|recover|serializ|deserializ|persist|read|write|import|export|dump|record|open|delete|remove|rename|file|path",re.I)
MAP=re.compile(r"slam|mapping|map(?:s|id|data|info|ctrl|file|plan|path|grid|local|global|room|\b)|submap|pose.?graph|localiz|relocat",re.I)
STRONG=re.compile(r"globalSlam|localSlam|\.pbstream|\.simplemap|\.gridmap|\.slam\b|map(?:info|data|save|backup|restore)\.(?:bin|dat|txt|db|xml|json|temp)|(?:save|load|restore|backup)(?:Global|Local)?(?:Slam|Map)|(?:Slam|Map)(?:Save|Load|Restore|Backup)",re.I)
NATIVE=re.compile(r"CCartographerSlam|CRobotApp|CEverest|CMap|CSlam|everest::|DeviceMap|RobotApp|everest-server",re.I)
GENERIC=re.compile(r"ceres::|AutoDiff|Eigen::|Eigen[0-9]|std::|google::protobuf::internal::|N12cartographer|/home/[^/]+/projects/|/otherlibs/|\.pb\.cc$",re.I)
RUNTIME_PATH=re.compile(r"/(?:mnt/UDISK|data|userdata|udisk|var/lib|tmp|etc|root|opt)(?:/|$)",re.I)
NAME_FILE=re.compile(r"(?:^|[/\s])[%\w.-]*(?:slam|map|posegraph|trajectory)[%\w.-]*\.(?:temp|tmp|bin|dat|pb|pbstream|map|db|cfg|ini|yaml|lua|json|txt|log|gz|raw)(?:\b|$)",re.I)
CORE_NAMES={"robotapp","everest-server","robotmanager"}
RPC=("get_map","set_map","set_newmap","set_resetmap","set_uploadmap","cur_mapid","map_num","deal_map","remember_map","upload_map","map_plan","set_cardoper","set_createmap","add_map")
INTERNAL=("DeviceMapCtrlParams","DeviceMapIDGetMapByType","DeviceHasWaitingBeSavedParam","DEVICE_MAP_LOCAL_DATA","DEVICE_MAP_LOCAL_DATA_EXT","DEVICE_MAP_RESET_DATA","DEVICE_MAPID_GET_SAVED_MAP_INF_REQ","DEVICE_MAPID_SELECT_MAP_PLAN_REQ","DEVICE_MAPID_SET_SAVEWAITINGMAP_INFO_REQ","DeviceMultiMapParams")
SAFE_PATH=re.compile(r"^[A-Za-z0-9_./+ -]+$")

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

def string_score(s):
    if GENERIC.search(s) or s.startswith(("*N","*Z","_Z")) or len(s)>400:
        return 0
    score=0
    if STRONG.search(s): score+=7
    if RUNTIME_PATH.search(s) and MAP.search(s): score+=6
    if NAME_FILE.search(s): score+=5
    if NATIVE.search(s) and MAP.search(s) and PERSIST.search(s): score+=4
    if MAP.search(s) and PERSIST.search(s): score+=2
    if RUNTIME_PATH.search(s): score+=1
    return score

def symbol_score(s):
    if not MAP.search(s) or not PERSIST.search(s):
        return 0
    # Ignore ordinary compiler/template artifacts, but retain class methods
    # whose signatures happen to contain std::string, protobuf etc.
    head=s.split("(",1)[0]
    if head.startswith(("std::","__gnu_cxx::","typeinfo ","vtable ","guard variable ","non-virtual thunk to ")) or "AutoDiff" in head:
        return 0
    score=3
    if STRONG.search(head): score+=6
    if NATIVE.search(head): score+=5
    if re.search(r"cartographer::.*(?:Serialize|Write|Read|Load|Save|Restore)",head,re.I): score+=4
    if re.search(r"google::protobuf::internal|ceres::|Eigen::",head): return 0
    return score

def strings(data):
    rows={}
    total=Counter()
    for m in re.finditer(rb"[\x20-\x7e]{4,}",data):
        if len(m.group())>400: continue
        s=m.group().decode("ascii")
        n=string_score(s)
        if n<3: continue
        total["matched"]+=1
        if s not in rows:
            rows[s]={"score":n,"offset":hex(m.start()),"text":s}
    ranked=sorted(rows.values(),key=lambda x:(-x["score"],x["text"]))
    return {"match_count":total["matched"],"unique_matches":len(rows),
            "strong_strings":ranked[:100],
            "storage_paths":[x for x in ranked if RUNTIME_PATH.search(x["text"]) or NAME_FILE.search(x["text"])][:60]}

def run_text(args,timeout=90):
    # All commands are host inspection utilities, not programs from the image.
    with tempfile.TemporaryFile() as f:
        r=subprocess.run(args,stdout=f,stderr=subprocess.DEVNULL,timeout=timeout)
        if f.tell()>64*1024*1024: return "", "output_too_large"
        f.seek(0)
        return f.read().decode("utf-8",errors="replace"), ("ok" if r.returncode==0 else "exit_"+str(r.returncode))

def symbols(file):
    tool=shutil.which("readelf")
    if not tool: return {"status":"readelf_missing","matches":[]}
    output,status=run_text([tool,"-W","-s","-C",str(file)])
    rows={}
    for line in output.splitlines():
        # GNU readelf: Num Value Size Type Bind Vis Ndx Name
        m=re.match(r"^\s*\d+:\s+([0-9a-fA-F]+)\s+(\d+)\s+(\S+)\s+\S+\s+\S+\s+(\S+)\s+(.+)$",line)
        if not m: continue
        address,size,typ,ndx,name=m.groups()
        if typ not in ("FUNC","IFUNC","NOTYPE"): continue
        n=symbol_score(name)
        if n==0: continue
        row={"score":n,"address":"0x"+address,"size":int(size),"defined":ndx!="UND","name":name}
        rows[(address,name,ndx)]=row
    ranked=sorted(rows.values(),key=lambda x:(-x["score"],not x["defined"],x["name"]))
    head,hstatus=run_text([tool,"-h",str(file)])
    machine=next((x.split(":",1)[1].strip() for x in head.splitlines() if "Machine:" in x),None)
    return {"status":status,"machine":machine,"match_count":len(ranked),"matches":ranked[:120]}

def candidate(name):
    low=Path(name).name.lower()
    if low in CORE_NAMES: return 100
    if low.startswith("lib") and re.search(r"slam|everest|cartographer|map",low) and ".so" in low: return 80
    if low.endswith((".lua",".ini",".cfg",".conf",".json",".sh",".yaml",".xml")) and re.search(r"slam|everest|robot|map",name,re.I): return 45
    if name.startswith(("etc/init.d/","etc/rc.d/")): return 30
    return 0

def safe_name(s):
    p=Path(s)
    return bool(SAFE_PATH.fullmatch(s)) and not p.is_absolute() and ".." not in p.parts

def inspect_image(image):
    with image.open("rb") as f:
        if f.read(4) not in (b"hsqs",b"sqsh"): raise ValueError("Not a SquashFS image")
    tool=shutil.which("unsquashfs")
    if not tool: raise RuntimeError("unsquashfs missing")
    listing,status=run_text([tool,"-processors","1","-ls",str(image)])
    if status!="ok": raise RuntimeError("unsquashfs listing: "+status)
    names=sorted(set(x.removeprefix("squashfs-root/") for x in listing.splitlines() if x.startswith("squashfs-root/")))
    candidates=sorted((x for x in names if safe_name(x) and candidate(x)),key=lambda x:(-candidate(x),x))
    report={"image":str(image),"sha256":sha(image),"file_count":len(names),"candidate_paths":candidates[:100],
            "scanned_files":{},"not_scanned_count":max(0,len(candidates)-30),
            "robot_accessed":False,"firmware_modified":False,"native_restore_verified":False}
    with tempfile.TemporaryDirectory(prefix="viomi-static-") as work:
        for n in candidates[:30]:
            path=Path(work)/"payload"
            try:
                with path.open("wb") as f:
                    p=subprocess.run([tool,"-processors","1","-cat",str(image),n],stdout=f,stderr=subprocess.DEVNULL,timeout=90)
                size=path.stat().st_size
                if p.returncode or not 0<size<=LIMIT:
                    report["scanned_files"][n]={"status":"not_read_or_size_limit"}
                    continue
                data=path.read_bytes()
                elf=data.startswith(b"\x7fELF")
                result={"status":"read","bytes":size,"sha256":hashlib.sha256(data).hexdigest(),"elf":elf,**strings(data)}
                if elf:
                    result["rpc_literals"]=[x for x in RPC if b"\0"+x.encode()+b"\0" in data]
                    result["internal_markers"]=[x for x in INTERNAL if x.encode() in data]
                    result["symbols"]=symbols(path)
                report["scanned_files"][n]=result
            except (OSError,ValueError,subprocess.SubprocessError) as e:
                report["scanned_files"][n]={"status":"error","error_type":type(e).__name__}
    return report

def summary(report):
    print("IMAGE:",report["image"],"SHA256:",report["sha256"])
    print("Files:",report["file_count"],"candidates:",len(report["candidate_paths"]))
    for n,r in report["scanned_files"].items():
        if r.get("status")!="read":
            if candidate(n)>=80: print("\nFILE",n,r["status"])
            continue
        if not (r["strong_strings"] or r.get("symbols",{}).get("matches") or candidate(n)>=80): continue
        print("\nFILE",n,"bytes",r["bytes"],"ELF",r["elf"])
        if r["elf"]:
            print("RPC:",", ".join(r["rpc_literals"]))
            print("INTERNAL:",", ".join(r["internal_markers"]))
            s=r["symbols"]
            print("SYMBOLS:",s["status"],"machine:",s.get("machine"),"matches:",s.get("match_count",0))
            for x in s["matches"][:20]:
                print("  SYMBOL",x["address"],"defined" if x["defined"] else "import",x["name"][:220])
        for x in r["storage_paths"][:15]:
            print("  PATH",x["offset"],x["text"][:240])
        for x in [v for v in r["strong_strings"] if v not in r["storage_paths"]][:12]:
            print("  STR ",x["offset"],x["text"][:240])
    print("\nNative restore verified: NO. Static evidence only.")

def self_test():
    sample=b"\0%d_%d_%d_globalSlam.temp\0/mnt/UDISK/log/map.bin\0saveGlobalSlam\0/home/a/projects/repository/map.cpp\0"
    r=strings(sample)
    assert len(r["strong_strings"])==3,r
    assert len(r["storage_paths"])==2,r
    assert symbol_score("CCartographerSlam::SaveMap(std::string const&)")>8
    assert symbol_score("std::vector<Map>::save()")==0
    assert symbol_score("CCartographerSlam::Tick()")==0
    assert candidate("usr/bin/RobotApp")==100
    assert not safe_name("../../RobotApp")
    print("PASS: storage evidence ranking, symbol filtering and safe paths")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test: self_test()
    if not args.image:
        if not args.self_test:p.error("Provide --image")
        return
    report=inspect_image(args.image)
    if args.output:
        # Store only metadata and selected map-related strings; no firmware binary.
        with args.output.open("w",encoding="utf-8") as f:
            json.dump(report,f,indent=2,ensure_ascii=False)
        print("JSON:",args.output)
    summary(report)

if __name__=="__main__":
    main()

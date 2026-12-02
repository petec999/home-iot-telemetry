#!/usr/bin/env python3
"""Compare previously saved Viomi cloud objects. Offline; no robot commands."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import zlib

def load_parser():
    p=Path(__file__).with_name("audit-map-sections.py")
    spec=importlib.util.spec_from_file_location("viomi_audit",p)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def digest(data):
    return hashlib.sha256(data).hexdigest()

def inspect(path, parser):
    with path.open("rb") as f:
        raw=f.read(parser.LIMIT+1)
    if len(raw)>parser.LIMIT:
        raise ValueError("File too large")
    report=parser.audit(raw)
    stream=zlib.decompressobj()
    data=stream.decompress(raw,parser.LIMIT+1)
    if len(data)>parser.LIMIT or not stream.eof or stream.unused_data:
        raise ValueError("Invalid archive")
    sections={}
    end=4
    for name,info in report["sections"].items():
        start=info["offset"]
        size=info["bytes"]
        end=start+size
        part=data[start:end]
        summary={k:info[k] for k in ("points","count","position","room_cells","pixel_histogram","map_names") if k in info}
        if name=="rooms":
            summary["room_ids"]=[room["id"] for room in info["rooms"]]
        sections[name]={"size":size,"sha256":digest(part),"boundary":info.get("boundary","parsed"),**summary}
    return {"name":path.name,"raw_sha256":digest(raw),"map_id":report["map_header_id"],
            "flags":report["feature_flags"],"complete":report["layout_consumed"],
            "parse_error":report.get("parse_error"),"sections":sections,
            "unparsed_tail_bytes":len(data)-end,"unparsed_tail_sha256":digest(data[end:])}

def compare(a,b):
    rows={}
    for name in sorted(a["sections"].keys() | b["sections"].keys()):
        x,y=a["sections"].get(name),b["sections"].get(name)
        rows[name]={"same_bytes":x["sha256"]==y["sha256"] if x and y else None,
                    "slot0":x,"slot1":y}
    return {"slot0":{k:v for k,v in a.items() if k!="sections"},
            "slot1":{k:v for k,v in b.items() if k!="sections"},
            "sections":rows,
            "native_restore_verified":False,
            "note":"Different transport objects do not prove independent native maps; inferred boundaries are provisional."}

def latest_pair(folder):
    # Match the closest prior slot-0 export to the newest slot-1 export.
    # Reject pairs more than 5 minutes apart to avoid comparing unrelated runs.
    from datetime import datetime
    def dated(slot):
        result=[]
        for p in folder.glob("cloud-slot-%d-*.bin"%slot):
            try:
                stamp=datetime.strptime(p.stem.split("-",3)[3],"%Y%m%d-%H%M%S-%fZ")
            except ValueError:
                # filenames contain cloud-slot-N-YYYYMMDD-HHMMSS-microsecondsZ
                continue
            result.append((stamp,p))
        return sorted(result)
    a,b=dated(0),dated(1)
    if not a or not b:
        raise ValueError("Both saved slots required")
    t,p=b[-1]
    matches=[(u,q) for u,q in a if 0<=(t-u).total_seconds()<=300]
    if not matches:
        raise ValueError("No matching slot-0 export within five minutes")
    return matches[-1][1],p

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("files",type=Path,nargs="*")
    p.add_argument("--folder",type=Path,default=Path("/config/viomi-map-backups"))
    args=p.parse_args()
    if args.files and len(args.files)!=2:
        p.error("Supply exactly two files or omit paths for latest pair")
    a,b=args.files or latest_pair(args.folder)
    parser=load_parser()
    parser.self_test()
    print(json.dumps(compare(inspect(a,parser),inspect(b,parser)),indent=2,ensure_ascii=False,allow_nan=False))

if __name__=="__main__":
    main()

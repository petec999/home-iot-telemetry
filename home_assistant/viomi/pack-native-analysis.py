#!/usr/bin/env python3
"""Package selected factory 0017 firmware files for private static analysis.
Reads only the verified recovered SquashFS. No device or HA API access,
no user configuration, cloud credentials, home maps, firmware execution,
mounting, or uploading. The output is a local ZIP.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

EXPECTED_IMAGE="7b3bb0602de3f904aa196a67717b6840b0883c2b7bed4e4076e7239a5fbc9100"
DEFAULT=Path("/config/viomi-firmware/offline-analysis-1nf03oy4/image-00.bin")
FIXED=("usr/sbin/RobotApp","usr/sbin/everest-server",
       "usr/lib/libmrpt-slam.so","usr/lib/libmrpt-maps.so",
       "etc/init.d/robotManager","etc/fstab")
OPTIONAL={"carto_map.lua","memory_map_specail.ini","history_map_config.ini"}
LIMIT=32*1024*1024

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def select(listing):
    names=set()
    for line in listing.splitlines():
        if line.startswith("squashfs-root/"):
            n=line[len("squashfs-root/"):]
            if re.fullmatch(r"[A-Za-z0-9_./+-]+",n) and not n.startswith("/") and ".." not in Path(n).parts:
                names.add(n)
    return sorted(n for n in names if n in FIXED or Path(n).name in OPTIONAL)

def build(image,dest):
    if digest(image)!=EXPECTED_IMAGE:
        raise ValueError("Recovered factory image SHA256 mismatch")
    tool=shutil.which("unsquashfs")
    if not tool: raise RuntimeError("unsquashfs missing")
    p=subprocess.run([tool,"-processors","1","-ls",str(image)],capture_output=True,check=True,timeout=90)
    listing=p.stdout.decode("utf-8",errors="replace")
    names=select(listing)
    for n in FIXED[:2]:
        if n not in names: raise ValueError("Required file missing: "+n)
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists(): raise FileExistsError(str(dest))
    report={"factory_image_sha256":EXPECTED_IMAGE,"files":{},"skipped":{},
            "robot_accessed":False,"firmware_modified":False}
    with tempfile.TemporaryDirectory(prefix="viomi-package-",dir=dest.parent) as tmp:
        archive=Path(tmp)/"bundle.zip"
        with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for n in names:
                with tempfile.TemporaryFile() as f:
                    q=subprocess.run([tool,"-processors","1","-cat",str(image),n],stdout=f,stderr=subprocess.DEVNULL,timeout=90)
                    size=f.tell()
                    if q.returncode or not 0<size<=LIMIT:
                        if n in FIXED[:2]: raise ValueError("Required file unreadable: "+n)
                        report["skipped"][n]="unreadable_or_size_limit"
                        continue
                    f.seek(0)
                    data=f.read()
                if n in FIXED[:2] and not data.startswith(b"\x7fELF"):
                    raise ValueError("Required ELF invalid: "+n)
                z.writestr("factory/"+n,data)
                report["files"][n]={"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()}
            z.writestr("factory-file-list.txt",listing)
            z.writestr("manifest.json",json.dumps(report,indent=2))
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None: raise ValueError("ZIP verification failed")
        import os
        os.chmod(archive,0o600)
        os.link(archive,dest)
    print(json.dumps(report,indent=2))
    print("PACKAGE:",dest,"bytes:",dest.stat().st_size)
    print("Share privately only. No user maps or HA configuration included.")

def self_test():
    sample="\n".join(("squashfs-root/usr/sbin/RobotApp","squashfs-root/usr/sbin/everest-server",
                      "squashfs-root/etc/fstab","squashfs-root/../../usr/sbin/RobotApp",
                      "squashfs-root/etc/shadow","squashfs-root/config/carto_map.lua"))
    assert select(sample)==["config/carto_map.lua","etc/fstab","usr/sbin/RobotApp","usr/sbin/everest-server"]
    print("PASS: fixed factory file selection, traversal and unrelated file exclusion")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image",type=Path,default=DEFAULT)
    p.add_argument("--output",type=Path,default=Path("/config/viomi-firmware/viomi-native-analysis.zip"))
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    self_test()
    if not args.self_test: build(args.image,args.output)

if __name__=="__main__":
    main()

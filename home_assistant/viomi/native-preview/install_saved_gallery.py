#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Install saved Viomi map gallery without changing the robot or its active map.

Uses only previously saved, independently verified floor ZIPs + user-approved
private name metadata. Publishes two authenticated Media PNG aliases and adds
a separate read-only gallery to the HA card. Retains the old JS for rollback.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time

import patch_saved_gallery_card as card
import saved_gallery_index as gallery

ROOT=Path("/config/viomi-map-manager")
JS=Path("/config/www/viomi/viomi-room-map.js")
LOCK=ROOT/"saved-gallery-install.lock"


def require(ok,msg):
    if not ok:
        raise RuntimeError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_source(path:Path, limit=400000):
    require(not path.is_symlink() and path.is_file() and
            0<path.stat().st_size<=limit and path.stat().st_nlink==1,
            "Unexpected installed Viomi card file")
    return path.read_bytes()


def atomic(path:Path, data:bytes, mode:int):
    require(not path.is_symlink() and path.parent.is_dir() and
            not path.parent.is_symlink(), "Unsafe gallery installation target")
    fd,temp=tempfile.mkstemp(prefix=".saved-gallery-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),mode)
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
        dirfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(dirfd)
        finally:os.close(dirfd)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def run():
    require(ROOT.is_dir() and not ROOT.is_symlink() and
            not LOCK.is_symlink() and
            not (ROOT/"floor-control"/"pending.json").exists(),
            "Native map archive directory is not safe for updating a viewer")
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before=read_source(JS)
        patched=card.patch(before)
        mode=stat.S_IMODE(JS.stat().st_mode)
        require(mode in (0o600,0o640,0o644,0o664),
                "Unexpected installed frontend file mode")
        with tempfile.TemporaryDirectory(prefix="viomi-saved-gallery-js-") as directory:
            tmp=Path(directory)/"viomi-room-map.js"
            tmp.write_bytes(patched)
            if shutil.which("node"):
                subprocess.run(["node","--check",str(tmp)],check=True,
                               stdout=subprocess.DEVNULL,timeout=20)
        # Preserve rollback bytes (including an existing prior version).
        backup=ROOT/("saved-gallery-backup-"+str(time.time_ns()))
        backup.mkdir(mode=0o700)
        atomic(backup/"viomi-room-map.js",before,0o600)
        print("PASS: verified existing card and saved original for rollback",flush=True)

        # Purely offline: revalidate both private native archives and names.
        # This does NOT call vacuum.start, reboot or map-file import.
        published=gallery.publish()
        require(published["floor_count"]==2 and published["labels"]==11,
                "Unexpected archive gallery candidate count")
        for floor in ("parter","pietro"):
            alias=gallery.IMAGE_DIR/("saved-"+floor+"-named.png")
            require(alias.is_file() and not alias.is_symlink() and
                    0<alias.stat().st_size<8*1024*1024,
                    "Saved gallery missing an authenticated named floor")
        require(JS.read_bytes()==before, "Card modified concurrently")
        if patched!=before:
            try:
                atomic(JS,patched,mode)
                require(sha(read_source(JS))==sha(patched),
                        "Card write/readback mismatch")
            except BaseException:
                if JS.exists() and not JS.is_symlink() and JS.read_bytes()==patched:
                    atomic(JS,before,mode)
                raise
        print(json.dumps({"state":"success",
                          "card_updated":patched!=before,
                          "private_gallery_floors":2,
                          "names":11,
                          "authenticated_media_pngs":2,
                          "client_refresh_required":True,
                          "robot_commands":0,
                          "map_files_modified":False},ensure_ascii=False))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    require(args.apply or "/ha_maintenance_bridge/exec-plans/" in str(Path(__file__).resolve()),
            "Use --apply after reviewing the exact operation")
    run()


if __name__=="__main__":
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as err:
        raise SystemExit("ERROR: "+str(err)) from None

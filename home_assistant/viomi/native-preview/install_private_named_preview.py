#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Install optional named native previews into the existing household Viomi bridge.

One-shot, explicitly approved HA Maintenance Bridge v4 job. No writes to the
robot, firmware or navigation ZIPs. Retains the working HA JS and map controller.
Fails closed and restores the previous Python preview renderer on failure.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import time

import native_room_diagnostics as native
import manual_area_names as names
import private_named_preview as overlay
import private_named_hook as hook
import patch_private_backend as patch
import native_preview_installer as installer

BASE = Path("/config/viomi-map-manager")
BACKEND = BASE / "viomi_native_preview.py"
HOOK = BASE / "private_named_hook.py"
INDEX = overlay.INDEX
FLOORS = BASE / "floor-control"


def require(ok, detail):
    if not ok: raise RuntimeError(detail)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def safe_content(path, max_size=200000):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= max_size,
            "Unexpected path in household installation")
    return path.read_bytes()


def atomic(path, content, mode=0o600):
    require(path.parent.is_dir() and not path.parent.is_symlink() and
            not path.is_symlink(), "Unsafe destination")
    fd,tmp=tempfile.mkstemp(prefix=".named-preview-install-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),mode)
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,path)
        dirfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fsync(dirfd)
        finally:os.close(dirfd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def bridge_module():
    return native.module(BASE/"floor-bridge.py","installed_viomi_floor_bridge")


def status(bridge):
    return json.loads(bridge.get_text(bridge.STAT))


def robot_ok(bridge):
    s=status(bridge)
    live=bridge.state()
    require(live["state"]=="docked" and live["charging"]=="on" and
            live["firmware"]=="3.5.3_0017","Viomi is not safely docked")
    require(s.get("v")==2 and s.get("p")==0 and s.get("b")==0 and
            s.get("a")=="parter" and s.get("i")==s.get("g") and
            s.get("r")==0 and (time.time()-s.get("t",0))<45 and
            not (FLOORS/"pending.json").exists(), "Current named floor is not verified")
    return s


def wait_new_bridge(bridge, since, expected_map, expected_sha, seconds=100):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        s=status(bridge)
        if (s.get("v")==2 and s.get("t",0)>=since and
                s.get("a")=="parter" and s.get("i")==expected_map and
                s.get("h")==expected_sha and s.get("b")==0 and s.get("p")==0):
            return s
        time.sleep(2)
    raise RuntimeError("New bridge did not revalidate the same map after service restart")


def install():
    bridge=bridge_module()
    bridge.token()
    require(BASE.is_dir() and FLOORS.is_dir() and not (FLOORS/"pending.json").exists(),
            "Native Floor Control is not ready")
    initial=robot_ok(bridge)
    previous=safe_content(BACKEND)
    updated=patch.apply(previous)
    extra=safe_content(Path(__file__).with_name("private_named_hook.py"))
    compile(extra,"private_named_hook.py","exec")
    if HOOK.exists():
        require(safe_content(HOOK)==extra,"Existing private name hook differs")
    mode=stat.S_IMODE(BACKEND.stat().st_mode)
    require(mode in (0o600,0o640,0o644,0o664),"Unexpected preview renderer mode")

    # Retain exact recovery bytes even if a subsequent operation fails.
    saved_index=INDEX.read_bytes() if INDEX.exists() and not INDEX.is_symlink() else None
    original_hook=HOOK.read_bytes() if HOOK.exists() and not HOOK.is_symlink() else None
    require(not INDEX.is_symlink() and not HOOK.is_symlink(),"Unsafe private names path")
    backup=BASE/("preview-names-backup-"+str(time.time_ns()))
    backup.mkdir(mode=0o700)
    atomic(backup/"viomi_native_preview.py",previous)
    if saved_index is not None: atomic(backup/"named-preview-index-v1.json",saved_index)
    if original_hook is not None:atomic(backup/"private_named_hook.py",original_hook)
    print("Private rollback backup prepared.",flush=True)

    # Convert both SAVED floor archives and registered names to immutable PNGs.
    # This never connects to or starts the robot.
    floor_reports=overlay.generate()
    require({x["floor"] for x in floor_reports}=={"parter","pietro"} and
            sum(x["labels"] for x in floor_reports)==11,"Unexpected private names")
    index=json.loads(safe_content(INDEX,8192))
    for floor,item in index["floors"].items():
        image=hook.matching_png(floor,item["map_id"],item["grid_sha256"])
        require(image is not None and sha(image)==item["image_sha256"],
                "Private named PNG failed a pre-install readback")
    print("Both private named floor images verified.",flush=True)

    stopped=False
    written=False
    try:
        with installer.exclusive(FLOORS/"lock"):
            now=robot_ok(bridge)
            require(now["i"]==initial["i"] and now["h"]==initial["h"],
                    "Native floor identity changed while preparing images")
            require(BACKEND.read_bytes()==previous,"Renderer was concurrently modified")
            installer.stop_worker()
            stopped=True
            if original_hook is None: atomic(HOOK,extra,0o600)
            if updated!=previous:
                atomic(BACKEND,updated,mode)
            written=True
        since=int(time.time())
        bridge.launch()
        report=wait_new_bridge(bridge,since,initial["i"],initial["h"])
        require(hook.matching_png("parter",report["i"],report["h"]) is not None,
                "Named preview not selected by current native identity")
        # No robot / HA control command. The new bridge intentionally resets
        # manual map review: the existing physical confirmation must be redone.
        print("SUCCESS: verified private K/U names loaded into native preview.",flush=True)
        print("HA panel: refresh Ctrl+F5; confirm floor again before cleaning.",flush=True)
        print("The 11 names are display metadata only; no navigation restrictions changed.",flush=True)
    except BaseException:
        # Keep the robot and its Floor Control untouched; roll back only the
        # optional renderer hook and private image index.
        if stopped:
            with installer.exclusive(FLOORS/"lock",timeout=60):
                installer.stop_worker()
                if BACKEND.exists() and BACKEND.read_bytes()==updated:
                    atomic(BACKEND,previous,mode)
                elif BACKEND.read_bytes()!=previous:
                    raise RuntimeError("Renderer changed concurrently; manual recovery required")
                if original_hook is None and HOOK.exists() and HOOK.read_bytes()==extra:
                    HOOK.unlink()
                elif original_hook is not None:
                    atomic(HOOK,original_hook)
            bridge.launch()
        if saved_index is None:
            if INDEX.exists(): INDEX.unlink()
        else:
            atomic(INDEX,saved_index)
        print("Rolled back optional native name renderer after installation failure.",flush=True)
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    # Approved one-shot bridge jobs are staged under a private exec-plans root.
    approved_job = "/ha_maintenance_bridge/exec-plans/" in str(Path(__file__).resolve())
    if not (args.apply or approved_job):
        parser.error("--apply is required outside an approved v4 execution plan")
    install()


if __name__=="__main__":
    try:main()
    except (OSError,ValueError,RuntimeError) as err:
        raise SystemExit("ERROR: "+str(err)) from None

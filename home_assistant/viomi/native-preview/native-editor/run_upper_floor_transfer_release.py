#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pinned first live transfer entry: parter -> physically confirmed pietro.

This package contains reviewed static Python source, no runtime downloads.
Running this entry is a REAL device operation: durable original backup,
service isolation/restart, native floor file transfer, normal restart and
exact post-boot readback. The owner must first place the stationary robot
upstairs away from stairs and specifically approve this plan. No cleaning
starts, no floor confirmation is forged, no blind recovery on error.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import floor_transfer_release_payload_a as a
import floor_transfer_release_payload_b as b

SOURCE_COMMIT="5e333596c871adc6483cf60f26f62298d87285cc"
NAMES=frozenset((
    "native_floor_transfer_lifecycle.py","native_floor_transfer_executor.py",
    "native_floor_transfer_journal.py","native_floor_transfer_fs_trial.py",
    "native_floor_transfer_shadow.py","native_floor_transfer_device_preflight.py",
    "native_rename_checkpoint_shadow.py","native_rename_preflight.py",
    "native_map_catalogue.py","native_rename_guard.py","native_scheme_container.py",
    "native_room_binding.py","native_area_codec.py","customer_map_codec.py",
    "native_mrpt.py",
))
MRPT_SHA="ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4"
SAFE_STAGES=frozenset(("run","start","advance","probe","fresh_stationary",
                       "capture","storage_guard","wall_guard","references_unchanged",
                       "set_autostart","reboot","wait_new_boot","quiet_twice","transfer",
                       "prepare","arm","open_pending","verify","receipt","clear_completed",
                       "classify","parse_readback","read_script","stage_script","move_script",
                       "verified_capture","qualify","locked"))


def need(ok):
    if not ok:
        raise ValueError("Unqualified pinned floor transfer release")


def verified_payload():
    need(a.SOURCE_COMMIT==b.SOURCE_COMMIT==SOURCE_COMMIT)
    need(type(a.MEMBERS) is dict and type(b.MEMBERS) is dict and
         not set(a.MEMBERS)&set(b.MEMBERS) and set(a.MEMBERS)|set(b.MEMBERS)==NAMES)
    result={}
    for name,row in {**a.MEMBERS,**b.MEMBERS}.items():
        need(re.fullmatch(r"[a-z][a-z0-9_]*\.py",name) and type(row) is tuple and len(row)==2)
        digest,source=row
        need(type(source) is str and type(digest) is str and re.fullmatch(r"[a-f0-9]{64}",digest))
        raw=source.encode("utf-8")
        need(0<len(raw)<=128*1024 and hashlib.sha256(raw).hexdigest()==digest)
        compile(raw,name,"exec")
        result[name]=raw
    need(hashlib.sha256(result["native_mrpt.py"]).hexdigest()==MRPT_SHA)
    return result


@contextlib.contextmanager
def packaged():
    """Private temporary module directory, verified before any import."""
    payload=verified_payload()
    names={Path(k).stem for k in payload}
    need(not names&set(sys.modules))
    old_bytecode=sys.dont_write_bytecode
    with tempfile.TemporaryDirectory(prefix="viomi-floor-release-") as work:
        for name,raw in payload.items():
            path=Path(work)/name
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"wb") as stream:
                stream.write(raw)
        sys.dont_write_bytecode=True
        sys.path.insert(0,work)
        try:
            lifecycle=importlib.import_module("native_floor_transfer_lifecycle")
            need(Path(lifecycle.__file__).parent==Path(work))
            yield lifecycle
        finally:
            sys.path.remove(work)
            for name in names:
                sys.modules.pop(name,None)
            sys.dont_write_bytecode=old_bytecode


def failure_stage(error):
    tb=error.__traceback__
    stage="release_or_setup"
    while tb is not None:
        frame=tb.tb_frame.f_code
        if Path(frame.co_filename).name in NAMES and frame.co_name in SAFE_STAGES:
            stage=frame.co_name
        tb=tb.tb_next
    return stage


def pending_status():
    # Report only the bounded immutable pointer, not private file names,
    # archive digests, map IDs, geometry or household data. No mutation.
    path=Path("/config/viomi-map-manager/floor-control/pending.json")
    try:
        if not path.exists() and not path.is_symlink():
            return {"pending_retained":False}
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as stream:
            raw=stream.read(4097)
        need(len(raw)<=4096)
        obj=json.loads(raw)
        if (type(obj) is dict and obj.get("format")=="viomi-floor-transfer-pending-v1"
            and type(obj.get("id")) is str and re.fullmatch(r"[0-9a-f]{24}",obj["id"])
            and type(obj.get("plan_sha256")) is str and re.fullmatch(r"[a-f0-9]{64}",obj["plan_sha256"])):
            return {"pending_retained":True,"id":obj["id"],"plan_sha256":obj["plan_sha256"]}
    except (OSError,ValueError,TypeError):
        pass
    return {"pending_retained":True,"pending_pointer_unqualified":True}


def execute(*,physical_floor,expected_pending_digest=None):
    """Fixed entry caller supplies the approved target and exact resume digest."""
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            with packaged() as lifecycle:
                result=lifecycle.run(physical_floor=physical_floor,
                    expected_pending_digest=expected_pending_digest,timeout=275)
        code=0
    except Exception as error:
        result={"format":"viomi-floor-switch-release-v1","outcome":"refused_or_interrupted",
                "error_type":type(error).__name__,"failed_stage":failure_stage(error),
                **pending_status()}
        code=2
    print(json.dumps({**result,"source_commit":SOURCE_COMMIT,
                      "navigation_authorized":False,"cleaning_started":False,
                      "private_map_bytes_exported":False},allow_nan=False),flush=True)
    return code


if __name__=="__main__":
    # This particular pinned entry is ONLY the first upper-floor switch.
    # No generic user arguments, resume of unknown pending or auto-cleaning.
    raise SystemExit(execute(physical_floor="pietro"))

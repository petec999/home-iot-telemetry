#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Isolated local filesystem experiment for the floor-transfer shadow model.

All writes are to a newly created private temporary directory. No caller
can supply a device path, an existing transaction directory or a command.
No robot, network or HA access. The child exits at fsync boundaries;
the parent reconstructs the exact state from files, not a phase counter.
This is process-interruption evidence, not power-loss or firmware proof.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import native_floor_transfer_shadow as shadow_transfer

MARKER=shadow_transfer.MARKER
CATALOGUE=shadow_transfer.CATALOGUE
BUCKETS=("live","staged","old","backup")
FORMAT="viomi-floor-transfer-filesystem-trial-v1"
MAX_FILE=8*1024*1024
MAX_NAMES=8
NAME=re.compile(r"log/(?:carto_slam\.data|resume_data\.info|customer_map_list_path\.plan|scheme_data\.info[0-9]{1,10}|unfinished_carto_slam\.data|unfinished_data\.info)\Z")


def need(ok):
    if not ok:
        raise ValueError("Unqualified isolated filesystem trial")


def check_files(files):
    need(type(files) is dict and 1<=len(files)<=MAX_NAMES and files.get(MARKER)==b"")
    need(all(type(k) is str and (k==MARKER or NAME.fullmatch(k))
             and type(v) is bytes and (k==MARKER or 0<len(v)<=MAX_FILE)
             for k,v in files.items()))


def fingerprints(files):
    return {k:hashlib.sha256(v).hexdigest() for k,v in sorted(files.items())}


def operations(source,target):
    check_files(source);check_files(target)
    need(CATALOGUE in source and CATALOGUE in target)
    need(source[CATALOGUE]!=target[CATALOGUE])
    # Unlike the earlier abstract model, each rename is a separate step.
    # Both original and staged files have been verified before the first move.
    moves=[]
    for name in sorted(set(target)-{MARKER,CATALOGUE}):
        if name in source:
            moves.append(("live","old",name))
        moves.append(("staged","live",name))
    for name in sorted(set(source)-set(target)):
        moves.append(("live","old",name))
    moves.extend((("live","old",CATALOGUE),("staged","live",CATALOGUE)))
    return tuple(moves)


def expected_states(source,target):
    moves=operations(source,target)
    rows=[{"live":dict(source),"staged":{k:v for k,v in target.items() if k!=MARKER},
           "old":{},"backup":dict(source)}]
    for src,dst,name in moves:
        row={k:dict(v) for k,v in rows[-1].items()}
        need(name!=MARKER and name in row[src] and name not in row[dst])
        row[dst][name]=row[src].pop(name)
        rows.append(row)
    need(rows[-1]["live"]==target and not rows[-1]["staged"] and
         rows[-1]["backup"]==source and
         rows[-1]["old"]=={k:v for k,v in source.items() if k!=MARKER})
    return moves,rows


def manifest(source,target):
    return json.dumps({"format":FORMAT,"source":fingerprints(source),
                       "target":fingerprints(target),"moves":operations(source,target)},
                      sort_keys=True,separators=(",",":")).encode("ascii")


def syncdir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def create_file(path,raw):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    syncdir(path.parent)


def read_file(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        before=os.fstat(stream.fileno())
        need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and
             before.st_size<=limit and before.st_mode&0o077==0)
        data=stream.read(limit+1)
        after=os.fstat(stream.fileno())
        need(len(data)==before.st_size and
             (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)
             ==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns))
        need(path.lstat().st_ino==after.st_ino)
    return data


def prepare(root,source,target,initial):
    need(root.is_dir() and not root.is_symlink() and not list(root.iterdir()))
    for bucket in BUCKETS:
        path=root/bucket
        path.mkdir(mode=0o700)
        for part in ("log","config"):
            (path/part).mkdir(mode=0o700)
        for name,value in initial[bucket].items():
            create_file(path/name,value)
        syncdir(path/"log");syncdir(path/"config");syncdir(path)
    create_file(root/"plan.json",manifest(source,target))
    syncdir(root)


def observe(root,source,target):
    need(root.is_dir() and not root.is_symlink() and
         set(x.name for x in root.iterdir())==set(BUCKETS)|{"plan.json"})
    need(read_file(root/"plan.json",16384)==manifest(source,target))
    row={}
    for bucket in BUCKETS:
        path=root/bucket
        need(path.is_dir() and not path.is_symlink() and
             set(x.name for x in path.iterdir())=={"log","config"})
        found={}
        for part in ("log","config"):
            directory=path/part
            need(directory.is_dir() and not directory.is_symlink())
            for p in directory.iterdir():
                name=part+"/"+p.name
                need(name==MARKER or NAME.fullmatch(name))
                need(len(found)<MAX_NAMES)
                found[name]=read_file(p,MAX_FILE)
        row[bucket]=found
    return row


def position(root,source,target,rows):
    actual=observe(root,source,target)
    matches=[i for i,row in enumerate(rows) if row==actual]
    need(len(matches)==1)
    return matches[0]


def rename_one(root,move):
    src,dst,name=move
    need(name!=MARKER and src in BUCKETS and dst in BUCKETS and
         src!="backup" and dst!="backup" and NAME.fullmatch(name))
    a,b=root/src/name,root/dst/name
    need(a.is_file() and not a.is_symlink() and not b.exists() and not b.is_symlink())
    os.rename(a,b)
    # All bucket directories reside in the same private filesystem.
    syncdir(a.parent);syncdir(b.parent)


def child_until(root,source,target,moves,rows,stop):
    """Run a separate process and terminate at a durable operation boundary."""
    need(hasattr(os,"fork") and 0<=stop<=len(moves))
    pid=os.fork()
    if pid==0:
        try:
            start=position(root,source,target,rows)
            need(start<=stop)
            for i in range(start,stop):
                rename_one(root,moves[i])
                need(position(root,source,target,rows)==i+1)
            os._exit(73)  # deliberate abrupt process exit, no cleanup handlers
        except BaseException:
            os._exit(74)
    _,status=os.waitpid(pid,0)
    need(os.WIFEXITED(status) and os.WEXITSTATUS(status)==73)


def refused(root,source,target,rows):
    try:
        position(root,source,target,rows)
    except (ValueError,OSError):
        return True
    return False


def simulate(source,target):
    # Reject unexpected path names before allocating any temporary files.
    moves,rows=expected_states(source,target)
    tested=0;refusals=0
    for cut in range(len(rows)):
        with tempfile.TemporaryDirectory(prefix="viomi-fs-shadow-") as work:
            root=Path(work)
            prepare(root,source,target,rows[0])
            need(position(root,source,target,rows)==0)
            child_until(root,source,target,moves,rows,cut)
            need(position(root,source,target,rows)==cut)
            child_until(root,source,target,moves,rows,len(moves))
            need(position(root,source,target,rows)==len(moves))
            final=observe(root,source,target)
            need(final["live"]==target and final["backup"]==source)
            need(final["old"]=={k:v for k,v in source.items() if k!=MARKER})
            tested+=1
    # Deliberately invalidate the journal, backup, inventory and staged bytes.
    # Each fault uses an independent scratch directory, never real archives.
    for bucket,name in (("backup",CATALOGUE),("staged",CATALOGUE),("live",CATALOGUE),
                        ("extra",None),("plan",None),("symlink",None),("hardlink",None)):
        with tempfile.TemporaryDirectory(prefix="viomi-fs-refusal-") as work:
            root=Path(work)
            prepare(root,source,target,rows[0])
            if bucket=="extra":
                create_file(root/"live/log/unexpected",b"x")
            elif bucket=="plan":
                (root/"plan.json").write_bytes(b"{}")
            elif bucket=="symlink":
                p=root/"staged"/CATALOGUE
                p.unlink();p.symlink_to(root/"backup"/CATALOGUE)
            elif bucket=="hardlink":
                p=root/"staged"/CATALOGUE
                p.unlink();os.link(root/"backup"/CATALOGUE,p)
            else:
                p=root/bucket/name
                p.write_bytes(p.read_bytes()+b"\x00")
            need(refused(root,source,target,rows))
            refusals+=1
    return {"actual_local_rename_steps":len(moves),
            "abrupt_process_exit_boundaries_recovered":tested,
            "independent_process_runs":tested*2,
            "invalid_filesystem_states_refused":refusals,
            "source_backup_byte_exact":True,"target_byte_exact":True,
            "all_displaced_source_members_quarantined":True,
            "marker_never_moved":True,"catalogue_published_last":True,
            "file_and_directory_fsync_used":True,
            "power_loss_durability_verified":False,
            "device_filesystem_tested":False,"writer_isolation_verified":False,
            "divergent_source_boot_qualified":False}


def main():
    flags={"format":FORMAT,"diagnostic_only":True,"local_scratch_only":True,
           "firmware_map_write_authorized":False,"navigation_authorized":False,
           "restore_authorized":False,"room_cleaning_authorized":False,
           "robot_commands":0,"ssh_connections":0,"robot_file_writes":0,
           "ha_config_writes":0,"private_bytes_exported":False}
    try:
        import native_mrpt
        result=shadow_transfer.run(native_mrpt,simulator=simulate)
        code=0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ImportError):
        result={"outcome":"refused","reason":"isolated_filesystem_trial_failed"}
        code=2
    print(json.dumps({**result,**flags},allow_nan=False))
    return code


if __name__=="__main__":
    raise SystemExit(main())

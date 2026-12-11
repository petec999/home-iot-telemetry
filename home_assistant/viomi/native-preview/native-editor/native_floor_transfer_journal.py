#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Durable private HA journal primitives for the future native floor switch.

No device transport, service operations, map installation or boot authority.
A reviewed caller must supply a fresh authenticated capture, both pinned
archives, and hold the existing exclusive floor-control lock. Preparation
stores the original ZIP and strict target ZIP, never rewrites those archives.
The immutable pending pointer is published only after byte-level readback
and fsync; an unrecognized or partial journal must fail closed.
The legacy Floor Control recovery must reject this distinct journal format.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import stat

import native_floor_transfer_shadow as transfer
import native_floor_transfer_fs_trial as fs
import native_rename_preflight as preflight
import native_rename_checkpoint_shadow as shadow

FORMAT="viomi-floor-transfer-journal-v1"
POINTER="viomi-floor-transfer-pending-v1"
ID=re.compile(r"[0-9a-f]{24}\Z")
SHA=re.compile(r"[a-f0-9]{64}\Z")
MAX_PLAN=32768
MAX_POINTER=4096
MAX_ZIP=preflight.MAX_ARCHIVE
MEMBERS=frozenset(("source.zip","target.zip","plan.json"))
LABELS=frozenset(shadow.LABELS)


def need(ok):
    if not ok:
        raise ValueError("Unqualified private floor transfer journal")


def canonical(doc):
    return json.dumps(doc,sort_keys=True,separators=(",",":"),
                      ensure_ascii=True,allow_nan=False).encode("ascii")


def parse(raw):
    obj=json.loads(raw,object_pairs_hook=preflight._pairs,
                   parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    need(type(obj) is dict and canonical(obj)==raw)
    return obj


def private_dir(path):
    need(isinstance(path,Path) and path.is_absolute())
    st=path.lstat()
    need(stat.S_ISDIR(st.st_mode) and not path.is_symlink() and
         path.resolve(strict=True)==path and st.st_mode&0o077==0)


def valid_id(value):
    need(type(value) is str and ID.fullmatch(value))
    return value


def valid_sha(value):
    need(type(value) is str and SHA.fullmatch(value))
    return value


def plan_doc(txid,source_raw,target_raw,source,target,source_label,target_label,
             target_sha):
    valid_id(txid);valid_sha(target_sha)
    need({source_label,target_label}==LABELS and source_label!=target_label and
         type(source_raw) is bytes and type(target_raw) is bytes and
         0<len(source_raw)<=MAX_ZIP and 0<len(target_raw)<=MAX_ZIP)
    need(shadow.sha(target_raw)==target_sha)
    moves,rows=fs.expected_states(source,target)
    need(len(moves)<=12 and len(rows)==len(moves)+1)
    return {"format":FORMAT,"id":txid,
            "source_label":source_label,"target_label":target_label,
            "source_zip_sha256":shadow.sha(source_raw),
            "target_zip_sha256":target_sha,
            "source_members":fs.fingerprints(source),
            "target_members":fs.fingerprints(target),
            "remote_stage_name":".viomi-floor-txn-"+txid,
            "moves":[list(m) for m in moves],
            "divergent_source_boot_authorized":False,
            "navigation_authorized":False}


@contextlib.contextmanager
def locked(root):
    """Reuse the existing exclusive Floor Control lock; never create a new lock."""
    root=Path(root)
    # Accept only the documented HA /config root alias, not arbitrary
    # symlinked descendants; synthetic fixtures use canonical temp paths.
    if root==shadow.FLOORS:
        root=Path('/config').resolve(strict=True)/root.relative_to('/config')
    private_dir(root)
    path=root/"lock"
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and
             path.lstat().st_ino==s.st_ino)
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        journal=_Journal(root,fd)
        try:
            yield journal
        finally:
            journal._active=False
    finally:
        os.close(fd)


class _Journal:
    """Trusted internal caller; operations are scoped to locked()."""
    def __init__(self,root,fd):
        self.root=root
        self._fd=fd
        self._active=True

    def _check(self):
        need(self._active)
        st=os.fstat(self._fd)
        need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and
             (self.root/"lock").lstat().st_ino==st.st_ino)

    def path(self,txid):
        self._check()
        return self.root/("transfer-journal-"+valid_id(txid))

    def verify(self,txid,*,references_raw,source_label,target_label,target_sha,
               mrpt):
        folder=self.path(txid)
        private_dir(folder)
        need({p.name for p in folder.iterdir()}==MEMBERS)
        raw=fs.read_file(folder/"plan.json",MAX_PLAN)
        saved=parse(raw)
        source_raw=fs.read_file(folder/"source.zip",MAX_ZIP)
        target_raw=fs.read_file(folder/"target.zip",MAX_ZIP)
        need(type(references_raw) is dict and set(references_raw)==LABELS and
             target_raw==references_raw[target_label])
        references={k:preflight.archive_files(v) for k,v in references_raw.items()}
        observed=preflight.archive_files(source_raw)
        source,target,found,dest,delta,unfinished=transfer.qualify(references,observed,mrpt)
        need((found,dest)==(source_label,target_label))
        expected=plan_doc(txid,source_raw,target_raw,source,target,
                          source_label,target_label,target_sha)
        need(saved==expected)
        return {"plan":expected,"plan_sha256":shadow.sha(raw),
                "source":source,"target":target,
                "scheme_vs_finished_changed_cells":delta,
                "scheme_vs_unfinished_changed_cells":unfinished}

    def prepare(self,source_raw,*,references_raw,pins,source_label,target_label,
                mrpt):
        """Create a durable evidence bundle, WITHOUT arming or moving anything.

        The caller is responsible for a fresh double read and physical floor
        checks. A stored archive by itself is not evidence of current bytes.
        Both owner pins are independently checked here and at arming.
        """
        self._check()
        need(not (self.root/"pending.json").exists() and
             not (self.root/"pending.json").is_symlink())
        need(type(references_raw) is dict and set(references_raw)==LABELS and
             type(pins) is dict and set(pins)==LABELS and
             {source_label,target_label}==LABELS)
        for label in LABELS:
            need(shadow.sha(references_raw[label])==valid_sha(pins[label]))
        references={k:preflight.archive_files(v) for k,v in references_raw.items()}
        observed=preflight.archive_files(source_raw)
        source,target,found,dest,_,_=transfer.qualify(references,observed,mrpt)
        need((found,dest)==(source_label,target_label))
        txid=secrets.token_hex(12)
        folder=self.path(txid)
        target_raw=references_raw[target_label]
        expected=plan_doc(txid,source_raw,target_raw,source,target,
                          source_label,target_label,pins[target_label])
        folder.mkdir(mode=0o700)
        fs.syncdir(self.root)
        # Keep an incomplete orphan folder on error. No pending pointer and
        # no device action may follow an incomplete preparation.
        fs.create_file(folder/"source.zip",source_raw)
        fs.create_file(folder/"target.zip",target_raw)
        fs.create_file(folder/"plan.json",canonical(expected))
        fs.syncdir(folder)
        checked=self.verify(txid,references_raw=references_raw,
                            source_label=source_label,target_label=target_label,
                            target_sha=pins[target_label],mrpt=mrpt)
        return {"id":txid,"plan_sha256":checked["plan_sha256"],
                "source_members":len(checked["source"]),
                "target_members":len(checked["target"]),
                "source_backup_verified":True,"strict_target_verified":True,
                "pending_armed":False,"device_write_authorized":False}

    def arm(self,txid,*,references_raw,pins,source_label,target_label,
            expected_plan_sha,mrpt):
        """Publish the legacy-blocking pending pointer atomically.

        This does NOT authorize service isolation or any device write.
        The real executor must independently prove fresh source equality,
        correct physical floor, stationary state, and owner approval before
        performing either. No automatic clear or divergent rollback exists.
        """
        need(type(pins) is dict and type(references_raw) is dict and
             set(pins)==set(references_raw)==LABELS)
        for label in LABELS:
            need(shadow.sha(references_raw[label])==valid_sha(pins[label]))
        checked=self.verify(txid,references_raw=references_raw,
                            source_label=source_label,target_label=target_label,
                            target_sha=pins[target_label],mrpt=mrpt)
        need(checked["plan_sha256"]==valid_sha(expected_plan_sha))
        pointer=canonical({"format":POINTER,"id":txid,
                           "plan_sha256":expected_plan_sha})
        dest=self.root/"pending.json"
        need(not dest.exists() and not dest.is_symlink())
        tmp=self.root/(".transfer-pending-"+secrets.token_hex(12))
        fs.create_file(tmp,pointer)
        # Publish fully flushed bytes without overwrite. If interrupted after
        # the link, legacy sees pending and refuses; an extra link is treated
        # as unqualified until an operator reviews it. Never clear blindly.
        try:
            os.link(tmp,dest,follow_symlinks=False)
            fs.syncdir(self.root)
        finally:
            tmp.unlink()
            fs.syncdir(self.root)
        need(fs.read_file(dest,MAX_POINTER)==pointer)
        return {"pending_armed":True,"plan_sha256":expected_plan_sha,
                "device_write_authorized":False}

    def open_pending(self,*,references_raw,pins,source_label,target_label,mrpt):
        need(type(pins) is dict and type(references_raw) is dict and
             set(pins)==set(references_raw)==LABELS)
        for label in LABELS:
            need(shadow.sha(references_raw[label])==valid_sha(pins[label]))
        self._check()
        pointer=parse(fs.read_file(self.root/"pending.json",MAX_POINTER))
        need(set(pointer)=={"format","id","plan_sha256"} and pointer["format"]==POINTER)
        checked=self.verify(valid_id(pointer["id"]),references_raw=references_raw,
                            source_label=source_label,target_label=target_label,
                            target_sha=pins[target_label],mrpt=mrpt)
        need(checked["plan_sha256"]==valid_sha(pointer["plan_sha256"]))
        return checked


def classify(checked,observed):
    """Readback from an independently isolated device, never from a phase counter.

    The caller must supply the complete exact live/staged/old inventories.
    The immutable HA backup is separately verified by open_pending().
    A matching prefix is merely a recovery candidate, not permission to move
    files or boot a mixed checkpoint. No caller-supplied path is executed.
    """
    need(type(observed) is dict and set(observed)=={"live","staged","old"})
    moves,rows=fs.expected_states(checked["source"],checked["target"])
    hits=[i for i,row in enumerate(rows)
          if all(observed[k]==row[k] for k in observed)]
    need(len(hits)==1)
    i=hits[0]
    return {"matched_prefix":i,"move_count":len(moves),
            "all_target_members_verified":i==len(moves),
            "next_move":None if i==len(moves) else moves[i],
            "source_backup_verified":True,
            "device_write_authorized":False,
            "boot_authorized":False,"navigation_authorized":False}


# Deliberately no command-line entrypoint, transport, automatic pending removal,
# service controls, firmware writer or authorization to boot.

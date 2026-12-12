#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded synthetic-file trial on the Viomi storage mount.

This is NOT a map writer. The only writable paths are fixed synthetic
members beneath a newly created, randomly named private scratch directory
on /mnt/UDISK. Never touch log/, config/, services, boot links or real maps.
Verify each phase by a separate authenticated readback to HA; no remote
sha256sum or stat required. No restart, isolation, movement or real restore.
Run only with specific owner approval for these temporary device writes.
"""
from __future__ import annotations

import contextlib
import fcntl
import io
import json
from pathlib import Path
import re
import secrets
import shlex
import tarfile
import tempfile

import compare_current_saved_floor as prior
import observe_floor_storage_compat as compat

FORMAT="viomi-synthetic-storage-trial-v1"
ROOT="/mnt/UDISK"
NONCE=re.compile(r"[0-9a-f]{24}\Z")
LIMIT=64*1024
OLD={"active/a.bin":b"old-a\n","active/catalog.bin":b"old-catalog\n",
     "active/extra.bin":b"old-extra\n"}
NEW={"incoming/a.bin":bytes(range(256))*4,
     "incoming/catalog.bin":b"synthetic-new-catalog\x00\xff\n"}
BACKUP={"backup/"+k.split("/")[-1]:v for k,v in OLD.items()}
STATES=(
    {**OLD,**NEW,**BACKUP},
    {"active/catalog.bin":OLD["active/catalog.bin"],
     "active/extra.bin":OLD["active/extra.bin"],
     "old/a.bin":OLD["active/a.bin"],**NEW,**BACKUP},
    {"active/a.bin":NEW["incoming/a.bin"],
     "active/catalog.bin":OLD["active/catalog.bin"],
     "active/extra.bin":OLD["active/extra.bin"],
     "old/a.bin":OLD["active/a.bin"],
     "incoming/catalog.bin":NEW["incoming/catalog.bin"],**BACKUP},
    {"active/a.bin":NEW["incoming/a.bin"],
     "old/a.bin":OLD["active/a.bin"],
     "old/extra.bin":OLD["active/extra.bin"],
     "old/catalog.bin":OLD["active/catalog.bin"],
     "active/catalog.bin":NEW["incoming/catalog.bin"],**BACKUP},
)
DIRS=("active","incoming","old","backup")
NAMES=("a.bin","catalog.bin","extra.bin")


def need(ok):
    if not ok:
        raise ValueError("Unqualified synthetic storage trial")


def directory(nonce):
    need(type(nonce) is str and NONCE.fullmatch(nonce))
    return ROOT+"/.viomi-fs-trial-"+nonce


def guard(mac,nonce):
    need(type(mac) is str and compat.MAC.fullmatch(mac))
    path=directory(nonce)
    return ("set -eu\nLC_ALL=C; export LC_ALL\numask 077\n"
            "[ \"$(id -u)\" = 0 ]\n"
            "[ \"$(cat /sys/class/net/wlan0/address)\" = "+shlex.quote(mac)+" ]\n"
            "[ -d /mnt/UDISK ] && [ ! -L /mnt/UDISK ]\n"
            "d="+shlex.quote(path)+"\n")


def enter(mac,nonce):
    return guard(mac,nonce)+"""[ -d "$d" ] && [ ! -L "$d" ]
cd "$d"
for p in active incoming old backup; do
    [ -d "$p" ] && [ ! -L "$p" ]
done
"""


def tar_input():
    b=io.BytesIO()
    with tarfile.open(fileobj=b,mode="w",format=tarfile.USTAR_FORMAT) as z:
        for path,raw in sorted(NEW.items()):
            # Archive paths cannot address any file outside incoming/.
            info=tarfile.TarInfo(path)
            info.size=len(raw);info.mode=0o600
            z.addfile(info,io.BytesIO(raw))
    raw=b.getvalue()
    need(len(raw)<=LIMIT)
    return raw


def prepare_script(mac,nonce):
    return guard(mac,nonce)+"""for tool in mkdir cp tar chmod sync mv rm rmdir wc; do
    command -v "$tool" >/dev/null 2>&1
done
[ ! -e "$d" ] && [ ! -L "$d" ]
mkdir "$d"
cd "$d"
mkdir active incoming old backup
printf 'old-a\\n' >active/a.bin
printf 'old-catalog\\n' >active/catalog.bin
printf 'old-extra\\n' >active/extra.bin
cp -p active/a.bin backup/a.bin
cp -p active/catalog.bin backup/catalog.bin
cp -p active/extra.bin backup/extra.bin
tar -xf - -C "$d"
[ -f incoming/a.bin ] && [ ! -L incoming/a.bin ]
[ -f incoming/catalog.bin ] && [ ! -L incoming/catalog.bin ]
chmod 600 incoming/a.bin incoming/catalog.bin
sync
printf 'PREPARED\\n'
"""


def phase_script(mac,nonce,phase):
    # All mutations are fixed shell snippets, with no user-controlled path.
    need(type(phase) is int and phase in (1,2,3))
    prefix=enter(mac,nonce)
    checks={
        1: '[ -f active/a.bin ] && [ ! -L active/a.bin ]\n[ ! -e old/a.bin ] && [ ! -L old/a.bin ]\nmv active/a.bin old/a.bin\n',
        2: '[ ! -e active/a.bin ] && [ ! -L active/a.bin ]\n[ -f incoming/a.bin ] && [ ! -L incoming/a.bin ]\nmv -f incoming/a.bin active/a.bin\n',
        3: '''[ -f active/catalog.bin ] && [ ! -L active/catalog.bin ]
[ -f active/extra.bin ] && [ ! -L active/extra.bin ]
[ -f incoming/catalog.bin ] && [ ! -L incoming/catalog.bin ]
[ ! -e old/extra.bin ] && [ ! -L old/extra.bin ]
[ ! -e old/catalog.bin ] && [ ! -L old/catalog.bin ]
mv active/extra.bin old/extra.bin
mv active/catalog.bin old/catalog.bin
mv -f incoming/catalog.bin active/catalog.bin
''',
    }
    return prefix+checks[phase]+"sync\nprintf 'PHASE-%d\\n'\n"%phase


def read_script(mac,nonce):
    # A full fixed-name inventory check before tar. No arbitrary extraction.
    return enter(mac,nonce)+"""set --
for p in ./* ./.[!.]* ./..?*; do
    [ -e "$p" ] || [ -L "$p" ] || continue
    case "$p" in ./active|./incoming|./old|./backup) ;; *) exit 31;; esac
done
for dir in active incoming old backup; do
    for p in "$dir"/* "$dir"/.[!.]* "$dir"/..?*; do
        [ -e "$p" ] || [ -L "$p" ] || continue
        case "$p" in */a.bin|*/catalog.bin|*/extra.bin) ;; *) exit 32;; esac
        [ -f "$p" ] && [ ! -L "$p" ]
        [ "$(wc -c <"$p")" -le 4096 ]
        set -- "$@" "$p"
    done
done
[ "$#" -ge 1 ] && [ "$#" -le 12 ]
tar -cf - "$@"
"""


def readback(raw):
    need(type(raw) is bytes and 1024<=len(raw)<=LIMIT and len(raw)%512==0 and raw.endswith(bytes(1024)))
    allowed={d+"/"+n for d in DIRS for n in NAMES}
    files={}
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as z:
        for member in z:
            need(member.name in allowed and member.name not in files and member.isfile()
                 and not member.issparse() and 0<member.size<=4096)
            stream=z.extractfile(member)
            need(stream is not None)
            files[member.name]=stream.read(member.size+1)
            need(len(files[member.name])==member.size)
        need(not any(raw[z.offset:]))
    need(1<=len(files)<=12)
    return files


def cleanup_script(mac,nonce):
    # Only the exact trial directory and exact names. No recursive deletion,
    # no wildcard removals. Unknown files make rmdir refuse safely.
    return enter(mac,nonce)+"""for dir in active incoming old backup; do
    for n in a.bin catalog.bin extra.bin; do
        p="$dir/$n"
        [ -e "$p" ] || [ -L "$p" ] || continue
        [ -f "$p" ] && [ ! -L "$p" ]
        rm "$p"
    done
    rmdir "$dir"
done
cd /mnt/UDISK
rmdir "$d"
sync
[ ! -e "$d" ] && [ ! -L "$d" ]
printf 'CLEANED\\n'
"""


def run(progress):
    progress["stage"]="reviewed_modules"
    prior.safe_code(prior.WRAPPER,prior.EXPECTED_CAPTURES,250000)
    prior.safe_code(prior.CONTROL,prior.EXPECTED_CONTROL,60000)
    wrapper=prior.load(prior.WRAPPER,"scratch_trial_capture")
    control=prior.load(prior.CONTROL,"scratch_trial_control")
    floors=prior.FLOORS
    need(floors.is_dir() and not floors.is_symlink() and not (floors/"pending.json").exists())
    with tempfile.TemporaryDirectory(prefix="viomi-synthetic-trial-") as work:
        reader=wrapper.load_modules(Path(work))
        with (floors/"lock").open("rb") as lock:
            progress["stage"]="exclusive_floor_lock"
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            need(not (floors/"pending.json").exists())
            progress["stage"]="first_docked_guard"
            control.docked(wrapper);wrapper.docked()
            t=wrapper.ssh_transport(reader)
            mac=wrapper.MAC
            progress["stage"]="fresh_mount_check"
            capabilities=compat.parse(reader.c.execute(
                t.command,compat.QUERY.replace("@MAC@",mac).encode("ascii"),LIMIT,40))
            need(capabilities["same_mount_observed"] and capabilities["ext4_rw_observed"]
                 and capabilities["core_direct_names_available"])
            nonce=secrets.token_hex(12)
            progress["scratch_id"]=nonce
            def command(script,limit=LIMIT):
                return reader.c.execute(t.command,script.encode("ascii"),limit,40)
            def observed(index):
                need(readback(command(read_script(mac,nonce)))==STATES[index])
            progress["stage"]="prepare_synthetic_files"
            progress["scratch_may_exist"]=True
            script=prepare_script(mac,nonce)
            # Same binary-stdin tar transport as the reviewed old floor control.
            raw=reader.c.execute(t.command[:-1]+["sh -c "+shlex.quote(script)],
                                 tar_input(),1024,40)
            need(raw.strip()==b"PREPARED")
            observed(0)
            for phase in (1,2,3):
                progress["stage"]="synthetic_phase_%d"%phase
                need(command(phase_script(mac,nonce,phase),1024).strip()==("PHASE-%d"%phase).encode())
                # Each readback is a separate SSH invocation, so later phases
                # are not inferred merely from successful shell exit codes.
                observed(phase)
            progress["stage"]="cleanup_synthetic_directory"
            need(command(cleanup_script(mac,nonce),1024).strip()==b"CLEANED")
            progress["scratch_may_exist"]=False
            progress["stage"]="second_docked_guard"
            control.docked(wrapper);wrapper.docked()
            need(not (floors/"pending.json").exists())
    return {"outcome":"completed","fresh_docked_guards_passed":2,
            "synthetic_state_readbacks":4,"separate_transfer_phases":3,
            "device_scratch_rename_operations":5,"backup_bytes_preserved":True,
            "staged_target_bytes_verified":True,"catalogue_published_last":True,
            "tar_binary_input_and_readback_verified":True,
            "cp_p_and_mv_f_verified":True,"sync_command_completed":True,
            "scratch_directory_removed":True,"device_scratch_writes_performed":True,
            "device_scratch_trial_passed":True}


def main():
    progress={"stage":"initialization","scratch_may_exist":False}
    flags={"format":FORMAT,"diagnostic_only":True,"synthetic_files_only":True,
           "real_map_file_writes":0,"robot_control_commands":0,"ha_config_writes":0,
           "service_changes":0,"reboots":0,"writer_isolation_verified":False,
           "power_loss_durability_verified":False,"firmware_map_write_authorized":False,
           "navigation_authorized":False,"restore_authorized":False}
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            result=run(progress)
        code=0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,tarfile.TarError) as error:
        # Never blindly retry or delete on error. Keep scratch evidence if
        # preparation or transfer might have started; require separate review.
        result={"outcome":"refused","failed_stage":progress["stage"],
                "error_type":type(error).__name__,
                "scratch_may_remain":progress["scratch_may_exist"],
                "device_scratch_trial_passed":False}
        if progress["scratch_may_exist"]:
            result["scratch_id"]=progress["scratch_id"]
        code=2
    print(json.dumps({**result,**flags},allow_nan=False))
    return code


if __name__=="__main__":
    raise SystemExit(main())

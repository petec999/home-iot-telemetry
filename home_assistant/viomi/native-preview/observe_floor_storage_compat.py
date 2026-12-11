#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Focused read-only BusyBox/storage compatibility probe after preflight V2.

No repeat map capture. No test writes, service changes, robot motion or
mount operations. Report tool availability separately from option support.
The mountinfo check does not claim that rename or power-loss recovery works.
"""
import contextlib
import fcntl
import io
import json
import re
import tempfile
from pathlib import Path

import compare_current_saved_floor as prior

FORMAT="viomi-floor-storage-compat-v1"
ROOT="/mnt/UDISK"
TOOLS=("stat","df","readlink","tar","mv","mkdir","sync","sha256sum",
       "cp","cat","wc","awk","ls","grep","busybox")
# These are command names used by existing reviewed transaction primitives.
# A name or an applet listing alone is not proof of supported options.
CORE=("tar","mv","mkdir","sync","cp","cat","wc","readlink")
BOOT=re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
MAC=re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}\Z")
QUERY=r"""set -eu
LC_ALL=C; export LC_ALL
[ "$(id -u)" = 0 ]
[ "$(cat /sys/class/net/wlan0/address)" = '@MAC@' ]
boot=$(cat /proc/sys/kernel/random/boot_id)
printf 'VIOMI-STORAGE-COMPAT-1\nB\t%s\n' "$boot"
applets=''
if command -v busybox >/dev/null 2>&1; then
    applets=$(busybox --list 2>/dev/null) || applets=''
fi
for p in stat df readlink tar mv mkdir sync sha256sum cp cat wc awk ls grep busybox; do
    direct=0
    listed=0
    if command -v "$p" >/dev/null 2>&1; then direct=1; fi
    if [ -n "$applets" ] && printf '%s\n' "$applets" | grep -Fx "$p" >/dev/null 2>&1; then listed=1; fi
    printf 'T\t%s\t%s\t%s\n' "$p" "$direct" "$listed"
done
for p in /mnt/UDISK /mnt/UDISK/log /mnt/UDISK/config; do
    [ -d "$p" ] && [ ! -L "$p" ]
done
[ -d /mnt ] && [ ! -L /mnt ]
printf 'MI-BEGIN\n'
if [ -r /proc/self/mountinfo ]; then cat /proc/self/mountinfo; else printf 'unavailable\n'; fi
printf 'MI-END\n'
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
printf 'END\t%s\n' "$boot"
"""


def need(ok):
    if not ok:
        raise ValueError("Unqualified storage compatibility observation")


def mount_report(lines):
    if lines==["unavailable"]:
        return {"mountinfo_available":False,"same_mount_observed":False,
                "nested_mount_count":None,"ext4_rw_observed":False}
    need(0<len(lines)<=256)
    records=[]
    ids=set()
    for line in lines:
        left,sep,right=line.partition(" - ")
        a,b=left.split(),right.split()
        need(sep and len(a)>=6 and len(b)==3 and
             all(re.fullmatch(r"[0-9]{1,12}",n) for n in a[:2]) and
             re.fullmatch(r"[0-9]{1,12}:[0-9]{1,12}",a[2]) and
             a[0] not in ids and a[3].startswith("/") and a[4].startswith("/"))
        ids.add(a[0])
        # Linux mountinfo paths use octal escapes. Refuse ambiguous paths
        # under the working tree instead of attempting broad normalization.
        point=a[4]
        need(not any(c in point for c in ("\x00","\n","\r")))
        records.append((a[0],a[2],a[3],point,a[5].split(","),b[0],b[2].split(",")))
    roots=[r for r in records if r[3]==ROOT]
    nested=[r for r in records if r[3].startswith(ROOT+"/")]
    # Every current path and a new staging child must lie on the exact
    # same mount. Reject all existing descendant mounts (incl. bind mounts).
    rw=(len(roots)==1 and roots[0][2]=="/" and roots[0][5]=="ext4"
        and all("rw" in roots[0][i] and "ro" not in roots[0][i] for i in (4,6)))
    return {"mountinfo_available":True,"same_mount_observed":len(roots)==1 and not nested,
            "nested_mount_count":len(nested),"ext4_rw_observed":rw}


def parse(raw):
    need(type(raw) is bytes and 0<len(raw)<=65536)
    lines=raw.decode("ascii").splitlines()
    need(len(lines)>=len(TOOLS)+5 and lines[0]=="VIOMI-STORAGE-COMPAT-1" and
         lines[1].startswith("B\t") and BOOT.fullmatch(lines[1][2:]) and
         lines[-1]=="END\t"+lines[1][2:])
    begin=2+len(TOOLS)
    need(lines[begin]=="MI-BEGIN" and lines[-2]=="MI-END")
    tools={}
    for line in lines[2:begin]:
        a=line.split("\t")
        need(len(a)==4 and a[0]=="T" and a[1] in TOOLS and a[1] not in tools
             and a[2] in ("0","1") and a[3] in ("0","1"))
        tools[a[1]]=(a[2]=="1",a[3]=="1")
    need(set(tools)==set(TOOLS))
    result=mount_report(lines[begin+1:-2])
    return {**result,
            "direct_commands_present":[p for p in TOOLS if tools[p][0]],
            "direct_commands_missing":[p for p in TOOLS if not tools[p][0]],
            "missing_direct_but_listed_busybox_applets":[p for p in TOOLS if not tools[p][0] and tools[p][1]],
            "core_names_available":all(any(tools[p]) for p in CORE),
            "core_direct_names_available":all(tools[p][0] for p in CORE),
            "ha_side_byte_readback_hash_required":True,
            "command_options_verified":False,
            "boot_stable_during_probe":True}


def run(progress):
    progress["stage"]="reviewed_modules"
    prior.safe_code(prior.WRAPPER,prior.EXPECTED_CAPTURES,250000)
    prior.safe_code(prior.CONTROL,prior.EXPECTED_CONTROL,60000)
    wrapper=prior.load(prior.WRAPPER,"storage_compat_capture")
    control=prior.load(prior.CONTROL,"storage_compat_control")
    floors=prior.FLOORS
    need(floors.is_dir() and not floors.is_symlink() and not (floors/"pending.json").exists())
    with tempfile.TemporaryDirectory(prefix="viomi-storage-compat-") as work:
        reader=wrapper.load_modules(Path(work))
        with (floors/"lock").open("rb") as lock:
            progress["stage"]="shared_lock"
            fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
            need(not (floors/"pending.json").exists())
            progress["stage"]="first_docked_guard"
            control.docked(wrapper);wrapper.docked()
            progress["stage"]="authorized_read_only_ssh"
            need(MAC.fullmatch(wrapper.MAC))
            transport=wrapper.ssh_transport(reader)
            raw=reader.c.execute(transport.command,QUERY.replace("@MAC@",wrapper.MAC).encode("ascii"),65536,40)
            progress["stage"]="parse"
            result=parse(raw)
            progress["stage"]="second_docked_guard"
            control.docked(wrapper);wrapper.docked()
            need(not (floors/"pending.json").exists())
    return {"outcome":"completed","fresh_docked_guards_passed":2,
            "map_capture_repeated":False,**result}


def main():
    progress={"stage":"initialization"}
    flags={"format":FORMAT,"diagnostic_only":True,"writer_isolation_verified":False,
           "device_rename_tested":False,"firmware_map_write_authorized":False,
           "restore_authorized":False,"navigation_authorized":False,
           "robot_commands":0,"robot_file_writes":0,"ha_config_writes":0,
           "private_raw_data_in_output":False}
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            result=run(progress)
        code=0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError) as error:
        result={"outcome":"refused","failed_stage":progress["stage"],
                "error_type":type(error).__name__}
        code=2
    print(json.dumps({**result,**flags},allow_nan=False))
    return code


if __name__=="__main__":
    raise SystemExit(main())

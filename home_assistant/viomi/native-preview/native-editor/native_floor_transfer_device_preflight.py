#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only device prerequisites for a future, separately approved floor transfer.

Fresh docked reports, trusted local capture/control code, exact dual-pass
native capture and pinned references. Query filesystem and tool capabilities
without creating any file or changing services. This is not a restore tool,
writer isolation, or permission to operate the robot upstairs.
"""
from __future__ import annotations

import contextlib
import fcntl
import io
import json
from pathlib import Path
import re
import tempfile
import types

import native_floor_transfer_shadow as transfer
import native_rename_checkpoint_shadow as shadow
import native_rename_preflight as preflight

FORMAT="viomi-floor-transfer-device-preflight-v1"
WRAPPER=shadow.ROOT/"viomi-native-ssh-capture.py"
CONTROL=shadow.ROOT/"floor-bridge-control.py"
WRAPPER_SHA={"7719d3aff7976abda5eb4a8be1a8768ea425c621a65b51fce9ae174c9235b4f9",
             "92a581235a7013faa52b82ff5feb959ec560c9e226f9c830a09c1e533240c7a8"}
CONTROL_SHA={"b418101a46c4786f4a06161a5dc8b0d0e68d269bf8bbe0e3217b6bdf80b5d15e"}
MANAGER_SHA="cca3694e4814dcd0ca532ce68633f4d582c13778679673c7f01c7daefa9880aa"
TOOLS=("stat","df","readlink","tar","mv","mkdir","sync","sha256sum")
REQUIRED_TOOLS=set(TOOLS)-{"sha256sum"}
PREFIX="mnt/UDISK/"
MARKER=PREFIX+shadow.MARKER
HINTS={PREFIX+"config/"+s for s in ("followWall-icp-params.ini","map_builder.lua","sparse_pose_graph.lua")}
DIRS={"mnt/UDISK/log":"present","mnt/UDISK/config":"present",
      "data/log":"missing","data/config":"missing"}
MAC=re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}\Z")
BOOT=re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\Z")
REMOTE=r"""set -eu
LC_ALL=C; export LC_ALL
[ "$(id -u)" = 0 ]
[ "$(cat /sys/class/net/wlan0/address)" = '@MAC@' ]
boot=$(cat /proc/sys/kernel/random/boot_id)
printf 'VIOMI-PREFLIGHT-1\nB\t%s\n' "$boot"
for p in stat df readlink tar mv mkdir sync sha256sum; do
  if command -v "$p" >/dev/null 2>&1; then
    printf 'T\t%s\t1\n' "$p"
  else
    printf 'T\t%s\t0\n' "$p"
  fi
done
for p in /mnt/UDISK /mnt/UDISK/log /mnt/UDISK/config; do
  [ -d "$p" ] && [ ! -L "$p" ]
  d=$(stat -c %d "$p")
  printf 'D\t%s\t%s\n' "$p" "$d"
done
awk '$2=="/mnt/UDISK" {print "M\t"$3"\t"$4}' /proc/mounts
printf 'DF-BEGIN\n'
df -kP /mnt/UDISK
printf 'DF-END\n'
[ -f /etc/init.d/robotManager ] && [ ! -L /etc/init.d/robotManager ]
[ "$(wc -c </etc/init.d/robotManager)" -eq 294 ]
links=0
for p in /etc/rc.d/S*robotManager; do
  [ -e "$p" ] || [ -L "$p" ] || continue
  [ "$p" = /etc/rc.d/S90robotManager ] && [ -L "$p" ]
  [ "$(readlink -f "$p")" = "$(readlink -f /etc/init.d/robotManager)" ]
  links=$((links+1))
done
printf 'A\t%s\n' "$links"
printf 'MANAGER-BEGIN\n'
cat /etc/init.d/robotManager
printf '\nMANAGER-END\n'
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
printf 'END\t%s\n' "$boot"
"""


def need(ok):
    if not ok:
        raise ValueError("Unqualified device transfer prerequisites")


def load_reviewed(path,allowed,limit):
    raw=shadow.fixed_file(path,limit)[0]
    need(shadow.sha(raw) in allowed)
    module=types.ModuleType("reviewed_"+path.stem.replace("-","_"))
    module.__file__=str(path)
    exec(compile(raw,str(path),"exec"),module.__dict__)
    return module


def verified_capture(manifest,files):
    need(manifest.get("format")=="viomi-native-readonly-evidence-v1" and
         manifest.get("matching_read_passes")==2 and
         manifest.get("transport")=="authorized-ssh" and
         manifest.get("remote_write_requested") is False)
    entries=manifest.get("files")
    need(type(entries) is dict and type(files) is dict and set(entries)==set(files))
    need(5<=len(files)<=7 and sum(map(len,files.values()))<=preflight.MAX_TOTAL)
    for k,v in files.items():
        need(type(k) is str and preflight.NATIVE_FILE.fullmatch(k) and
             type(v) is bytes and len(v)<=preflight.MAX_MEMBER and
             entries[k]=={"bytes":len(v),"sha256":shadow.sha(v)})
    inv=manifest.get("inventory",{})
    need(inv.get("directories")==DIRS and not inv.get("unrepresentable_candidate_counts") and
         inv.get("candidates")=={k:"regular" for k in set(files)|HINTS})
    need(files.get(MARKER)==b"")
    a=manifest.get("analysis") or {}
    v=a.get("candidate_validation") or {}
    need(a.get("structure_status")=="candidate_parsed" and
         a.get("selected_candidate_root")=="mnt/UDISK" and
         v.get("simulation_eligible") is True and not v.get("simulation_review_flags"))
    return {k[len(PREFIX):]:v for k,v in files.items()}


def parse_probe(raw,required_bytes):
    need(type(raw) is bytes and 0<len(raw)<=16384 and type(required_bytes) is int and required_bytes>0)
    head,sep,manager_tail=raw.partition(b"MANAGER-BEGIN\n")
    need(sep and len(manager_tail)>294)
    manager=manager_tail[:294]
    tail=manager_tail[294:].decode("ascii").splitlines()
    need(shadow.sha(manager)==MANAGER_SHA and len(tail)==3 and tail[0]=="" and tail[1]=="MANAGER-END")
    lines=head.decode("ascii").splitlines()
    need(len(lines)>=17 and lines[0]=="VIOMI-PREFLIGHT-1" and lines[1].startswith("B\t"))
    boot=lines[1][2:]
    need(BOOT.fullmatch(boot) and tail[2]=="END\t"+boot)
    tools={};devices={};mounts=[];autostart=None
    df_start=lines.index("DF-BEGIN")
    df_end=lines.index("DF-END")
    need(2<df_start<df_end and df_end==len(lines)-2)
    for line in lines[2:df_start]+lines[df_end+1:]:
        a=line.split("\t")
        if len(a)==3 and a[0]=="T":
            need(a[1] in TOOLS and a[1] not in tools and a[2] in ("0","1"))
            tools[a[1]]=a[2]=="1"
        elif len(a)==3 and a[0]=="D":
            need(a[1] in ("/mnt/UDISK","/mnt/UDISK/log","/mnt/UDISK/config") and
                 a[1] not in devices and re.fullmatch(r"[0-9]{1,20}",a[2]))
            devices[a[1]]=int(a[2])
        elif len(a)==3 and a[0]=="M":
            need(re.fullmatch(r"[a-zA-Z0-9_+-]{1,24}",a[1]))
            mounts.append((a[1],a[2].split(",")))
        elif len(a)==2 and a[0]=="A":
            need(autostart is None and a[1] in ("0","1"))
            autostart=a[1]=="1"
        else:
            need(False)
    need(set(tools)==set(TOOLS) and len(devices)==3 and autostart is not None)
    # Strictly parse a single POSIX df data row. Do not emit device paths.
    df=lines[df_start+1:df_end]
    need(len(df)==2)
    fields=df[1].split()
    need(len(fields)==6 and fields[-1]=="/mnt/UDISK" and
         all(re.fullmatch(r"[0-9]{1,18}",x) for x in fields[1:4]) and
         re.fullmatch(r"[0-9]{1,3}%",fields[4]))
    total,used,free=map(int,fields[1:4])
    need(0<=free<=total and 0<=used<=total and total>0)
    same_fs=len(set(devices.values()))==1
    rw=len(mounts)==1 and "rw" in mounts[0][1] and "ro" not in mounts[0][1]
    enough=free*1024>=required_bytes
    all_tools=all(tools[k] for k in REQUIRED_TOOLS)
    return {"same_filesystem_observed":same_fs,"mount_read_write_observed":rw,
            "storage_filesystem":mounts[0][0] if len(mounts)==1 else None,
            "free_storage_mib":round(free/1024,1),
            "conservative_required_mib":round(required_bytes/1048576,1),
            "free_space_policy_passed":enough,"required_tool_presence_passed":all_tools,
            "remote_sha256sum_available":tools["sha256sum"],
            "reviewed_robot_manager_matches":True,"normal_autostart_present":autostart,
            "boot_stable_during_probe":True,
            "read_only_prerequisites_passed":same_fs and rw and enough and all_tools and autostart}


def run(mrpt):
    wrapper=load_reviewed(WRAPPER,WRAPPER_SHA,250000)
    control=load_reviewed(CONTROL,CONTROL_SHA,60000)
    floors=shadow.FLOORS
    need(floors.is_dir() and not floors.is_symlink() and not (floors/"pending.json").exists())
    with tempfile.TemporaryDirectory(prefix="viomi-device-preflight-") as work:
        reader=wrapper.load_modules(Path(work))
        with (floors/"lock").open("rb") as lock:
            fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
            need(not (floors/"pending.json").exists())
            pin_read=shadow.fixed_file(shadow.PINS,4096,private=True)
            pins=shadow.source_pins(pin_read[0]); refs={}; raw_refs={}
            for label in shadow.LABELS:
                path=floors/(label+".zip")
                raw_refs[label]=shadow.fixed_file(path,preflight.MAX_ARCHIVE)
                need(shadow.sha(raw_refs[label][0])==pins[label]["archive_sha256"])
                refs[label]=preflight.archive_files(raw_refs[label][0])
                # Keep the existing stricter production archive validator.
                a,b=control.read_saved(reader,floors,label)
                need(verified_capture(a,b)==refs[label])
            control.docked(wrapper);wrapper.docked()
            t=wrapper.ssh_transport(reader)
            live,files=reader.c.collect(t,"parter")
            current=verified_capture(live,files)
            source,target,label,destination,delta,unfinished=transfer.qualify(refs,current,mrpt)
            # Original device files, staged target and explicit 16 MiB margin.
            reserve=sum(map(len,source.values()))+sum(map(len,target.values()))+16*1048576
            need(MAC.fullmatch(wrapper.MAC))
            query=REMOTE.replace("@MAC@",wrapper.MAC).encode("ascii")
            probe=reader.c.execute(t.command,query,16384,40)
            result=parse_probe(probe,reserve)
            control.docked(wrapper);wrapper.docked()
            need(shadow.fixed_file(shadow.PINS,4096,private=True)==pin_read and
                 all(shadow.fixed_file(floors/(k+".zip"),preflight.MAX_ARCHIVE)==v
                     for k,v in raw_refs.items()) and not (floors/"pending.json").exists())
    return {"outcome":"completed","fresh_docked_guards_passed":2,
            "fresh_double_read_capture":True,"source_archive_candidate":label,
            "hypothetical_target":destination,"source_member_count":len(source),
            "target_member_count":len(target),"scheme_vs_finished_changed_cells":delta,
            "scheme_vs_unfinished_changed_cells":unfinished,"strict_target_qualified":True,
            "owner_pinned_reference_count":2,"original_archives_unchanged":True,**result}


def main():
    flags={"format":FORMAT,"diagnostic_only":True,"physical_floor_confirmed":False,
           "firmware_map_write_authorized":False,"writer_isolation_verified":False,
           "device_rename_or_power_loss_tested":False,"navigation_authorized":False,
           "restore_authorized":False,"room_cleaning_authorized":False,
           "robot_commands":0,"robot_file_writes":0,"ha_config_writes":0,
           "private_bytes_exported":False}
    try:
        import native_mrpt
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            result=run(native_mrpt)
        code=0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,ImportError) as error:
        result={"outcome":"refused","reason":"device_read_only_preflight_unqualified",
                "error_type":type(error).__name__}
        code=2
    print(json.dumps({**result,**flags},allow_nan=False))
    return code


if __name__=="__main__":
    raise SystemExit(main())

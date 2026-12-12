#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only normal-mode service and native-file stability diagnostic.

Separate from the strict service/restore preflight: accept a complete
unfinished pair as observational data only. No robot control, service
changes, writes, reboot, MQTT or navigation authorization. Two fixed
read-only SSH samples, fresh docked guards and existing shared floor lock.
Process stability is NOT proof of writer isolation.
"""
from __future__ import annotations

from collections import Counter
import contextlib
import fcntl
import hashlib
import io
import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path
import time

import compare_current_saved_floor as prior
import normal_probe_transport as transport

FORMAT = "viomi-normal-checkpoint-service-observation-v1"
LOG = "mnt/UDISK/log/"
FINISHED = frozenset(LOG+n for n in ("carto_slam.data","resume_data.info","customer_map_list_path.plan"))
UNFINISHED = frozenset(LOG+n for n in ("unfinished_carto_slam.data","unfinished_data.info"))
MARKER = "mnt/UDISK/config/memory_map_specail.ini"
MANAGER = "etc/init.d/robotManager"
MANAGER_SHA = "cca3694e4814dcd0ca532ce68633f4d582c13778679673c7f01c7daefa9880aa"
SCHEME = re.compile(r"mnt/UDISK/log/scheme_data\.info[1-9][0-9]{0,9}\Z")
WATCHED = ("Monitor","RobotApp","AuxCtrl","everest-server","upgrade","log-server")
MAX_BYTES = 18*1024*1024
MAX_REPLY = MAX_BYTES+128*1024
SAMPLE_GAP = 8

REMOTE = r"""set -eu
LC_ALL=C; export LC_ALL
cd /
[ "$(id -u)" = 0 ]
[ "$(cat sys/class/net/wlan0/address)" = '@MAC@' ]
boot=$(cat proc/sys/kernel/random/boot_id)
printf 'VIOMI-NORMAL-1\nB\t%s\n' "$boot"
for d in mnt/UDISK mnt/UDISK/log mnt/UDISK/config etc/init.d etc/rc.d; do
    [ -d "$d" ] && [ ! -L "$d" ]
done
for d in data/log data/config; do
    [ ! -e "$d" ] && [ ! -L "$d" ]
done
[ -f etc/init.d/robotManager ] && [ ! -L etc/init.d/robotManager ]
links=0
for p in etc/rc.d/S*robotManager; do
    [ -e "$p" ] || [ -L "$p" ] || continue
    [ "$p" = etc/rc.d/S90robotManager ] && [ -L "$p" ]
    [ "$(readlink -f "$p")" = "$(readlink -f etc/init.d/robotManager)" ]
    links=$((links+1))
done
[ "$links" -le 1 ]
printf 'A\t%s\n' "$links"
set -- mnt/UDISK/log/carto_slam.data mnt/UDISK/log/resume_data.info mnt/UDISK/log/customer_map_list_path.plan mnt/UDISK/config/memory_map_specail.ini etc/init.d/robotManager
count=0
for p in mnt/UDISK/log/scheme_data.info*; do
    [ -e "$p" ] || [ -L "$p" ] || continue
    n=${p##*/scheme_data.info}
    case "$n" in ''|0*|*[!0-9]*) exit 31;; esac
    [ "${#n}" -le 10 ]
    count=$((count+1))
    set -- "$@" "$p"
done
[ "$count" -eq 1 ]
if [ -e mnt/UDISK/log/unfinished_carto_slam.data ] || [ -L mnt/UDISK/log/unfinished_carto_slam.data ] ||
   [ -e mnt/UDISK/log/unfinished_data.info ] || [ -L mnt/UDISK/log/unfinished_data.info ]; then
    set -- "$@" mnt/UDISK/log/unfinished_carto_slam.data mnt/UDISK/log/unfinished_data.info
fi
total=0
for p in "$@"; do
    [ -f "$p" ] && [ ! -L "$p" ]
    size=$(wc -c < "$p")
    [ "$size" -le 4194304 ]
    total=$((total+size))
    [ "$total" -le 18874368 ]
    printf 'F\t%s\t%s\n' "$p" "$size"
done
for d in mnt/UDISK/log mnt/UDISK/config; do
    for p in "$d"/* "$d"/.[!.]* "$d"/..?*; do
        [ -e "$p" ] || [ -L "$p" ] || continue
        case "$p" in
            mnt/UDISK/config/followWall-icp-params.ini|mnt/UDISK/config/map_builder.lua|mnt/UDISK/config/sparse_pose_graph.lua)
                [ -f "$p" ] && [ ! -L "$p" ]; continue;;
        esac
        found=0
        for expected in "$@"; do
            if [ "$p" = "$expected" ]; then found=1; break; fi
        done
        [ "$found" -eq 0 ] || continue
        n=${p##*/}
        if printf '%s\n' "$n" | grep -Eiq 'map|slam|scheme|reloca|grid|pose|plan|room|wall|resume|unfinished'; then
            exit 32
        fi
    done
done
for p in proc/[0-9]*/comm; do
    [ -r "$p" ]
    n=$(cat "$p" 2>/dev/null)
    case "$n" in Monitor|RobotApp|AuxCtrl|everest-server|upgrade|log-server)
        dir=${p%/comm}; pid=${dir##*/}
        st=$(cat "$dir/stat" 2>/dev/null)
        rest=${st##*) }
        [ "$rest" != "$st" ]
        (
            set -- $rest
            [ "$#" -ge 20 ]
            state=$1; parent=$2
            shift 19
            [ "$(cat "$p" 2>/dev/null)" = "$n" ]
            printf 'P\t%s\t%s\t%s\t%s\t%s\n' "$n" "$pid" "$1" "$parent" "$state"
        )
    ;; esac
done
printf 'END\n'
tar -cf - "$@"
[ "$(cat proc/sys/kernel/random/boot_id)" = "$boot" ]
printf '\nVIOMI-NORMAL-END\t%s\n' "$boot"
"""


def need(ok):
    if not ok:
        raise ValueError("Unqualified normal checkpoint service observation")


def script(mac):
    need(type(mac) is str and transport.MAC.fullmatch(mac))
    result=REMOTE.replace("@MAC@",mac.lower()).encode("ascii")
    need(len(result)<=4096)
    return result


def allowed_inventory(keys):
    schemes = {k for k in keys if SCHEME.fullmatch(k)}
    required = FINISHED | {MARKER, MANAGER} | schemes
    return len(schemes)==1 and keys in (required,required|UNFINISHED)


def parse(raw):
    need(type(raw) is bytes and 0<len(raw)<=MAX_REPLY)
    header,sep,payload=raw.partition(b"END\n")
    need(sep and len(header)<=8192)
    lines=header.decode("ascii").splitlines()
    need(len(lines)>=3 and lines[0]=="VIOMI-NORMAL-1" and
         lines[1].startswith("B\t") and transport.BOOT.fullmatch(lines[1][2:]) and
         lines[2] in ("A\t0","A\t1"))
    boot=lines[1][2:]
    trailer=("\nVIOMI-NORMAL-END\t"+boot+"\n").encode("ascii")
    need(payload.endswith(trailer))
    payload=payload[:-len(trailer)]
    need(len(payload)>=1024 and len(payload)%512==0 and payload.endswith(bytes(1024)))
    sizes={}; processes=[]; pids=set()
    for line in lines[3:]:
        fields=line.split("\t")
        if fields[0]=="F":
            need(len(fields)==3)
            _,name,n=fields
            need(name not in sizes and (name in FINISHED|UNFINISHED|{MARKER,MANAGER}
                 or SCHEME.fullmatch(name)) and re.fullmatch(r"0|[1-9][0-9]{0,6}",n))
            size=int(n)
            need(0<=size<=4*1024*1024 and (size>0 or name==MARKER))
            sizes[name]=size
        elif fields[0]=="P":
            need(len(fields)==6)
            _,name,pid,ticks,parent,state=fields
            need(name in WATCHED and all(re.fullmatch(r"[1-9][0-9]{0,15}",v)
                 for v in (pid,ticks,parent)) and state in ("R","S","D","T","t","Z","X","x","I","W","P")
                 and pid not in pids and len(processes)<32)
            pids.add(pid);processes.append((name,int(pid),int(ticks),int(parent),state))
        else:
            need(False)
    need(allowed_inventory(set(sizes)) and sum(sizes.values())<=MAX_BYTES)
    files={}
    with tarfile.open(fileobj=io.BytesIO(payload),mode="r:") as archive:
        for member in archive:
            need(member.name in sizes and member.name not in files and
                 member.isfile() and not member.issparse() and member.size==sizes[member.name])
            stream=archive.extractfile(member)
            need(stream is not None)
            data=stream.read(member.size+1)
            need(len(data)==member.size)
            files[member.name]=(len(data),hashlib.sha256(data).hexdigest())
        need(not any(payload[archive.offset:]))
    need(set(files)==set(sizes))
    return {"boot":boot,"autostart":lines[2]=="A\t1","processes":sorted(processes),"files":files}


def report(first,second,gap):
    need(8<=gap<=120)
    def topology(probe):
        counts=Counter(p[0] for p in probe["processes"])
        exact=all(counts[n]==1 for n in WATCHED)
        by={p[0]:p for p in probe["processes"]}
        normal=(exact and probe["autostart"] and by["Monitor"][3]==1
                and all(by[n][3]==by["Monitor"][1] and by[n][2]>=by["Monitor"][2]
                        for n in WATCHED if n!="Monitor")
                and all(p[4] in ("R","S") for p in probe["processes"])
                and by["upgrade"][4]=="S")
        return {"counts":{n:counts[n] for n in WATCHED},"normal":bool(normal),
                "manager_reference_matches":probe["files"].get(MANAGER)==(294,MANAGER_SHA)}
    a,b=topology(first),topology(second)
    identities=lambda p: [x[:4] for x in p["processes"]]
    stable=first["files"]==second["files"]
    same_boot=first["boot"]==second["boot"]
    same_processes=identities(first)==identities(second)
    return {"format":FORMAT,"outcome":"completed","diagnostic_only":True,
            "samples":2,"sample_gap_seconds":round(gap,2),
            "first":a,"second":b,"same_boot":same_boot,
            "same_process_identities":same_processes,
            "same_file_inventory":first["files"].keys()==second["files"].keys(),
            "same_file_fingerprints":stable,"native_member_count_first":len(first["files"])-1,
            "native_member_count_second":len(second["files"])-1,
            "unfinished_pair_present":UNFINISHED<=second["files"].keys(),
            "normal_service_layout_observed":a["normal"] and b["normal"] and
                a["manager_reference_matches"] and b["manager_reference_matches"] and
                same_boot and same_processes and stable,
            "writer_isolation_verified":False,"full_writer_isolation_verified":False,
            "physical_floor_confirmed":False,"firmware_map_write_authorized":False,
            "navigation_authorized":False,"persistence_verified":False,
            "restore_authorized":False,"robot_control_commands":0,"robot_file_writes":0,
            "ha_config_writes":0,"private_raw_data_in_output":False}


def run():
    prior.safe_code(prior.WRAPPER,prior.EXPECTED_CAPTURES,250000)
    prior.safe_code(prior.CONTROL,prior.EXPECTED_CONTROL,60000)
    floors=prior.FLOORS
    need(floors.is_dir() and not floors.is_symlink() and not (floors/"pending.json").exists())
    wrapper=prior.load(prior.WRAPPER,"normal_service_capture")
    control=prior.load(prior.CONTROL,"normal_service_control")
    with tempfile.TemporaryDirectory(prefix="viomi-normal-service-") as tmp:
        reader=wrapper.load_modules(Path(tmp))
        with (floors/"lock").open("rb") as lock:
            fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
            need(not (floors/"pending.json").exists())
            control.docked(wrapper);wrapper.docked()
            ssh=wrapper.ssh_transport(reader).command
            query=script(wrapper.MAC)
            first=parse(transport.run_ssh_readonly(ssh,query,max_stream=MAX_REPLY,timeout=60))
            begin=time.monotonic()
            time.sleep(SAMPLE_GAP)
            second=parse(transport.run_ssh_readonly(ssh,query,max_stream=MAX_REPLY,timeout=60))
            gap=time.monotonic()-begin
            control.docked(wrapper);wrapper.docked()
            need(not (floors/"pending.json").exists())
    return report(first,second,gap)


def main():
    try:
        # Never echo progress/errors from the private installed modules.
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            result=run()
        code=0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,
            tarfile.TarError,subprocess.SubprocessError) as error:
        result={"format":FORMAT,"outcome":"refused","error_type":type(error).__name__,
                "writer_isolation_verified":False,"navigation_authorized":False,
                "firmware_map_write_authorized":False,"robot_control_commands":0,
                "robot_file_writes":0,"ha_config_writes":0}
        code=2
    print(json.dumps(result,allow_nan=False))
    return code


if __name__=="__main__":
    raise SystemExit(main())

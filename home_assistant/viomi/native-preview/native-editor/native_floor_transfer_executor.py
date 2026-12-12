#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded map transfer library for an ALREADY isolated Viomi device.

No CLI, service changes, reboot, movement, pending clearance or automatic
rollback. A separately approved caller must hold the durable journal lock,
confirm the physical target floor, and establish an isolated new boot.
Each operation is derived from the verified pending plan. Read back the
complete recognized live/staged/old inventory through independent SSH.
A partial stage or unknown prefix is never resumed or removed blindly.
"""
from __future__ import annotations

import io
import re
import shlex
import tarfile
import time

import native_floor_transfer_journal as journal
import native_floor_transfer_fs_trial as fs
import native_rename_preflight as preflight

FORMAT="viomi-isolated-floor-transfer-executor-v1"
BOOT=re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\Z")
MAC=re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}\Z")
MAX_REPLY=2*preflight.MAX_TOTAL+128*1024
MAX_MEMBER=preflight.MAX_MEMBER
MARKER=fs.MARKER


def need(ok):
    if not ok:
        raise ValueError("Unqualified isolated floor transfer")


def stage_name(txid):
    return ".viomi-floor-txn-"+journal.valid_id(txid)


def verified_plan(checked):
    need(type(checked) is dict and type(checked.get("plan")) is dict)
    plan=checked["plan"]
    source,target=checked["source"],checked["target"]
    moves,rows=fs.expected_states(source,target)
    need(plan["format"]==journal.FORMAT and
         plan["remote_stage_name"]==stage_name(plan["id"]) and
         plan["moves"]==[list(m) for m in moves] and
         plan["source_members"]==fs.fingerprints(source) and
         plan["target_members"]==fs.fingerprints(target) and
         checked["plan_sha256"]==journal.shadow.sha(journal.canonical(plan)) and
         {plan["source_label"],plan["target_label"]}==journal.LABELS)
    need(all(k==MARKER or fs.NAME.fullmatch(k) for k in set(source)|set(target)))
    return plan,source,target,moves,rows


def guard(mac,boot,stage):
    need(type(mac) is str and MAC.fullmatch(mac) and type(boot) is str and BOOT.fullmatch(boot))
    need(type(stage) is str and stage==stage_name(stage.removeprefix(".viomi-floor-txn-")))
    return ("set -eu\nLC_ALL=C; export LC_ALL\numask 077\n"
            "stage="+shlex.quote(stage)+"\n"
            "expected_mac="+shlex.quote(mac)+"\n"
            "expected_boot="+shlex.quote(boot)+"\n"
            r"""check_isolated() {
    [ "$(id -u)" = 0 ] || return 30
    [ "$(cat /sys/class/net/wlan0/address)" = "$expected_mac" ] || return 30
    [ "$(cat /proc/sys/kernel/random/boot_id)" = "$expected_boot" ] || return 30
    for p in /mnt /mnt/UDISK /mnt/UDISK/log /mnt/UDISK/config; do
        [ -d "$p" ] && [ ! -L "$p" ] || return 30
    done
    [ ! -e /data/log ] && [ ! -L /data/log ] || return 30
    [ ! -e /data/config ] && [ ! -L /data/config ] || return 30
    for p in /etc/rc.d/S*robotManager; do
        [ ! -e "$p" ] && [ ! -L "$p" ] || return 31
    done
    for p in /proc/[0-9]*/comm; do
        [ -r "$p" ] || continue
        n=$(cat "$p" 2>/dev/null) || continue
        case "$n" in Monitor|RobotApp|AuxCtrl|everest-server|upgrade|log-server) return 32;; esac
    done
    awk '
      $5=="/mnt/UDISK" {
        roots++
        rw=($4=="/" && $6 ~ /(^|,)rw(,|$)/ && $6 !~ /(^|,)ro(,|$)/)
        for(i=7;i<=NF;i++) if($i=="-") {
          if($(i+1)=="ext4" && $(i+3) ~ /(^|,)rw(,|$)/ &&
             $(i+3) !~ /(^|,)ro(,|$)/) ext4=1
          break
        }
      }
      index($5,"/mnt/UDISK/")==1 {nested++}
      END {exit !(roots==1 && !nested && rw && ext4)}
    ' /proc/self/mountinfo
}
check_isolated
cd /mnt/UDISK
""")


def stage_dirs():
    return r"""[ -d "$stage" ] && [ ! -L "$stage" ] || exit 33
for d in "$stage/staged" "$stage/staged/log" "$stage/old" "$stage/old/log"; do
    [ -d "$d" ] && [ ! -L "$d" ] || exit 33
done
for p in "$stage"/* "$stage"/.[!.]* "$stage"/..?*; do
    [ -e "$p" ] || [ -L "$p" ] || continue
    case "$p" in "$stage/staged"|"$stage/old") ;; *) exit 33;; esac
done
for d in "$stage/staged" "$stage/old"; do
    for p in "$d"/* "$d"/.[!.]* "$d"/..?*; do
        [ -e "$p" ] || [ -L "$p" ] || continue
        [ "$p" = "$d/log" ] || exit 34
    done
done
"""


def read_script(mac,boot,checked):
    plan,source,target,_,_=verified_plan(checked)
    names=sorted((set(source)|set(target))-{MARKER})
    allowed="|".join(names)
    return (guard(mac,boot,plan["remote_stage_name"])+
            r"""set -- config/memory_map_specail.ini
[ -f config/memory_map_specail.ini ] && [ ! -L config/memory_map_specail.ini ] || exit 35
[ ! -s config/memory_map_specail.ini ]
for p in config/followWall-icp-params.ini config/map_builder.lua config/sparse_pose_graph.lua; do
    [ -f "$p" ] && [ ! -L "$p" ] || exit 35
done
for p in log/* log/.[!.]* log/..?* config/* config/.[!.]* config/..?*; do
    [ -e "$p" ] || [ -L "$p" ] || continue
    case "$p" in
      config/memory_map_specail.ini|config/followWall-icp-params.ini|config/map_builder.lua|config/sparse_pose_graph.lua) continue;;
      """+allowed+r""") ;;
      *) if printf '%s\n' "$p" | grep -Eiq 'map|slam|scheme|reloca|grid|pose|plan|room|wall|resume|unfinished'; then exit 35; fi
         continue;;
    esac
    [ -f "$p" ] && [ ! -L "$p" ] || exit 35
    size=$(wc -c <"$p")
    [ "$size" -gt 0 ] && [ "$size" -le 4194304 ] || exit 35
    set -- "$@" "$p"
done
exists=0
if [ -e "$stage" ] || [ -L "$stage" ]; then
    exists=1
"""+stage_dirs()+r"""
    for d in "$stage/staged" "$stage/old"; do
        for p in "$d/log"/* "$d/log"/.[!.]* "$d/log"/..?*; do
            [ -e "$p" ] || [ -L "$p" ] || continue
            n=${p#"$d/"}
            case "$n" in """+allowed+r""") ;; *) exit 36;; esac
            [ -f "$p" ] && [ ! -L "$p" ] || exit 35
            size=$(wc -c <"$p")
            [ "$size" -gt 0 ] && [ "$size" -le 4194304 ] || exit 35
            set -- "$@" "$p"
        done
    done
fi
printf 'VIOMI-ISOLATED-TRANSFER-1\nB\t%s\nS\t%s\nTAR\n' "$expected_boot" "$exists"
tar -cf - "$@"
check_isolated
printf '\nEND\t%s\n' "$expected_boot"
""")


def parse_readback(raw,boot,checked):
    plan,source,target,_,_=verified_plan(checked)
    need(type(raw) is bytes and 0<len(raw)<=MAX_REPLY and BOOT.fullmatch(boot))
    h,sep,payload=raw.partition(b"TAR\n")
    need(sep and len(h)<256)
    header=h.decode("ascii").splitlines()
    need(len(header)==3 and header[0]=="VIOMI-ISOLATED-TRANSFER-1" and
         header[1]=="B\t"+boot and header[2] in ("S\t0","S\t1"))
    exists=header[2]=="S\t1"
    end=("\nEND\t"+boot+"\n").encode("ascii")
    need(payload.endswith(end))
    payload=payload[:-len(end)]
    need(len(payload)>=1024 and len(payload)%512==0 and payload.endswith(bytes(1024)))
    allowed=set(source)|set(target)
    stage=plan["remote_stage_name"]+"/"
    out={"live":{},"staged":{},"old":{}}
    seen=set()
    modes={}
    with tarfile.open(fileobj=io.BytesIO(payload),mode="r:") as archive:
        for member in archive:
            path=member.name
            need(path not in seen and member.isfile() and not member.issparse() and
                 0<=member.size<=MAX_MEMBER)
            seen.add(path)
            if path.startswith(stage):
                need(exists)
                bucket,sep,name=path[len(stage):].partition("/")
                need(sep and bucket in ("staged","old") and name in allowed and name!=MARKER)
            else:
                bucket,name="live",path
                need(name in allowed)
            stream=archive.extractfile(member)
            need(stream is not None and name not in out[bucket])
            data=stream.read(member.size+1)
            need(len(data)==member.size and (name==MARKER or len(data)>0))
            out[bucket][name]=data
            modes[(bucket,name)]=member.mode&0o7777
            if bucket=="staged":
                need(modes[(bucket,name)]==0o644)
        need(not any(payload[archive.offset:]))
    need(out["live"].get(MARKER)==b"" and len(seen)<=24)
    if out["live"]==target:
        need(all(modes[("live",name)]==0o644 for name in target if name!=MARKER))
    return exists,out


def stage_tar(checked):
    _,_,target,_,_=verified_plan(checked)
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode="w",format=tarfile.USTAR_FORMAT) as archive:
        for name,value in sorted(target.items()):
            if name==MARKER:
                continue
            info=tarfile.TarInfo("staged/"+name)
            info.size=len(value);info.mode=0o644
            archive.addfile(info,io.BytesIO(value))
    raw=buf.getvalue()
    need(len(raw)<=preflight.MAX_TOTAL+32768)
    return raw


def stage_script(mac,boot,checked):
    plan,_,target,_,_=verified_plan(checked)
    return (guard(mac,boot,plan["remote_stage_name"])+
            r"""[ ! -e "$stage" ] && [ ! -L "$stage" ]
mkdir "$stage"
mkdir "$stage/staged" "$stage/staged/log" "$stage/old" "$stage/old/log"
tar -xf - -C "$stage"
"""+stage_dirs()+"\n".join(
                '[ -f "$stage/staged/'+name+'" ] && [ ! -L "$stage/staged/'+name+'" ] || exit 36\n'
                'chmod 644 "$stage/staged/'+name+'"'
                for name in sorted(target) if name!=MARKER)+
            "\nsync\ncheck_isolated\nprintf 'STAGED\\n'\n")


def move_script(mac,boot,checked,index):
    plan,_,_,moves,_=verified_plan(checked)
    need(type(index) is int and 0<=index<len(moves))
    src,dst,name=moves[index]
    need(name!=MARKER and fs.NAME.fullmatch(name) and
         (src,dst) in (("live","old"),("staged","live")))
    def path(bucket):
        return name if bucket=="live" else "$stage/"+bucket+"/"+name
    a,b=path(src),path(dst)
    return (guard(mac,boot,plan["remote_stage_name"])+stage_dirs()+
            '[ -f "'+a+'" ] && [ ! -L "'+a+'" ] || exit 36\n'+
            '[ ! -e "'+b+'" ] && [ ! -L "'+b+'" ] || exit 36\n'+
            'mv "'+a+'" "'+b+'"\n'+
            "sync\ncheck_isolated\nprintf 'MOVED\\n'\n")


def advance(j,*,pending_args,expected_plan_sha,physical_floor,mac,isolated_boot,
            reader,transport,max_moves=2,deadline_seconds=180):
    """Advance a specifically approved already-armed, isolated transaction.

    Independent owner confirmation and isolation evidence are prerequisites
    of the trusted caller, not established by this library. Keep pending.
    If interrupted, the same exact journal and device prefix must be
    reviewed and approved before resumption.
    """
    need(type(max_moves) is int and 1<=max_moves<=10 and
         type(deadline_seconds) is int and 45<=deadline_seconds<=240)
    deadline=time.monotonic()+deadline_seconds
    checked=j.open_pending(**pending_args)
    plan,source,target,moves,_=verified_plan(checked)
    need(checked["plan_sha256"]==journal.valid_sha(expected_plan_sha) and
         physical_floor==plan["target_label"])
    def command(script,limit=MAX_REPLY,raw=None):
        remaining=int(deadline-time.monotonic())
        need(remaining>=8)
        timeout=min(remaining,60)
        if raw is None:
            return reader.c.execute(transport.command,script.encode("ascii"),limit,timeout)
        return reader.c.execute(transport.command[:-1]+["sh -c "+shlex.quote(script)],
                                raw,limit,timeout)
    def observe():
        return parse_readback(command(read_script(mac,isolated_boot,checked)),
                              isolated_boot,checked)
    def recheck():
        current=j.open_pending(**pending_args)
        need(current["plan_sha256"]==expected_plan_sha and current["source"]==source
             and current["target"]==target)
    exists,observed=observe()
    if not exists:
        need(observed=={"live":source,"staged":{},"old":{}})
        recheck()
        need(command(stage_script(mac,isolated_boot,checked),1024,
                     stage_tar(checked)).strip()==b"STAGED")
        exists,observed=observe()
        need(exists and journal.classify(checked,observed)["matched_prefix"]==0)
    state=journal.classify(checked,observed)
    start=state["matched_prefix"]
    done=0
    while state["matched_prefix"]<len(moves) and done<max_moves:
        if deadline-time.monotonic()<40:
            break
        i=state["matched_prefix"]
        recheck()
        need(command(move_script(mac,isolated_boot,checked,i),1024).strip()==b"MOVED")
        exists,observed=observe()
        need(exists)
        state=journal.classify(checked,observed)
        need(state["matched_prefix"]==i+1)
        done+=1
    recheck()
    return {"format":FORMAT,"outcome":"completed_bounded_step",
            "initial_prefix":start,"verified_prefix":state["matched_prefix"],
            "move_count":len(moves),"moves_completed_this_call":done,
            "all_target_members_verified":state["all_target_members_verified"],
            "source_backup_verified":True,"pending_retained":True,
            "operator_target_floor_supplied":True,
            "boot_authorized":False,"navigation_authorized":False,
            "robot_control_commands":0,"service_changes":0,"reboots":0}


# Deliberately no command-line entrypoint, service changes, boot path, pending
# clearance, arbitrary command option or automatic installation.

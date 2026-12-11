#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-approved native floor transaction lifecycle.

This layer joins the durable journal, isolated executor and reviewed
stock service management. No implicit recovery, map selection, cleaning
or movement. The entry caller must be a specific approved operation for
the physically confirmed target floor. Keep the legacy pending gate on
every incomplete or unknown state; only exact post-boot verification
can clear it. A divergent source is never installed as rollback.

The Device adapter below uses the already authenticated local SSH reader.
All state transitions are determined from independent observations and
immutable receipts, not from an inferred exit status of reboot.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.request

import native_floor_transfer_executor as executor
import native_floor_transfer_journal as journal
import native_floor_transfer_fs_trial as fs
import native_floor_transfer_shadow as transfer
import native_floor_transfer_device_preflight as preflight
import native_rename_checkpoint_shadow as shadow
import native_rename_preflight as codec

FORMAT="viomi-floor-switch-lifecycle-v1"
MANAGER="/etc/init.d/robotManager"
LINK="/etc/rc.d/S90robotManager"
WATCHED=("Monitor","RobotApp","AuxCtrl","everest-server","upgrade","log-server")
BOOT=executor.BOOT
LIMIT=codec.MAX_ARCHIVE


def need(ok):
    if not ok:
        raise ValueError("Unqualified floor switch lifecycle")


def receipt_path(j,txid,kind):
    need(kind in ("origin","isolated","boot-intent","completed"))
    j._check()
    return j.root/("transfer-"+journal.valid_id(txid)+"-"+kind+".json")


def receipt(j,checked,kind,fields=None):
    """Write-once sidecar tied to immutable plan. Existing bytes must match."""
    plan=checked["plan"]
    path=receipt_path(j,plan["id"],kind)
    base={"format":FORMAT,"kind":kind,"id":plan["id"],
          "plan_sha256":checked["plan_sha256"]}
    if fields is None:
        if not path.exists() and not path.is_symlink():
            return None
        obj=journal.parse(fs.read_file(path,4096))
        need(all(obj.get(k)==v for k,v in base.items()))
        allowed={"origin":{"boot"},"isolated":{"boot"},"boot-intent":{"boot","issued_at"},
                 "completed":{"boot","target_verified"}}[kind]
        need(set(obj)==set(base)|allowed)
        need(type(obj["boot"]) is str and BOOT.fullmatch(obj["boot"]))
        if kind=="boot-intent":
            need(type(obj["issued_at"]) is int and obj["issued_at"]>0)
        if kind=="completed":
            need(obj["target_verified"] is True)
        return obj
    raw=journal.canonical({**base,**fields})
    if path.exists() or path.is_symlink():
        need(fs.read_file(path,4096)==raw)
    else:
        fs.create_file(path,raw)
    need(receipt(j,checked,kind) is not None)
    return journal.parse(raw)


def pending_checked(j,kw,digest):
    checked=j.open_pending(**kw)
    need(checked["plan_sha256"]==journal.valid_sha(digest))
    return checked


def clear_completed(j,checked,kw,boot):
    """Only after caller's fresh exact normal-mode readback; retain all evidence."""
    current=pending_checked(j,kw,checked["plan_sha256"])
    need(current==checked)
    done=receipt(j,checked,"completed",{"boot":boot,"target_verified":True})
    need(done["boot"]==boot)
    expected=journal.canonical({"format":journal.POINTER,"id":checked["plan"]["id"],
                                "plan_sha256":checked["plan_sha256"]})
    path=j.root/"pending.json"
    need(fs.read_file(path,journal.MAX_POINTER)==expected)
    path.unlink()
    fs.syncdir(j.root)


def start(j,device,kw,*,physical_floor,deadline):
    """Prepare an exact current backup and arm pending before any service change."""
    need(physical_floor==kw["target_label"])
    device.fresh_stationary(physical_floor,min_battery=50)
    device.wall_guard()
    first=device.probe()
    need(first["enabled"] and first["normal"])
    manifest,raw,current=device.capture(kw["source_label"])
    refs={k:codec.archive_files(v) for k,v in kw["references_raw"].items()}
    source,target,label,destination,*_=transfer.qualify(refs,current,kw["mrpt"])
    need((label,destination)==(kw["source_label"],kw["target_label"]))
    need(codec.archive_files(raw)==source)
    device.storage_guard(sum(map(len,source.values()))+sum(map(len,target.values()))+16*1048576)
    device.fresh_stationary(physical_floor,min_battery=50)
    need(device.probe()==first)
    device.references_unchanged()
    need(time.monotonic()+75<deadline)
    prepared=j.prepare(raw,**kw)
    checked=j.verify(prepared["id"],references_raw=kw["references_raw"],
                     source_label=kw["source_label"],target_label=kw["target_label"],
                     target_sha=kw["pins"][kw["target_label"]],mrpt=kw["mrpt"])
    receipt(j,checked,"origin",{"boot":first["boot"]})
    j.arm(prepared["id"],expected_plan_sha=prepared["plan_sha256"],**kw)
    return advance(j,device,kw,digest=prepared["plan_sha256"],
                   physical_floor=physical_floor,deadline=deadline)


def advance(j,device,kw,*,digest,physical_floor,deadline):
    """One bounded explicitly approved continuation of the exact pending plan."""
    checked=pending_checked(j,kw,digest)
    plan=checked["plan"]
    need(physical_floor==plan["target_label"])
    origin=receipt(j,checked,"origin")
    need(origin is not None)
    iso=receipt(j,checked,"isolated")
    intent=receipt(j,checked,"boot-intent")
    done=receipt(j,checked,"completed")
    need(not intent or (iso and intent["boot"]==iso["boot"]))
    need(not done or intent is not None)
    def recheck():
        device.references_unchanged()
        need(pending_checked(j,kw,digest)==checked)
    def result(state,**fields):
        return {"format":FORMAT,"outcome":state,"id":plan["id"],
                "plan_sha256":digest,"pending_retained":state!="completed",
                "navigation_authorized":False,"cleaning_started":False,**fields}
    def budget(seconds):
        return time.monotonic()+seconds<deadline
    recheck()
    observed=device.probe()
    if not intent and observed["boot"]==origin["boot"]:
        # Normal original state (or interrupted autostart disable).
        # Never isolate a stale or changed source, or a busy robot.
        need(not iso and not done)
        device.fresh_stationary(physical_floor,min_battery=50)
        device.wall_guard()
        _,_,current=device.capture(plan["source_label"])
        need(current==checked["source"])
        device.fresh_stationary(physical_floor,min_battery=50)
        recheck()
        device.storage_guard(sum(map(len,checked["source"].values()))+
                             sum(map(len,checked["target"].values()))+16*1048576)
        if not budget(75):
            return result("paused_before_isolation")
        if observed["enabled"]:
            need(observed["normal"])
            device.set_autostart(False,origin["boot"])
        need(not device.probe()["enabled"] and device.probe()["boot"]==origin["boot"])
        device.reboot(origin["boot"],enabled=False)
        observed=device.wait_new_boot(origin["boot"],enabled=False)
    if not intent:
        # A new isolated boot is mandatory. A stopped service on the
        # original normal boot is insufficient evidence.
        need(observed["boot"]!=origin["boot"] and not observed["enabled"] and observed["quiet"])
        if iso is None:
            iso=receipt(j,checked,"isolated",{"boot":observed["boot"]})
        need(iso["boot"]==observed["boot"])
        device.quiet_twice(iso["boot"])
        recheck()
        device.storage_guard(sum(map(len,checked["source"].values()))+
                             sum(map(len,checked["target"].values()))+16*1048576)
        remaining=int(deadline-time.monotonic())-50
        if remaining<45:
            return result("paused_isolated_before_transfer")
        moved=device.transfer(j,kw,digest,physical_floor,iso["boot"],min(240,remaining))
        if not moved["all_target_members_verified"]:
            return result("paused_isolated_transfer",verified_prefix=moved["verified_prefix"],
                          move_count=moved["move_count"])
        # Confirm actual target bytes once more while still isolated,
        # before creating the durable permission-to-start receipt.
        device.quiet_twice(iso["boot"])
        _,_,current=device.capture(plan["target_label"])
        need(current==checked["target"])
        recheck()
        if not budget(45):
            return result("paused_target_verified_before_boot")
        intent=receipt(j,checked,"boot-intent",{"boot":iso["boot"],
                                               "issued_at":int(time.time())})
        observed=device.probe()
    need(iso and intent and iso["boot"]==intent["boot"] and iso["boot"]!=origin["boot"])
    if observed["boot"]==iso["boot"]:
        # Interrupted enable or reboot is safe only while the whole target
        # still matches, the writers are absent, and the intent is exact.
        need(observed["quiet"])
        _,_,current=device.capture(plan["target_label"])
        need(current==checked["target"])
        recheck()
        if not budget(40):
            return result("paused_verified_target_before_restart")
        if not observed["enabled"]:
            device.set_autostart(True,iso["boot"])
        check=device.probe()
        need(check["boot"]==iso["boot"] and check["enabled"] and check["quiet"])
        device.reboot(iso["boot"],enabled=True)
        observed=device.wait_new_boot(iso["boot"],enabled=True)
    # A different boot with normal services and exact target is the only
    # successful endpoint. Never accept a stale HA report or map ID alone.
    need(observed["boot"] not in (origin["boot"],iso["boot"]) and
         observed["enabled"] and observed["normal"])
    if done:
        need(done["boot"]==observed["boot"])
    device.fresh_stationary(physical_floor,min_battery=30,after=intent["issued_at"])
    _,_,current=device.capture(plan["target_label"],strict=True)
    need(current==checked["target"])
    device.fresh_stationary(physical_floor,min_battery=30,after=intent["issued_at"])
    need(device.probe()==observed)
    recheck()
    clear_completed(j,checked,kw,observed["boot"])
    return result("completed",post_boot_target_byte_exact=True,
                  source_backup_retained=True,physical_floor_user_confirmed=True,
                  active_floor_ui_confirmation_required=True)


class Device:
    """Fixed stock 0017 HA/SSH adapter; all private output stays in HA."""
    def __init__(self,wrapper,control,reader,work,deadline,pin_read,raw_refs):
        self.wrapper,self.control,self.reader=wrapper,control,reader
        self.work=Path(work)
        self.deadline=deadline
        self.pin_read,self.raw_refs=pin_read,raw_refs
        self.t=wrapper.ssh_transport(reader)
        self.mac=wrapper.MAC
        need(executor.MAC.fullmatch(self.mac))

    def seconds(self,maximum=30):
        remain=int(self.deadline-time.monotonic())
        if remain<8:
            raise TimeoutError("Lifecycle deadline")
        return min(remain,maximum)

    def call(self,script,limit=16384):
        return self.reader.c.execute(self.t.command,script.encode("ascii"),limit,
                                     self.seconds())

    def identity(self,boot=None):
        s=('set -eu\nLC_ALL=C; export LC_ALL\n'
           '[ "$(id -u)" = 0 ]\n'
           '[ "$(cat /sys/class/net/wlan0/address)" = "'+self.mac+'" ]\n')
        if boot is not None:
            need(BOOT.fullmatch(boot))
            s+='[ "$(cat /proc/sys/kernel/random/boot_id)" = "'+boot+'" ]\n'
        return s

    def probe(self):
        raw=self.call(self.identity()+r"""boot=$(cat /proc/sys/kernel/random/boot_id)
printf '%s\n' "$boot"
[ -f /etc/init.d/robotManager ] && [ ! -L /etc/init.d/robotManager ] || exit 31
[ "$(wc -c </etc/init.d/robotManager)" -eq 294 ]
links=0
for p in /etc/rc.d/S*robotManager; do
  [ -e "$p" ] || [ -L "$p" ] || continue
  [ "$p" = /etc/rc.d/S90robotManager ] && [ -L "$p" ] || exit 31
  [ "$(readlink -f "$p")" = "$(readlink -f /etc/init.d/robotManager)" ]
  links=$((links+1))
done
printf '%s\n' "$links"
for p in /proc/[0-9]*/comm; do
  [ -r "$p" ] || continue
  n=$(cat "$p" 2>/dev/null) || continue
  case "$n" in Monitor|RobotApp|AuxCtrl|everest-server|upgrade|log-server) printf '%s\n' "$n";; esac
done
printf 'MANAGER\n'
cat /etc/init.d/robotManager
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
""",8192)
        header,sep,manager=raw.partition(b"MANAGER\n")
        need(sep and len(manager)==294 and shadow.sha(manager)==preflight.MANAGER_SHA)
        lines=header.decode("ascii").splitlines()
        need(len(lines)>=2 and BOOT.fullmatch(lines[0]) and lines[1] in ("0","1") and
             all(x in WATCHED for x in lines[2:]) and len(lines)<=34)
        return {"boot":lines[0],"enabled":lines[1]=="1",
                "quiet":not lines[2:],"normal":sorted(lines[2:])==sorted(WATCHED)}

    def quiet_twice(self,boot):
        for i in range(2):
            s=self.probe()
            need(s["boot"]==boot and not s["enabled"] and s["quiet"])
            if not i:
                time.sleep(3)

    def set_autostart(self,enabled,boot):
        need(type(enabled) is bool)
        s=self.probe()
        need(s["boot"]==boot and s["enabled"]!=enabled)
        if enabled:
            need(s["quiet"])
        else:
            need(s["normal"])
        command="enable" if enabled else "disable"
        raw=self.call(self.identity(boot)+MANAGER+" "+command+"\nsync\nprintf 'OK\\n'\n",1024)
        need(raw.strip()==b"OK")
        after=self.probe()
        need(after["boot"]==boot and after["enabled"]==enabled)

    def reboot(self,boot,*,enabled):
        s=self.probe()
        need(s["boot"]==boot and s["enabled"]==enabled)
        if enabled:
            need(s["quiet"])
        # The SSH connection can disappear during reboot. The next boot
        # observation, not the command's return code, is authoritative.
        try:
            subprocess.run(self.t.command,input=(self.identity(boot)+"sync\nreboot\n").encode("ascii"),
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           timeout=self.seconds(20),check=False)
        except subprocess.TimeoutExpired:
            pass

    def wait_new_boot(self,old,*,enabled):
        while self.deadline-time.monotonic()>18:
            time.sleep(3)
            try:
                self.t=self.wrapper.ssh_transport(self.reader)
                s=self.probe()
                if s["boot"]!=old and s["enabled"]==enabled and (
                        s["normal"] if enabled else s["quiet"]):
                    return s
            except (OSError,ValueError,RuntimeError,TimeoutError,subprocess.SubprocessError):
                continue
        raise TimeoutError("New boot not yet verified; pending retained")

    def ha(self,path,data):
        token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
        need(bool(token))
        base="http://supervisor/core/api" if os.environ.get("SUPERVISOR_TOKEN") else "http://homeassistant:8123/api"
        req=urllib.request.Request(base+path,data=json.dumps(data).encode("utf-8"),
                                   headers={"Authorization":"Bearer "+token,
                                            "Content-Type":"application/json"})
        with urllib.request.build_opener(self.wrapper.NoRedirect()).open(req,timeout=self.seconds(12)) as r:
            raw=r.read(262145)
        need(len(raw)<=262144)
        return json.loads(raw)

    def fresh_stationary(self,floor,*,min_battery,after=0):
        need(floor in journal.LABELS)
        template="""{% set v=states.vacuum.viomi_v8_local %}
{{dict(state=v.state,reported=as_timestamp(v.last_reported,0),
now=as_timestamp(now()),firmware=v.attributes.get('firmware'),
has_map=v.attributes.get('has_map'),charging=v.attributes.get('charging'),
battery=v.attributes.get('battery_level'),error=v.attributes.get('error_code'))|to_json}}"""
        before=self.ha("/template",{"template":template})
        need(abs(before["now"]-time.time())<10)
        for _ in range(2):
            self.ha("/services/homeassistant/update_entity",{"entity_id":"vacuum.viomi_v8_local"})
            for _ in range(4):
                d=self.ha("/template",{"template":template})
                state_ok=(d["state"]=="idle" and d["charging"]=="off" if floor=="pietro"
                          else d["state"]=="docked" and d["charging"]=="on")
                need(state_ok and d["firmware"]=="3.5.3_0017" and d["has_map"] in ("on",True,1)
                     and type(d["battery"]) in (int,float) and d["battery"]>=min_battery
                     and d["error"] in (0,2103,2104,2105,2110))
                if (d["reported"]>before["reported"] and
                    d["reported"]>=max(after-2,before["now"]-2,d["now"]-150) and
                    d["reported"]<=d["now"]+2 and abs(d["now"]-time.time())<10):
                    return
                time.sleep(2)
        raise TimeoutError("No fresh stationary report")

    def capture(self,label,*,strict=False):
        self.seconds()
        need(self.deadline-time.monotonic()>20)
        # Existing reviewed capture library performs two matching SSH
        # reads and validates the inventory. No native writes.
        manifest,files=self.reader.c.collect(self.t,label)
        current=preflight.verified_capture(manifest,files)
        if strict:
            self.control.validate(manifest,files,label)
        path=self.work/"capture.zip"
        if path.exists():
            path.unlink()
        self.reader.c.save_bundle(path,manifest,files)
        raw=path.read_bytes()
        need(0<len(raw)<=LIMIT and codec.archive_files(raw)==current)
        return manifest,raw,current

    def references_unchanged(self):
        need(shadow.fixed_file(shadow.PINS,4096,private=True)==self.pin_read and
             all(shadow.fixed_file(shadow.FLOORS/(k+".zip"),LIMIT)==v
                 for k,v in self.raw_refs.items()))

    def wall_guard(self):
        for path in Path("/config/.storage").glob("xiaomi_viomi.temporary_walls.*"):
            raw,_=shadow.fixed_file(path,1024*1024)
            obj=json.loads(raw)
            need(type(obj.get("data")) is dict and "tx" in obj["data"] and obj["data"]["tx"] is None)

    def storage_guard(self,required):
        raw=self.call(self.identity()+r"""for p in tar mv mkdir sync cp cat wc readlink awk chmod grep df; do
    command -v "$p" >/dev/null 2>&1
done
for p in /mnt /mnt/UDISK /mnt/UDISK/log /mnt/UDISK/config; do
    [ -d "$p" ] && [ ! -L "$p" ] || exit 30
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
df -k /mnt/UDISK
""",8192)
        lines=raw.decode("ascii").splitlines()
        fields=(lines[1].split() if len(lines)==2 else
                (lines[1]+" "+lines[2]).split() if len(lines)==3 and len(lines[1].split())==1 else [])
        need(len(fields)==6 and fields[-1]=="/mnt/UDISK" and
             all(re.fullmatch(r"[0-9]{1,18}",x) for x in fields[1:4]) and
             int(fields[3])*1024>=required)

    def transfer(self,j,kw,digest,floor,boot,seconds):
        return executor.advance(j,pending_args=kw,expected_plan_sha=digest,
                                physical_floor=floor,mac=self.mac,isolated_boot=boot,
                                reader=self.reader,transport=self.t,max_moves=10,
                                deadline_seconds=seconds)


def run(*,physical_floor,expected_pending_digest=None,timeout=275):
    """Explicit approved caller chooses target and optional exact recovery digest.

    No CLI default and no automatic recovery of arbitrary pending transactions.
    The existing legacy bridge remains installed, its lock and pending gate
    are respected. On refusal or timeout preserve journal and all evidence.
    """
    need(physical_floor in journal.LABELS and type(timeout) is int and 90<=timeout<=275)
    source_label=next(x for x in journal.LABELS if x!=physical_floor)
    need(expected_pending_digest is None or journal.SHA.fullmatch(expected_pending_digest))
    deadline=time.monotonic()+timeout
    import native_mrpt
    wrapper=preflight.load_reviewed(preflight.WRAPPER,preflight.WRAPPER_SHA,250000)
    control=preflight.load_reviewed(preflight.CONTROL,preflight.CONTROL_SHA,60000)
    with tempfile.TemporaryDirectory(prefix="viomi-floor-lifecycle-") as work:
        reader=wrapper.load_modules(Path(work))
        with journal.locked(shadow.FLOORS) as j:
            pin_read=shadow.fixed_file(shadow.PINS,4096,private=True)
            pins_doc=shadow.source_pins(pin_read[0])
            pins={k:pins_doc[k]["archive_sha256"] for k in journal.LABELS}
            raw_refs={k:shadow.fixed_file(shadow.FLOORS/(k+".zip"),LIMIT) for k in journal.LABELS}
            for k,v in raw_refs.items():
                need(shadow.sha(v[0])==pins[k])
                a,b=control.read_saved(reader,shadow.FLOORS,k)
                need(preflight.verified_capture(a,b)==codec.archive_files(v[0]))
            kw={"references_raw":{k:v[0] for k,v in raw_refs.items()},"pins":pins,
                "source_label":source_label,"target_label":physical_floor,"mrpt":native_mrpt}
            device=Device(wrapper,control,reader,work,deadline,pin_read,raw_refs)
            if expected_pending_digest is None:
                return start(j,device,kw,physical_floor=physical_floor,deadline=deadline)
            return advance(j,device,kw,digest=expected_pending_digest,
                           physical_floor=physical_floor,deadline=deadline)


# Intentionally no CLI. A SHA-pinned, separately approved launcher supplies
# the exact physical target and, for recovery, exact pending digest.

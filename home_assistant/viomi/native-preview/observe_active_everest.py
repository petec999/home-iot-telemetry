#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare the active Everest executable with the pinned stock ELF.

Read only the actual /proc/PID/exe of the unique existing everest-server
process via the reviewed owner SSH reader. Never read process memory,
environment, command line, credentials, other binaries or native maps.
No binary is persisted or exported: compare two exact captures in RAM
to the independently verified saved stock SquashFS member. An identity
match is not writer isolation, runtime reachability or permission.
"""
from __future__ import annotations

import contextlib
import fcntl
import io
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import time

import compare_current_saved_floor as prior
import normal_probe_transport as transport
import arm_checkpoint_calls as audit
import arm_checkpoint_squashfs as stock_source
import probe_stock_room_rpc as stock
from trace_stock_room_dispatch import ELF32ARM

FORMAT = "viomi-active-everest-stock-comparison-v1"
LIMIT = 32 * 1024 * 1024
REPLY_LIMIT = LIMIT + 4096
GAP = 8
REMOTE = r"""set -eu
LC_ALL=C; export LC_ALL
cd /
[ "$(id -u)" = 0 ]
[ "$(cat sys/class/net/wlan0/address)" = '@MAC@' ]
boot=$(cat proc/sys/kernel/random/boot_id)
chosen=
for p in proc/[0-9]*/comm; do
    [ -r "$p" ] || continue
    n=$(cat "$p" 2>/dev/null) || continue
    [ "$n" = everest-server ] || continue
    [ -z "$chosen" ]
    chosen=${p%/comm}
done
[ -n "$chosen" ]
pid=${chosen##*/}
identity() {
    [ "$(cat "$chosen/comm")" = everest-server ]
    st=$(cat "$chosen/stat")
    rest=${st##*) }
    [ "$rest" != "$st" ]
    set -- $rest
    [ "$#" -ge 20 ]
    shift 19
    printf '%s' "$1"
}
ticks=$(identity)
[ -L "$chosen/exe" ] && [ -f "$chosen/exe" ]
target=$(readlink "$chosen/exe")
case "$target" in */everest-server) ;; *) exit 31;; esac
size=$(wc -c < "$chosen/exe")
[ "$size" -ge 52 ] && [ "$size" -le 33554432 ]
[ "$(identity)" = "$ticks" ]
[ "$(readlink "$chosen/exe")" = "$target" ]
printf 'VIOMI-ELF-1\t%s\t%s\t%s\t%s\n' "$boot" "$pid" "$ticks" "$size"
cat "$chosen/exe"
[ "$(identity)" = "$ticks" ]
[ "$(readlink "$chosen/exe")" = "$target" ]
[ "$(cat proc/sys/kernel/random/boot_id)" = "$boot" ]
printf '\nVIOMI-ELF-END\t%s\t%s\t%s\n' "$boot" "$pid" "$ticks"
"""


def need(ok, reason="unqualified_runtime_comparison"):
    audit.need(ok, reason)


def script(mac):
    need(type(mac) is str and transport.MAC.fullmatch(mac), "invalid_owner_mac")
    raw = REMOTE.replace("@MAC@",mac.lower()).encode("ascii")
    need(len(raw)<=4096, "probe_size")
    return raw


def parse(raw):
    need(type(raw) is bytes and 0<len(raw)<=REPLY_LIMIT, "response_size")
    header,sep,rest=raw.partition(b"\n")
    need(sep and len(header)<=256, "header")
    fields=header.decode("ascii").split("\t")
    need(len(fields)==5 and fields[0]=="VIOMI-ELF-1", "header")
    _,boot,pid,ticks,size=fields
    need(transport.BOOT.fullmatch(boot) and
         re.fullmatch(r"[1-9][0-9]{0,15}",pid) and
         re.fullmatch(r"[1-9][0-9]{0,15}",ticks) and
         re.fullmatch(r"[1-9][0-9]{0,7}",size), "process_identity")
    size=int(size)
    need(52<=size<=LIMIT, "elf_size")
    trailer=("\nVIOMI-ELF-END\t"+boot+"\t"+pid+"\t"+ticks+"\n").encode("ascii")
    need(len(rest)==size+len(trailer) and rest[size:]==trailer,"trailer_or_length")
    binary=rest[:size]
    need(binary.startswith(b"\x7fELF"),"not_elf")
    return (boot,int(pid),int(ticks)),binary


def executable_fingerprints(elf):
    rows=[]
    for seg in elf.segments:
        if seg.flags&1:
            raw=elf.raw[seg.offset:seg.offset+seg.length]
            need(len(raw)==seg.length and seg.length>0, "exec_segment_size")
            rows.append((seg.address,seg.length,audit.sha(raw)))
    need(0<len(rows)<=64 and len({(a,n) for a,n,_ in rows})==len(rows),
         "exec_segment_inventory")
    return sorted(rows)


def compare(first,second,factory,gap):
    need(8<=gap<=120, "sample_gap")
    need(audit.sha(factory)==audit.EXPECTED, "factory_pin_mismatch")
    # Keep both independently captured binaries private; no actual hash,
    # bytes, paths, PIDs or boot identifiers appear in the report.
    same_identity=first[0]==second[0]
    same_binary=first[1]==second[1]
    result={"format":FORMAT,"outcome":"completed","diagnostic_only":True,
            "factory_sha_pin_verified":True,"sample_gap_seconds":round(gap,2),
            "same_boot_and_process_identity":same_identity,
            "same_runtime_binary_bytes":same_binary,
            "factory_binary_byte_identical":None,
            "runtime_arm32_elf_recognized":False,
            "executable_load_segments_byte_identical_at_same_addresses":None,
            "stock_instruction_windows_match_count":None,
            "stock_instruction_windows_total":len(audit.WINDOWS),
            "runtime_writer_semantics_verified":False,
            "writer_isolation_verified":False,"persistence_verified":False,
            "physical_floor_confirmed":False,"firmware_map_write_authorized":False,
            "navigation_authorized":False,"restore_authorized":False,
            "robot_control_commands":0,"robot_file_writes":0,"ha_config_writes":0,
            "binary_bytes_exported":False}
    if not (same_identity and same_binary):
        return result
    live=first[1]
    result["factory_binary_byte_identical"]=live==factory
    factory_elf=ELF32ARM(factory)
    try:
        runtime_elf=ELF32ARM(live)
        a,b=executable_fingerprints(factory_elf),executable_fingerprints(runtime_elf)
    except (ValueError,TypeError,struct.error):
        return result
    result["runtime_arm32_elf_recognized"]=True
    result["executable_load_segments_byte_identical_at_same_addresses"]=a==b
    count=0
    for bounds in audit.WINDOWS.values():
        reference=audit.window(factory_elf,*bounds)
        try:
            actual=audit.window(runtime_elf,*bounds)
        except ValueError:
            continue
        count+=actual["words_le_hex"]==reference["words_le_hex"]
    result["stock_instruction_windows_match_count"]=count
    return result


def run(*, inspector=None):
    # Optional local-only, reviewed static inspector. The default comparison
    # remains unchanged. Never pass private binary bytes into a report.
    need(inspector is None or callable(inspector), "invalid_local_inspector")
    tool=shutil.which("unsquashfs")
    need(tool is not None,"unsquashfs_unavailable")
    evidence={"images_seen":0,"images_with_elf_member":0,
              "unreadable_images":0,"unreadable_members":0,
              "nonmatching_sha256_members":0,"pinned_sha256_members":0,
              "image_inventory_unchanged":False}
    factory,identities=stock_source.acquire(stock.ROOT,tool,evidence)
    prior.safe_code(prior.WRAPPER,prior.EXPECTED_CAPTURES,250000)
    prior.safe_code(prior.CONTROL,prior.EXPECTED_CONTROL,60000)
    floors=prior.FLOORS
    need(floors.is_dir() and not floors.is_symlink() and not (floors/"pending.json").exists(),
         "floor_control_unavailable")
    wrapper=prior.load(prior.WRAPPER,"everest_runtime_capture")
    control=prior.load(prior.CONTROL,"everest_runtime_control")
    with tempfile.TemporaryDirectory(prefix="viomi-runtime-identity-") as tmp:
        reader=wrapper.load_modules(Path(tmp))
        with (floors/"lock").open("rb") as lock:
            fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
            need(not (floors/"pending.json").exists(),"pending_floor_transaction")
            control.docked(wrapper);wrapper.docked()
            ssh=wrapper.ssh_transport(reader).command
            query=script(wrapper.MAC)
            first=parse(transport.run_ssh_readonly(ssh,query,max_stream=REPLY_LIMIT,timeout=60))
            begin=time.monotonic()
            time.sleep(GAP)
            second=parse(transport.run_ssh_readonly(ssh,query,max_stream=REPLY_LIMIT,timeout=60))
            gap=time.monotonic()-begin
            control.docked(wrapper);wrapper.docked()
            need(not (floors/"pending.json").exists(),"pending_floor_transaction")
            result=compare(first,second,factory,gap)
            if inspector is not None:
                need(result["same_boot_and_process_identity"] and
                     result["same_runtime_binary_bytes"] and
                     result["runtime_arm32_elf_recognized"],
                     "stable_runtime_elf_required_for_inspection")
                evidence_result = inspector(first[1])
                need(type(evidence_result) is dict, "invalid_local_inspection_result")
                result["runtime_specific_static_evidence"] = evidence_result
    need(stock_source.inventory(stock.ROOT)==sorted(identities) and
         all(stock_source.image_identity(p)==s for p,s in identities.items()),
         "factory_source_changed")
    return {**result,"source_evidence":evidence,"fresh_docked_guards_passed":2}


def main():
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            result=run()
        code=0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,
            struct.error,subprocess.SubprocessError) as error:
        result={"format":FORMAT,"outcome":"refused","error_type":type(error).__name__,
                "reason":error.reason if isinstance(error,audit.AuditRefusal) else "source_or_transport_refused",
                "writer_isolation_verified":False,"navigation_authorized":False,
                "firmware_map_write_authorized":False,"robot_control_commands":0,
                "robot_file_writes":0,"ha_config_writes":0,"binary_bytes_exported":False}
        code=2
    print(json.dumps(result,allow_nan=False))
    return code


if __name__=="__main__":
    raise SystemExit(main())

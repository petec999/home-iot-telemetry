#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""STATIC, READ-ONLY ELF32 ARM evidence for Viomi V8 room management.

Investigates verified official stock V8 RobotApp/everest-server binaries
which already exist in /config/viomi-firmware/offline-analysis-*/image-*.bin.

For each exact room-management string, correlate:
  1) the NUL-terminated literal inside an ELF PT_LOAD segment;
  2) a 32-bit pointer to its mapped address in a PT_LOAD segment;
  3) an ARM A32 PC-relative LDR referencing that pointer;
  4) optional direct BL targets and nearby defined symbols.

Reports only factory binary addresses, bounded symbol names, counts, flags,
and static evidence. No private map, floor, room, device ID, user file,
token, path or source geometry. No firmware execution, robot or HA calls.
An LDR-to-method string is NOT by itself proof of a functioning handler.

Only ELF32 ARM little endian / stock 0017 semantics are analyzed.
Thumb, relocation-based references and indirect calls are NOT decoded;
absence of evidence is not evidence that the method is unsupported.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess

import probe_stock_room_rpc as stock

FORMAT="viomi-v8-static-room-dispatch-xrefs-v1"
# Only our own constant parser diagnostics are allowed into the privacy-safe
# report. Never print unexpected exception strings from vendor binary input.
SAFE_REASONS={
    "Only bounded little-endian ELF32 accepted":"unsupported_elf32_identity",
    "Unexpected ELF machine or layout":"unexpected_elf32_header_layout",
    "Truncated ELF program or section headers":"truncated_header_tables",
    "Invalid ELF loaded segment size":"loaded_segment_out_of_bounds",
    "No ELF loaded segments":"missing_load_segments",
    "Invalid ELF section bounds":"section_out_of_bounds",
    "Excessive/invalid native symbol section":"symbol_section_out_of_bounds",
    "Invalid ELF symbol string table":"symbol_string_table_invalid",
}
TOKENS=("arrange_room","rename_room","mapID","roomID","pointArr","roomArr",
        "mapId","roomId")
METHODS=frozenset(("arrange_room","rename_room"))
MAX_BINARY=stock.MAX_ELF
MAX_SEGMENTS=64
MAX_SECTIONS=256
MAX_SYMBOLS=150000
MAX_REFS=128
MAX_XREFS=256
FUNC_PATTERN=re.compile(r"(?i)(arrang|rename|room|miio|map|parse)")
# Never emit unbounded or untrusted factory strings/paths from ELF symbols.
SAFE_NAME=re.compile(r"^[A-Za-z_.$@][A-Za-z0-9_.$@]{0,195}$")


def need(ok,why):
    if not ok:
        raise ValueError(why)


@dataclass(frozen=True)
class Segment:
    offset:int
    address:int
    length:int
    flags:int


@dataclass(frozen=True)
class Symbol:
    name:str
    address:int
    size:int
    typ:int


def diagnostic_header(blob:bytes) -> dict:
    """Only public ELF header properties, not paths, program contents or IDs."""
    out={"elf_magic":type(blob) is bytes and blob[:4]==b"\x7fELF"}
    if not out["elf_magic"] or len(blob)<20:
        return {**out,"reason":"not_elf_or_too_short"}
    klass=blob[4]
    endian=blob[5]
    osver=blob[6]
    out["class"]=("ELF32" if klass==1 else "ELF64" if klass==2 else "unknown")
    out["byte_order"]=("little" if endian==1 else "big" if endian==2 else "unknown")
    out["elf_ident_version"]=osver
    if endian in (1,2):
        f="<" if endian==1 else ">"
        out["machine"]=struct.unpack_from(f+"H",blob,18)[0]
        out["elf_type"]=struct.unpack_from(f+"H",blob,16)[0]
        if len(blob)>=52 and klass==1:
            (phoff,shoff)=struct.unpack_from(f+"II",blob,28)
            ehsize,phentsize,phnum,shentsize,shnum=struct.unpack_from(
                f+"5H",blob,40)
            out.update({"phoff":phoff,"shoff":shoff,"ehsize":ehsize,
                        "phentsize":phentsize,"phnum":phnum,
                        "shentsize":shentsize,"shnum":shnum})
    out["reason"]=("eligible_arm32" if
                   klass==1 and endian==1 and out.get("machine")==40
                   else "requires_a_different_elf_decoder")
    return out


class ELF32ARM:
    def __init__(self,blob:bytes):
        need(type(blob) is bytes and 52<=len(blob)<=MAX_BINARY and
             blob[:7]==b"\x7fELF\x01\x01\x01",
             "Only bounded little-endian ELF32 accepted")
        fields=struct.unpack_from("<16sHHIIIIIHHHHHH",blob,0)
        (_ident,etype,machine,version,_entry,phoff,shoff,_flags,
         ehsize,phentsize,phnum,shentsize,shnum,shstrndx)=fields
        need(etype in (2,3) and machine==40 and version==1 and
             ehsize==52 and 0<phnum<=MAX_SEGMENTS and
             shnum<=MAX_SECTIONS and phentsize>=32 and
             (shnum==0 or shentsize>=40),
             "Unexpected ELF machine or layout")
        need(phoff+phentsize*phnum<=len(blob) and
             (shnum==0 or shoff+shentsize*shnum<=len(blob)),
             "Truncated ELF program or section headers")
        self.raw=blob
        self.segments=[]
        self.sections=[]
        for i in range(phnum):
            typ,off,addr,_paddr,filesz,_memsz,flags,_align=struct.unpack_from(
                "<8I",blob,phoff+i*phentsize)
            if typ!=1:
                continue
            need(off+filesz<=len(blob),"Invalid ELF loaded segment size")
            self.segments.append(Segment(off,addr,filesz,flags))
        need(bool(self.segments),"No ELF loaded segments")
        for i in range(shnum):
            sec=struct.unpack_from("<10I",blob,shoff+i*shentsize)
            _name,typ,flags,addr,off,size,link,info,align,entsize=sec
            need(off+size<=len(blob) or typ==8,
                 "Invalid ELF section bounds")
            self.sections.append(sec)
        self.symbols=self._symbols()
        self.function_symbols=sorted(
            (sym for sym in self.symbols if sym.typ==2 and sym.size>0
             and self.is_executable_va(sym.address)),
            key=lambda sym:sym.address)
        self.function_starts=[x.address for x in self.function_symbols]

    def _symbols(self):
        symbols=[]
        for sec in self.sections:
            name,typ,flags,addr,offset,size,link,info,align,entsize=sec
            if typ not in (2,11) or entsize<16 or size==0:
                continue
            need(link<len(self.sections) and size//entsize<=MAX_SYMBOLS,
                 "Excessive/invalid native symbol section")
            _n,st_type,_f,_a,stroff,strsize,_l,_i,_al,_es=self.sections[link]
            need(st_type==3 and stroff+strsize<=len(self.raw),
                 "Invalid ELF symbol string table")
            table=self.raw[stroff:stroff+strsize]
            for i in range(size//entsize):
                at=offset+i*entsize
                id,va,nbytes,st_info,other,shndx=struct.unpack_from(
                    "<IIIBBH",self.raw,at)
                if id>=len(table) or shndx==0:
                    continue
                end=table.find(b"\0",id,id+200)
                if end<0:
                    continue
                try: name=table[id:end].decode("ascii")
                except UnicodeDecodeError:continue
                if SAFE_NAME.fullmatch(name):
                    symbols.append(Symbol(name,va&~1,nbytes,st_info&15))
        # Prefer non-duplicate symbols; retain thunk and duplicated addresses
        unique={(s.name,s.address,s.size,s.typ):s for s in symbols}
        return list(unique.values())

    def offset_to_va(self,offset):
        for seg in self.segments:
            if seg.offset<=offset<seg.offset+seg.length:
                return seg.address+(offset-seg.offset)
        return None

    def is_executable_va(self,address):
        return any(seg.flags&1 and seg.address<=address<
                   seg.address+seg.length for seg in self.segments)

    def function_at(self,address):
        idx=bisect_right(self.function_starts,address)-1
        if idx<0:
            return None
        sym=self.function_symbols[idx]
        return sym if sym.address<=address<sym.address+sym.size else None

    def exact_literals(self,token):
        raw=token.encode("ascii")
        positions=[]
        for segment in self.segments:
            start=segment.offset
            end=segment.offset+segment.length
            cursor=start
            while len(positions)<MAX_REFS:
                found=self.raw.find(raw+b"\0",cursor,end)
                if found<0:break
                before=self.raw[found-1] if found>start else 0
                if before==0 or before in (9,10,13,32):
                    positions.append(segment.address+found-start)
                cursor=found+len(raw)+1
        return sorted(set(positions))

    def literal_pointer_locations(self,addresses):
        refs=set()
        for va in addresses:
            needle=struct.pack("<I",va)
            for segment in self.segments:
                cursor=segment.offset
                end=segment.offset+segment.length
                while len(refs)<MAX_XREFS:
                    found=self.raw.find(needle,cursor,end)
                    if found<0:break
                    loc=segment.address+found-segment.offset
                    if loc%4==0:
                        refs.add(loc)
                    cursor=found+1
        return sorted(refs)

    def a32_sites(self,reference_vas):
        """PC-relative LDR + nearby BL only. No Thumb/control-flow claims."""
        matched=[]
        targets=set(reference_vas)
        seen=set()
        for segment in self.segments:
            if not segment.flags&1:
                continue
            offset=segment.offset+((-segment.address)%4)
            end=segment.offset+segment.length
            while offset+4<=end:
                instr=struct.unpack_from("<I",self.raw,offset)[0]
                pc=segment.address+offset-segment.offset
                if (instr&0x0f7f0000)==0x051f0000 and (instr>>28)!=0xf:
                    displacement=instr&0xfff
                    pointer=pc+8+(displacement if instr&(1<<23) else -displacement)
                    if pointer in targets and pc not in seen:
                        seen.add(pc)
                        nearby=[]
                        # Nearby calls are circumstantial, NOT dispatch proof.
                        limit=min(offset+4*16,end)
                        for probe in range(offset+4,limit,4):
                            inst=struct.unpack_from("<I",self.raw,probe)[0]
                            if ((inst&0x0f000000)==0x0b000000 and
                                    (inst>>28)!=0xf):
                                delta=inst&0xffffff
                                if delta&0x800000:delta-=0x1000000
                                dst=segment.address+probe-segment.offset+8+4*delta
                                if self.is_executable_va(dst):
                                    nearby.append(dst)
                        owner=self.function_at(pc)
                        matched.append({
                            "site":pc,
                            "literal_pointer_va":pointer,
                            "owner":owner.name if owner else None,
                            "nearby_direct_branch_targets":nearby[:8],
                        })
                offset+=4
        return matched[:MAX_XREFS]


def static_report(data:bytes,role:str)->dict:
    need(role in stock.EXPECTED_ROLES,"Unrecognized factory role")
    parsed=ELF32ARM(data)
    symbols=[sym for sym in parsed.symbols if
             sym.typ in (0,2) and FUNC_PATTERN.search(sym.name)]
    # Only stock C++ mangled names matching known functional terms,
    # never arbitrary user text, from factory firmware only.
    selected=sorted(symbols,
                    key=lambda s:(0 if re.search(r"(?i)(arrang|rename)",s.name)
                                  else 1,s.address,s.name))[:32]
    evidence={}
    for token in TOKENS:
        literals=parsed.exact_literals(token)
        pointers=parsed.literal_pointer_locations(literals)
        sites=parsed.a32_sites(pointers)
        owners=sorted(set(x["owner"] for x in sites if x["owner"] and
                          SAFE_NAME.fullmatch(x["owner"])))[:12]
        call_targets=sorted(set(
            dst for x in sites for dst in x["nearby_direct_branch_targets"]))
        named_calls=[]
        for target in call_targets:
            owner=parsed.function_at(target)
            if owner and SAFE_NAME.fullmatch(owner.name):
                named_calls.append(owner.name)
        evidence[token]={
            "exact_nul_literals":len(literals),
            "elf_pointer_reference_count":len(pointers),
            "a32_pc_literal_load_sites":len(sites),
            "xref_owner_functions":owners,
            "nearby_direct_bl_targets":len(call_targets),
            "nearby_defined_target_symbols":sorted(set(named_calls))[:12],
            # Factory virtual addresses, not home/private memory addresses.
            "factory_elf_a32_xref_addresses":[hex(x["site"]) for x in sites[:8]],
            "thumb_or_pic_xrefs_not_decoded":True,
            "rpc_dispatch_verified":False,
        }
    return {
        "format":FORMAT,
        "role":role,
        "elf_arm32_little_endian":True,
        "elf_load_segments":len(parsed.segments),
        "symbols_available":bool(parsed.symbols),
        "defined_function_symbols":len(parsed.function_symbols),
        "candidate_room_map_symbols":[{
            "name":sym.name,
            "factory_elf_address":hex(sym.address),
            "size":sym.size,
        } for sym in selected],
        "method_evidence":evidence,
        "native_rpc_dispatch_verified":False,
        "v8_parameter_contract_verified":False,
        "vendor_frame_calibration_verified":False,
        "firmware_map_write_authorized":False,
        "robot_commands":0,
    }


def run():
    from pathlib import Path
    root=stock.ROOT
    need(root.is_dir() and not root.is_symlink(),
         "No previously authorized stock image directory")
    unsquashfs=shutil.which("unsquashfs")
    need(unsquashfs is not None,"Offline squashfs inspection tool missing")
    images=sorted(root.glob("offline-analysis-*/image-*.bin"))
    need(0<len(images)<=stock.MAX_IMAGES,"Unexpected stock image collection")
    result=[]
    for image in images:
        try:
            stock._regular(image,root)
            listing=subprocess.run(
                [unsquashfs,"-processors","1","-ls",str(image)],
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                timeout=90,check=False)
            need(listing.returncode==0,"Cannot read stock image")
            selected={}
            for line in listing.stdout.decode("utf-8","replace").splitlines():
                if "squashfs-root/" not in line:continue
                name=line.split("squashfs-root/",1)[1].strip()
                if not stock.PARTS.fullmatch(name) or ".." in Path(name).parts:
                    continue
                role=name.rsplit("/",1)[-1]
                if role in stock.EXPECTED_ROLES and role not in selected:
                    selected[role]=name
            for role in stock.EXPECTED_ROLES:
                if role not in selected:
                    result.append({"role":role,"status":"binary_not_listed"})
                    continue
                cat=subprocess.run(
                    [unsquashfs,"-processors","1","-cat",str(image),selected[role]],
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                    timeout=90,check=False)
                if cat.returncode or len(cat.stdout)>MAX_BINARY:
                    result.append({"role":role,"status":"unreadable_or_excessive"})
                    continue
                header=diagnostic_header(cat.stdout)
                if header.get("reason")!="eligible_arm32":
                    result.append({"role":role,"status":"unsupported_elf_machine",
                                   "elf_header":header})
                    continue
                try:
                    result.append({"status":"inspected",**static_report(cat.stdout,role)})
                except (ValueError,TypeError,struct.error) as error:
                    result.append({"role":role,"status":"unsupported_elf_shape",
                                   "elf_header":header,
                                   "exception_type":type(error).__name__,
                                   "diagnostic_reason":SAFE_REASONS.get(str(error),
                                        "unclassified_elf_parser_rejection"),
                                   "diagnostic_phase":"ELF32ARM parse / xref"})
        except (ValueError,OSError,subprocess.TimeoutExpired):
            result.append({"status":"offline_image_unqualified"})
    return {
        "format":FORMAT,
        "source":"previously_saved_stock_viomi_v8_firmware",
        "mode":"offline_read_only",
        "images_seen":len(images),
        "binary_results":result,
        "elf_programs_inspected":sum(r.get("status")=="inspected" for r in result),
        "robot_accessed":False,
        "ha_configuration_modified":False,
        "firmware_executed":False,
        "files_modified":False,
        "native_rpc_dispatch_verified":False,
        "v8_room_split_supported":False,
        "robot_commands":0,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:
        # Basic entrypoint self-test: full ELF fixture resides in unittest.
        try:
            ELF32ARM(b"\x7fELF\x02\x01\x01"+b"\x00"*120)
        except ValueError:
            print("PASS: fail closed on non-ARM32 ELF")
            return 0
        raise AssertionError("Invalid ELF accepted")
    report=run()
    print(json.dumps(report,ensure_ascii=False,sort_keys=True,allow_nan=False))
    return 0 if report["elf_programs_inspected"]>0 else 2


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (ValueError,TypeError,OSError,struct.error,subprocess.SubprocessError) as err:
        # Never output source paths or binary fragments from unexpected errors.
        print(json.dumps({"format":FORMAT,"status":"refused",
                          "exception_type":type(err).__name__,
                          "robot_accessed":False,"firmware_executed":False,
                          "files_modified":False,"firmware_map_write_authorized":False}))
        raise SystemExit(2)

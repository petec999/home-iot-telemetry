#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Relocation-backed storage callsite inventory for stripped stock ARM ELF.

The EHABI unwind index, when present, supplies independent address
intervals. Equal unwind recipes can be coalesced, so an interval is
NOT necessarily a single function. Only direct A32 BL word matches
and exact classic PLT/GOT relocation identities are used. No firmware
execution, indirect call resolution, file operations or robot actions.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict, deque
import struct
import arm_everest_dynamic_imports as dynamic
import arm_room_rename_consumer as consumer
import arm_room_call_windows as calls
from trace_stock_room_dispatch import ELF32ARM

PT_ARM_EXIDX=0x70000001
MAX_EXIDX=100000
MAX_INTERVAL=128*1024
MAX_IMPORTS=160
MAX_STUBS=4096
MAX_EDGES=200000
MAX_SAMPLES=3
MAX_ANCHOR_NODES=48
MAX_DEPTH=2
MAX_PATHS=6
ANCHORS={
    "catalogue_path":0x24cf40,
    "scheme_path_1":0x24eba0,
    "scheme_path_2":0x255b54,
    "scheme_caller":0x2dbdc4,
    "native_object_init":0x2b5f28,
    "catalogue_class_check":0x2b6d28,
    "room_class_check":0x2b6380,
    "selector_object_case":0x2af718,
}
FILE_READ=frozenset(("read","pread","pread64","fread","fgets","getc","fgetc",
                     "readv","getline","getdelim","readdir","readdir64"))
FILE_WRITE=frozenset(("write","pwrite","pwrite64","fwrite","fputs","fputc","putc",
                      "writev","fflush","fsync","fdatasync","sync","ftruncate",
                      "truncate","truncate64"))
FILE_OPEN=frozenset(("open","open64","openat","openat64","fopen","fopen64",
                     "freopen","freopen64","creat","creat64","close","fclose",
                     "fdopen","opendir","closedir","access","stat","stat64","lstat",
                     "fstat","lseek","lseek64","fseek","ftell","rewind"))
FILE_MUTATE=frozenset(("rename","renameat","renameat2","remove","unlink",
                       "unlinkat","mkdir","rmdir","link","linkat","symlink",
                       "chmod","fchmod"))


def need(ok):
    if not ok:
        raise ValueError("Unqualified stock storage callsite evidence")


def classify(name):
    """Fixed import-name taxonomy. Modes and actual data remain unknown."""
    if name in FILE_READ:
        return "file_read_candidate"
    if name in FILE_WRITE:
        return "file_write_or_flush_candidate"
    if name in FILE_OPEN:
        return "file_open_or_metadata_candidate"
    if name in FILE_MUTATE:
        return "filesystem_mutation_candidate"
    if name=="system":
        return "shell_call_unknown_argument"
    if "mrpt" in name:
        if "WriteObject" in name or "writeObject" in name:
            return "mrpt_object_write_candidate"
        if "ReadObject" in name or "readObject" in name:
            return "mrpt_object_read_candidate"
        if "CFileOutputStream" in name or "CFileGZOutputStream" in name:
            return "mrpt_file_output_stream"
        if "CFileInputStream" in name or "CFileGZInputStream" in name:
            return "mrpt_file_input_stream"
        if "CFileStream" in name or "CFileGZStream" in name:
            return "mrpt_file_stream_mode_unknown"
        if "CStream" in name or "CArchive" in name:
            if "WriteBuffer" in name or "writeBuffer" in name or "5Write" in name:
                return "mrpt_stream_write_candidate"
            if "ReadBuffer" in name or "readBuffer" in name or "4Read" in name:
                return "mrpt_stream_read_candidate"
        if any(s in name for s in ("serializeTo","writeToStream","serializeFrom",
                                  "readFromStream","archiveFrom")):
            return "mrpt_serialization_helper"
    if any(s in name for s in ("basic_filebuf","basic_ofstream","basic_ifstream",
                               "basic_fstream","__basic_file")):
        return "cpp_file_stream_mode_unknown"
    return None


def prel31(word,address):
    need(type(word) is int and 0<=word<0x80000000 and
         type(address) is int and 0<=address<=0xffffffff)
    offset=word-(1<<31) if word&(1<<30) else word
    return (address+offset)&0xffffffff


class UnwindIndex:
    def __init__(self,rows):
        # row=(address without Thumb bit, descriptor, Thumb bit)
        self.rows=tuple(rows)
        self.starts=tuple(x[0] for x in rows)

    def interval(self,elf,pc):
        i=bisect_right(self.starts,pc)-1
        if not 0<=i<len(self.rows)-1:
            return None
        start,desc,thumb=self.rows[i]
        end=self.starts[i+1]
        if thumb or not 0<end-start<=MAX_INTERVAL:
            return None
        owners=[s for s in elf.segments if s.flags&1 and
                s.address<=start and end<=s.address+s.length]
        if len(owners)!=1:
            return None
        return start,end,desc

    def summary(self):
        return {"entries":len(self.rows),"thumb_entry_markers":sum(x[2] for x in self.rows),
                "cantunwind_entries":sum(x[1]==1 for x in self.rows),
                "exact_function_bounds_verified":False}


def unwind_index(elf):
    need(type(elf) is ELF32ARM)
    h=struct.unpack_from("<16sHHIIIIIHHHHHH",elf.raw,0)
    ranges=[]
    for i in range(h[10]):
        kind,off,va,_,size,memsz,_,_=struct.unpack_from("<8I",elf.raw,h[5]+i*h[9])
        if kind==PT_ARM_EXIDX:
            need(va%4==0 and 0<size<=8*MAX_EXIDX and size%8==0 and
                 size<=memsz and off+size<=len(elf.raw))
            raw=elf.raw[off:off+size]
            need(dynamic.mapped(elf,va,size)==raw)
            ranges.append((va,raw))
    if not ranges:
        return {"status":"no_pt_arm_exidx"},UnwindIndex(())
    need(len(ranges)==1)
    va,raw=ranges[0]
    rows=[]
    for i,(word,desc) in enumerate(struct.iter_unpack("<II",raw)):
        addr=prel31(word,va+8*i)
        start=addr&~1
        is_thumb=addr&1
        # A terminal cantunwind sentinel may be at an executable end.
        at_end=any(s.flags&1 and start==s.address+s.length for s in elf.segments)
        need(elf.is_executable_va(start) or
             (i+1==len(raw)//8 and desc==1 and at_end))
        need(not rows or start>rows[-1][0])
        rows.append((start,desc,is_thumb))
    index=UnwindIndex(rows)
    return {"status":"parsed_pt_arm_exidx",**index.summary()},index


def plt_imports(elf,slots):
    """Find exact classic PLT sequences tied to named undefined relocations."""
    out={}
    for seg in elf.segments:
        if not seg.flags&1:
            continue
        lo=seg.offset+((-seg.address)%4)
        hi=seg.offset+seg.length
        hi=lo+max(0,(hi-lo)//4)*4
        for i,(word,) in enumerate(struct.iter_unpack("<I",memoryview(elf.raw)[lo:hi])):
            if word&0xfffff000!=0xe28fc000:
                continue
            pc=seg.address+lo-seg.offset+4*i
            if pc+12>seg.address+seg.length:
                continue
            slot=dynamic.classic_plt_slot(elf,pc)
            if slot in slots:
                out[pc]=slots[slot]
                need(len(out)<=MAX_STUBS)
    return out


def _interval_info(interval):
    if interval is None:
        return None
    start,end,desc=interval
    return {"start":hex(start),"end_exclusive":hex(end),
            "bytes":end-start,"cantunwind":desc==1,
            "exact_function_bounds_verified":False}


def collect(elf,index,imports,anchors):
    """One bounded A32 direct-BL scan. Intervals, never inferred function IDs."""
    need(len(anchors)<=16)
    selected={pc:(name,classify(name)) for pc,name in imports.items() if classify(name)}
    names=sorted({name for name,_ in selected.values()})
    need(len(names)<=MAX_IMPORTS)
    counts=Counter()
    examples=defaultdict(list)
    by_interval=defaultdict(Counter)
    site_by_interval={}
    graph=defaultdict(dict)
    edges=0
    truncated=False
    starts=set(index.starts)
    anchor_intervals={name:index.interval(elf,pc) for name,pc in anchors.items()}
    for seg in elf.segments:
        if not seg.flags&1:
            continue
        lo=seg.offset+((-seg.address)%4)
        hi=seg.offset+seg.length
        hi=lo+max(0,(hi-lo)//4)*4
        for i,(word,) in enumerate(struct.iter_unpack("<I",memoryview(elf.raw)[lo:hi])):
            if word>>28==15 or word&0x0f000000!=0x0b000000:
                continue
            pc=seg.address+lo-seg.offset+4*i
            b=calls.decode_a32_branch(word,pc)
            if not b:
                continue
            target=b["destination"]
            if target not in selected and target not in starts:
                continue
            owner=index.interval(elf,pc)
            if target in selected:
                name,category=selected[target]
                counts[name]+=1
                item={"site":hex(pc),"plt":hex(target),"predicated":b["condition"]!=14,
                      "unwind_interval":_interval_info(owner)}
                if len(examples[name])<MAX_SAMPLES:
                    examples[name].append(item)
                if owner is not None:
                    by_interval[owner[0]][name]+=1
                    site_by_interval.setdefault((owner[0],name),pc)
            elif owner is not None and target!=owner[0]:
                other=index.interval(elf,target)
                if other is None or other[0]!=target:
                    continue
                row=graph[owner[0]]
                if target not in row:
                    if edges>=MAX_EDGES:
                        truncated=True
                        continue
                    edges+=1
                    row[target]=pc
    inventories=[]
    for name in names:
        inventories.append({"import":name,"category":classify(name),
                            "direct_bl_word_count":counts[name],
                            "sample_sites":examples[name],
                            "sample_list_truncated":counts[name]>len(examples[name])})
    routes={}
    for label,interval in anchor_intervals.items():
        row={"anchor":hex(anchors[label]),"unwind_interval":_interval_info(interval),
             "direct_or_nearby_interval_storage_paths":[],
             "search_limit_reached":False}
        routes[label]=row
        if interval is None:
            continue
        queue=deque([(interval[0],())])
        visited=set()
        found=[]
        while queue and len(visited)<MAX_ANCHOR_NODES:
            node,path=queue.popleft()
            if node in visited:
                continue
            visited.add(node)
            for name,count in sorted(by_interval[node].items()):
                found.append({"import":name,"category":classify(name),
                              "callsite":hex(site_by_interval[(node,name)]),
                              "interval_chain":[hex(interval[0])]+[hex(edge[1]) for edge in path],
                              "direct_bl_edge_sites":[hex(edge[0]) for edge in path],
                              "calls_in_terminal_interval":count})
            if len(path)<MAX_DEPTH:
                for dest,site in sorted(graph.get(node,{}).items()):
                    if dest not in visited:
                        queue.append((dest,path+((site,dest),)))
        # Retain short, specific MRPT/file I/O candidates ahead of generic
        # opens and shell helpers; not a probability or executed call graph.
        def priority(x):
            kind=x["category"]
            specific=0 if "object_write" in kind or "stream_write" in kind or "output_stream" in kind else 1 if "file_write" in kind else 2
            return len(x["direct_bl_edge_sites"]),specific,x["import"],x["callsite"]
        row["direct_or_nearby_interval_storage_paths"]=sorted(found,key=priority)[:MAX_PATHS]
        row["search_limit_reached"]=bool(queue) or len(found)>MAX_PATHS
        row["interval_nodes_visited"]=len(visited)
    return {"selected_import_count":len(names),"selected_plt_count":len(selected),
            "import_inventory":inventories,"anchor_correlations":routes,
            "direct_interval_edge_count":edges,"edge_limit_reached":truncated,
            "max_reverse_or_forward_interval_hops":MAX_DEPTH,
            "runtime_reachability_verified":False,
            "exact_function_bounds_verified":False}


def analyze(elf):
    need(type(elf) is ELF32ARM)
    metadata,slots=dynamic.import_slots(elf)
    need(metadata["status"]=="parsed_dynamic_relocations")
    evidence=consumer.storage_evidence(elf)
    for label,(term,pc) in dynamic.STORAGE_WINDOWS.items():
        need(hex(pc) in evidence["known_fragments"][term]["a32_mov_pair_candidates"])
    try:
        index_info,index=unwind_index(elf)
    except ValueError:
        # Keep valid import evidence even if the optional unwind table
        # cannot be qualified. Never invent replacement function ranges.
        index_info,index={"status":"unqualified_pt_arm_exidx"},UnwindIndex(())
    imports=plt_imports(elf,slots)
    need(imports.get(0x20716c)=="system")
    # Keep one bounded fixed argument/callee window; never execute or
    # reproduce arbitrary command strings from the original firmware.
    argument=consumer.span(elf,0x255b94,0x255bbc)
    helper=consumer.span(elf,0x6a854c,0x6a860c)
    return {"format":"viomi-everest-storage-callsite-evidence-v1",
            "dynamic_imports":metadata,"unwind_index":index_info,
            "relocation_bound_classic_plt_count":len(imports),
            "storage_calls":collect(elf,index,imports,ANCHORS),
            "scheme_system_argument_window":argument,
            "scheme_system_preceding_helper_window":helper,
            "shell_command_argument_verified":False,
            "persistence_verified":False,"firmware_map_write_authorized":False,
            "navigation_authorized":False,"robot_commands":0,"static_only":True}

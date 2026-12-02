#!/usr/bin/env python3
"""Read embedded protobuf descriptions and map-related paths in firmware files.
No device access, no firmware execution, no dependency outside Python stdlib.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

LIMIT = 48 * 1024 * 1024
FOCUS = re.compile(r'map|slam|everest|localiz|relocat|room|virwall|pose', re.I)
PROTO = re.compile(rb'\.proto')
IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_.]*$')
INTERNAL = ('DeviceMapCtrlParams', 'DeviceMapIDGetMapByType', 'DeviceHasWaitingBeSavedParam',
            'DEVICE_MAP_LOCAL_DATA', 'DEVICE_MAP_LOCAL_DATA_EXT', 'DEVICE_MAP_RESET_DATA',
            'DEVICE_MAPID_GET_SAVED_MAP_INF_REQ', 'DEVICE_MAPID_SELECT_MAP_PLAN_REQ',
            'DEVICE_MAPID_SET_SAVEWAITINGMAP_INFO_REQ', 'DeviceMultiMapParams')
COMMANDS = ('get_map', 'set_map', 'set_newmap', 'set_resetmap', 'set_uploadmap',
            'cur_mapid', 'map_num', 'deal_map', 'remember_map', 'upload_map',
            'map_plan', 'set_cardoper', 'set_createmap')


def varint(buf, pos):
    n = 0
    for shift in range(0, 70, 7):
        if pos >= len(buf):
            raise ValueError('truncated varint')
        b = buf[pos]
        pos += 1
        n |= (b & 127) << shift
        if b < 128:
            return n, pos
    raise ValueError('oversized varint')


def field(buf, pos):
    key, pos = varint(buf, pos)
    tag, wire = key >> 3, key & 7
    if not 0 < tag <= 536870911:
        raise ValueError('invalid field')
    if wire == 0:
        value, pos = varint(buf, pos)
    elif wire == 2:
        size, pos = varint(buf, pos)
        end = pos + size
        if end > len(buf):
            raise ValueError('truncated field')
        value, pos = buf[pos:end], end
    elif wire in (1, 5):
        end = pos + (8 if wire == 1 else 4)
        if end > len(buf):
            raise ValueError('truncated fixed field')
        value, pos = buf[pos:end], end
    else:
        raise ValueError('unsupported wire type')
    return tag, wire, value, pos


def fields(buf):
    pos = 0
    out = {}
    count = 0
    while pos < len(buf):
        tag, wire, value, pos = field(buf, pos)
        count += 1
        if count > 10000:
            raise ValueError('too many fields')
        out.setdefault(tag, []).append((wire, value))
    return out


def first(f, tag, default=None):
    return f.get(tag, [(None, default)])[0][1]


def name(value):
    if not isinstance(value, bytes) or len(value) > 250:
        raise ValueError('invalid descriptor name')
    s = value.decode('ascii')
    if not IDENT.fullmatch(s.lstrip('.')):
        raise ValueError('invalid descriptor identifier')
    return s


def message(buf, prefix='', depth=0):
    if depth > 12:
        raise ValueError('message nesting limit')
    f = fields(buf)
    n = prefix + name(first(f, 1))
    members = []
    for w, raw in f.get(2, []):
        if w != 2:
            raise ValueError('wrong field descriptor wire')
        x = fields(raw)
        number, kind, label = (first(x, i) for i in (3, 5, 4))
        if not isinstance(number, int) or not 1 <= number <= 536870911 or kind not in range(1,19) or label not in (1,2,3):
            raise ValueError('invalid protobuf field descriptor')
        member = {'name': name(first(x,1)), 'number': number, 'type': kind, 'label': label}
        if first(x,6):
            member['type_name'] = name(first(x,6))
        members.append(member)
    out = [{'message': n, 'fields': members}]
    enums = []
    for w, raw in f.get(3, []):
        if w != 2:
            raise ValueError('wrong nested message wire')
        mm, ee = message(raw, n+'.', depth+1)
        out.extend(mm)
        enums.extend(ee)
    for w, raw in f.get(4, []):
        if w != 2:
            raise ValueError('wrong nested enum wire')
        enums.append(enum(raw,n+'.'))
    return out, enums


def enum(buf, prefix=''):
    f = fields(buf)
    n = prefix+name(first(f,1))
    values = []
    for w, raw in f.get(2, []):
        if w != 2:
            raise ValueError('wrong enum value wire')
        x = fields(raw)
        v = first(x,2)
        if not isinstance(v,int):
            raise ValueError('invalid enum number')
        v &= 0xffffffff
        if v >= 2**31:
            v -= 2**32
        values.append({'name':name(first(x,1)), 'number':v})
    return {'enum':n, 'values':values}


def parse_descriptor(data, start):
    # Generated C++ descriptor bytes are commonly length-delimited externally.
    # Without the external length, stop at the first invalid/non-schema field.
    # Therefore report a validated prefix, never assume a complete descriptor.
    buf = data[start:start+1024*1024]
    pos = 0
    allowed = {1:{2},2:{2},3:{2},4:{2},5:{2},6:{2},7:{2},8:{2},9:{2},10:{0,2},11:{0,2},12:{2},14:{0}}
    single = {1,2,8,9,12,14}
    seen = set()
    file = ''
    package = ''
    messages = []
    enums = []
    for _ in range(4000):
        try:
            tag, wire, value, end = field(buf,pos)
            if wire not in allowed.get(tag,set()) or (tag in single and tag in seen):
                break
            if tag == 1:
                if pos != 0 or not re.fullmatch(rb'[A-Za-z0-9_./-]+\.proto',value):
                    break
                file = value.decode('ascii')
            elif tag == 2:
                package = name(value)
            elif tag == 3:
                if not re.fullmatch(rb'[A-Za-z0-9_./-]+\.proto',value):
                    break
            elif tag == 4:
                mm, ee = message(value)
                messages.extend(mm); enums.extend(ee)
            elif tag == 5:
                enums.append(enum(value))
            elif tag in (6,7,8,9):
                fields(value)
            elif tag == 12 and value not in (b'proto2',b'proto3',b'editions'):
                break
            seen.add(tag)
            pos = end
        except (ValueError,TypeError,UnicodeError,OverflowError):
            break
    if not file or not (messages or enums):
        return None
    focused = [m for m in messages if FOCUS.search(m['message']) or any(FOCUS.search(f['name']) for f in m['fields'])]
    selected_enums = []
    for e in enums:
        vv = [v for v in e['values'] if FOCUS.search(v['name'])]
        if vv or FOCUS.search(e['enum']):
            selected_enums.append({'enum':e['enum'], 'values':vv or e['values']})
    return {'file':file, 'package':package, 'offset':start, 'validated_prefix_bytes':pos,
            'message_count':len(messages),'enum_count':len(enums),
            'map_messages':focused[:200], 'map_enums':selected_enums[:100],
            'complete_descriptor_verified':False}


def inspect(data):
    if len(data)>LIMIT:
        raise ValueError('file too large')
    candidates=[]
    seen=set()
    for m in PROTO.finditer(data):
        # Find a one-byte length prefix for a valid filename ending here.
        end = m.end()
        for size in range(7, min(127, end-2)+1):
            start = end-size-2
            if data[start:start+2] != bytes([10,size]):
                continue
            if not re.fullmatch(rb'[A-Za-z0-9_./-]+\.proto',data[start+2:end]):
                continue
            d = parse_descriptor(data,start)
            if d and d['file'] not in seen:
                seen.add(d['file']); candidates.append(d)
        if len(candidates)>=30:
            break
    strings = set()
    for m in re.finditer(rb'[\x20-\x7e]{4,}',data):
        s=m.group()[:400].decode('ascii')
        if '/mnt/UDISK' in s or (FOCUS.search(s) and re.search(r'(?i)\.(?:bin|dat|map|ini|db|pb|cfg|simplemap|gridmap)\b',s)):
            strings.add(s)
    return {'bytes':len(data), 'sha256':hashlib.sha256(data).hexdigest(),
            'elf':data[:4]==b'\x7fELF',
            'exact_command_strings':[c for c in COMMANDS if b'\0'+c.encode()+b'\0' in data],
            'internal_map_markers':[c for c in INTERNAL if c.encode() in data],
            'storage_path_candidates':sorted(strings)[:200],
            'descriptor_candidates':candidates,
            'native_restore_verified':False}


def self_test():
    # A hand-encoded proto2 FileDescriptorProto with a map message and enum.
    def b(n,v):
        assert len(v)<128
        return bytes([8*n+2,len(v)])+v
    def i(n,v):
        return bytes([8*n,v])
    member=b(1,b'map_id')+i(3,1)+i(4,2)+i(5,13)
    m=b(1,b'DeviceMapCtrlParams')+b(2,member)
    e=b(1,b'Command')+b(2,b(1,b'DEVICE_MAP_LOCAL_DATA')+i(2,42))
    descriptor=b(1,b'RsRobot.proto')+b(2,b'robot')+b(4,m)+b(5,e)
    report=inspect(b'\x7fELF\0set_uploadmap\0/mnt/UDISK/map.bin\0'+descriptor+b'\0\xff')
    assert report['exact_command_strings']==['set_uploadmap']
    d=report['descriptor_candidates'][0]
    assert d['map_messages'][0]['fields'][0]['number']==1
    assert d['map_enums'][0]['values'][0]['number']==42
    assert inspect(b'noise\x0a\x0dRsRobot.proto\0')['descriptor_candidates']==[]
    print('PASS: embedded descriptor, map command, enum, path and false-positive check')


def scan_image(path):
    with path.open('rb') as f:
        magic=f.read(4)
    if magic not in (b'hsqs',b'sqsh'):
        return {'file':str(path),'status':'not_squashfs'}
    tool=shutil.which('unsquashfs')
    if not tool:
        return {'file':str(path),'status':'unsquashfs_missing'}
    listing=subprocess.run([tool,'-processors','1','-ls',str(path)],
                           capture_output=True,timeout=90,check=True)
    names=[s.removeprefix('squashfs-root/') for s in listing.stdout.decode(errors='replace').splitlines()
           if s.startswith('squashfs-root/')]
    selected=[s for s in names if re.fullmatch(r'[A-Za-z0-9_./-]+',s)
              and Path(s).name in ('RobotApp','everest-server')]
    result={'file':str(path),'status':'listed','firmware_files':{},
            'navigation_libraries':[s for s in names if re.search(r'(?i)lib[^/]*(?:mrpt|slam|map|everest)[^/]*$',s)][:80]}
    for s in selected[:8]:
        # Do not extract/mount the whole image or run any of its programs.
        import tempfile
        with tempfile.TemporaryFile() as output:
            proc=subprocess.run([tool,'-processors','1','-cat',str(path),s],stdout=output,
                                stderr=subprocess.DEVNULL,timeout=90)
            if proc.returncode or output.tell()>LIMIT:
                result['firmware_files'][s]={'status':'read_failed_or_too_large'}
                continue
            output.seek(0)
            result['firmware_files'][s]=inspect(output.read())
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('files',type=Path,nargs='*')
    p.add_argument('--images',type=Path,help='Find rootfs images in previous offline-analysis directories')
    p.add_argument('--self-test',action='store_true')
    a=p.parse_args()
    if a.self_test:
        self_test()
    results=[]
    for f in a.files:
        if f.stat().st_size>LIMIT:
            p.error('File too large')
        results.append({'file':str(f),**inspect(f.read_bytes())})
    if a.images:
        candidates=sorted(a.images.glob('offline-analysis-*/image-*.bin'))[-20:]
        if not candidates:
            results.append({'status':'no_recovered_filesystem_images'})
        for path in candidates:
            try:
                results.append(scan_image(path))
            except (OSError,ValueError,subprocess.SubprocessError) as e:
                results.append({'file':str(path),'status':'scan_failed','error_type':type(e).__name__})
    if results:
        print(json.dumps(results,indent=2))
    elif not a.self_test:
        p.error('Provide firmware binary files or --images')


if __name__=='__main__':
    main()

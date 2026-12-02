#!/usr/bin/env python3
"""Read-only Viomi V8 cloud map slot audit.
Reuses existing HA Xiaomi cloud session. No robot RPC, firmware changes,
map switching, or uploading. Maps are saved locally only with --save.
Slot indices 0/1/2 follow the 2021 Mi Home plugin; they are transport
objects, not established independent SLAM storage slots.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

MAX_RESPONSE = 1024 * 1024
REGIONS = {"cn", "de", "ru", "us", "sg", "in", "i2"}


def rc4(key, data, drop=1024):
    if not key:
        raise ValueError("Invalid cipher key")
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    i = j = 0
    out = bytearray()
    for k in range(drop + len(data)):
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        if k >= drop:
            out.append(data[k-drop] ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def b64(data):
    return base64.b64encode(data).decode("ascii")


def signed_fields(path, payload, security):
    nonce = b64(os.urandom(8) + (int(time.time() // 60)).to_bytes(4, "big"))
    key = hashlib.sha256(base64.b64decode(security, validate=True)
                         + base64.b64decode(nonce)).digest()
    signed = b64(key)
    def sign(fields):
        parts = ["POST", path] + [f"{k}={v}" for k,v in fields.items()] + [signed]
        return b64(hashlib.sha1("&".join(parts).encode()).digest())
    fields = {"data": json.dumps(payload, separators=(",", ":"))}
    fields["rc4_hash__"] = sign(fields)
    fields = {k:b64(rc4(key, v.encode())) for k,v in fields.items()}
    fields.update(signature=sign(fields), ssecurity=security, _nonce=nonce)
    return fields,key


def normalized_mac(value):
    return re.sub(r"[^a-fA-F0-9]", "", str(value)).lower()


def load_session(root):
    storage = root / ".storage"
    entries = json.loads((storage / "core.config_entries").read_text())["data"]["entries"]
    matches = [e["data"] for e in entries if e.get("domain") == "robot_vacuum_map"
               and e.get("data",{}).get("model") == "viomi.vacuum.v8"]
    if len(matches) != 1:
        raise ValueError("Expected exactly one Viomi V8 Robot Vacuum Map entry")
    entry = matches[0]
    mac = normalized_mac(entry.get("mac",""))
    if len(mac) != 12:
        raise ValueError("Missing or invalid map integration MAC")
    files = [p for p in storage.glob("robot_vacuum_map_*")
             if normalized_mac(p.name.removeprefix("robot_vacuum_map_")) == mac]
    if len(files) != 1:
        raise ValueError("No unique matching Xiaomi session cache")
    session = json.loads(files[0].read_text())["data"]["connector_config"]
    server = entry.get("server")
    did = str(entry.get("device_id",""))
    if server not in REGIONS or session.get("server") != server:
        raise ValueError("Unexpected Xiaomi region or session mismatch")
    if not re.fullmatch(r"[0-9]{1,24}",did):
        raise ValueError("Unsupported device identifier")
    for field in ("service_token","ssecurity","user_id"):
        if not session.get(field):
            raise ValueError("Session cache incomplete; refresh map integration")
    return server,did,session


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None



from collections import Counter
from datetime import datetime, timezone
import struct
import zlib

LIMIT = 32 * 1024 * 1024
MAX_DIM = 2048  # Bound memory used by coordinate sets.


def read_grid(raw):
    z = zlib.decompressobj()
    data = z.decompress(raw, LIMIT + 1)
    if len(data) > LIMIT or not z.eof or z.unused_data or len(data) < 8:
        raise ValueError('Invalid or oversized compressed map')
    flags, mid = struct.unpack_from('<II', data)
    if not flags & 2:
        raise ValueError('No image section in map')
    pos = 4 + (44 if flags & 1 else 0)
    if pos + 40 > len(data):
        raise ValueError('Truncated image header')
    image_id, = struct.unpack_from('<I', data, pos)
    h, w = struct.unpack_from('<II', data, pos + 12)
    if not (0 < w <= MAX_DIM and 0 < h <= MAX_DIM):
        raise ValueError('Unsupported image dimensions')
    grid = data[pos+40:pos+40+w*h]
    if len(grid) != w*h:
        raise ValueError('Truncated image grid')
    # Viomi's parser defines 0 as outside, 255 wall, 1 scan, 2 newly
    # discovered area, 10..59 room, 60..109 selected/cleaned room.
    # Do not silently include unrecognized cell types in the geometry.
    counts = Counter(grid)
    room_cells = Counter()
    for value, n in counts.items():
        if 10 <= value <= 109:
            room_cells[value if value < 60 else value - 50] += n
    floor = {(i % w, i // w) for i, p in enumerate(grid)
             if p in (1, 2) or 10 <= p <= 109}
    walls = {(i % w, i // w) for i, p in enumerate(grid) if p == 255}
    unknown = sum(n for p, n in counts.items()
                  if p not in (0, 1, 2, 255) and not 10 <= p <= 109)
    occupied = floor | walls
    if not occupied:
        raise ValueError('Empty map geometry')
    if len(occupied) > 500000:
        raise ValueError('Map exceeds geometry comparison limit')
    return {'header_map_id': mid, 'image_map_id': image_id,
            'grid_width': w, 'grid_height': h,
            'floor_cells': len(floor), 'wall_cells': len(walls),
            'unknown_cells': unknown, 'room_cells': dict(sorted(room_cells.items())),
            'raw_sha256': hashlib.sha256(raw).hexdigest(),
            'floor': floor, 'walls': walls, 'occupied': occupied}


def normalize(points, anchor):
    if not anchor:
        return set()
    minx = min(x for x, _ in anchor)
    miny = min(y for _, y in anchor)
    return {(x-minx, y-miny) for x, y in points}


def rotate(points, turns):
    if turns == 0:
        return points
    if turns == 1:
        return {(-y, x) for x, y in points}
    if turns == 2:
        return {(-x, -y) for x, y in points}
    return {(y, -x) for x, y in points}


def similarity(a, b):
    if not a or not b:
        return None
    n = len(a & b)
    return round(n / (len(a) + len(b) - n), 4)


def compare(a, b):
    # Remove global origin and allow quarter-turn rotations. This intentionally
    # does not assume that a near match means the robot loaded a saved map.
    base = {k: normalize(a[k], a['occupied']) for k in ('floor', 'walls', 'occupied')}
    scores = []
    for turns in range(4):
        anchor = rotate(b['occupied'], turns)
        cand = {k: normalize(rotate(b[k], turns), anchor) for k in base}
        scores.append({'rotation_degrees': 90*turns,
                       **{k: similarity(base[k], cand[k]) for k in base}})
    best = max(scores, key=lambda x: x['occupied'] if x['occupied'] is not None else -1)
    return {'same_raw_file': a['raw_sha256'] == b['raw_sha256'],
            'same_nonzero_image_id': a['image_map_id'] != 0 and a['image_map_id'] == b['image_map_id'],
            'same_original_grid_geometry': a['floor'] == b['floor'] and a['walls'] == b['walls'] and a['unknown_cells'] == b['unknown_cells'] == 0,
            'best_normalized_geometry': best,
            'all_rotations': scores,
            'same_room_cell_counts': a['room_cells'] == b['room_cells'],
            'restore_proven': False}


def report(a):
    return {k:v for k,v in a.items() if not isinstance(v, set)}


def load(path):
    with path.open('rb') as f:
        raw = f.read(LIMIT+1)
    if len(raw) > LIMIT:
        raise ValueError('Compressed map too large')
    return read_grid(raw)




def allowed_download_url(url):
    if not isinstance(url,str) or len(url)>16384:
        return False
    try:
        p=urllib.parse.urlsplit(url)
        host=p.hostname or ""
        return (p.scheme=="https" and p.username is None and p.password is None
                and p.port in (None,443) and not p.fragment
                and any(host==d or host.endswith("."+d)
                        for d in ("xiaomi.com","mi-img.com","mi.com")))
    except ValueError:
        return False

def cloud_url(server,did,session,slot,pro=False):
    if type(slot) is not int or slot not in (0,1,2):
        raise ValueError("Unexpected slot")
    uid=str(session["user_id"])
    if not re.fullmatch(r"[0-9]{1,24}",uid):
        raise ValueError("Unexpected owner format")
    path="/v2/home/get_interim_file_url"+("_pro" if pro else "")
    fields,key=signed_fields(path,{"obj_name":f"{uid}/{did}/{slot}"},session["ssecurity"])
    host="api.io.mi.com" if server=="cn" else server+".api.io.mi.com"
    url="https://"+host+"/app"+path+"?"+urllib.parse.urlencode(fields)
    cookies={"userId":uid,"cUserId":session.get("c_user_id"),
             "serviceToken":session["service_token"],
             "yetAnotherServiceToken":session["service_token"],
             "locale":"en_GB","timezone":"GMT+01:00","is_daylight":0,
             "dst_offset":0,"channel":"MI_APP_STORE"}
    parts=[]
    for k,v in cookies.items():
        if v is None:
            continue
        v=str(v)
        if any(ord(c)<32 or ord(c)>126 or c==";" for c in v):
            raise ValueError("Invalid cached cookie")
        parts.append(k+"="+v)
    req=urllib.request.Request(url,data=b"",method="POST",headers={
        "Cookie":"; ".join(parts),"User-Agent":"viomi-ha-slot-audit APP/com.xiaomi.mihome APPV/10.5.201",
        "Content-Type":"application/x-www-form-urlencoded","Accept-Encoding":"identity",
        "x-xiaomi-protocal-flag-cli":"PROTOCAL-HTTP2","MIOT-ENCRYPT-ALGORITHM":"ENCRYPT-RC4"})
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(req,timeout=20) as res:
        raw=res.read(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE:
        raise ValueError("Cloud response too large")
    obj=json.loads(raw) if raw.lstrip().startswith(b"{") else json.loads(rc4(key,base64.b64decode(raw.strip(),validate=True)))
    if not isinstance(obj,dict):
        return None,None
    result=obj.get("result")
    return (result.get("url") if isinstance(result,dict) else None,
            obj.get("code") if type(obj.get("code")) is int else None)

def read_slot(server,did,session,slot):
    tried=[]
    for pro in (False,True):
        try:
            url,code=cloud_url(server,did,session,slot,pro)
            tried.append({"pro":pro,"code":code,"has_url":bool(url)})
            if not url:
                continue
            if not allowed_download_url(url):
                return None,{"status":"blocked_unverified_download_host","attempts":tried}
            opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
            # The signed map URL needs no session cookie or authentication header.
            req=urllib.request.Request(url,headers={"Accept-Encoding":"identity"})
            with opener.open(req,timeout=30) as res:
                raw=res.read(LIMIT+1)
            if len(raw)>LIMIT:
                raise ValueError("Map too large")
            return raw,{"status":"downloaded","attempts":tried}
        except urllib.error.HTTPError as e:
            tried.append({"pro":pro,"http_status":e.code})
            if e.code in (401,403):
                break
        except Exception as e:
            tried.append({"pro":pro,"error_type":type(e).__name__})
    return None,{"status":"not_downloaded","attempts":tried}

def save_slot(root,slot,raw):
    folder=root/"viomi-map-backups"
    if folder.is_symlink():
        raise ValueError("Unsafe backup directory")
    folder.mkdir(mode=0o700,exist_ok=True)
    name="cloud-slot-%d-%s.bin"%(slot,datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%fZ"))
    dest=folder/name
    fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(raw)
    return str(dest)

def audit(root,reference=None,save=False,fetch=read_slot):
    server,did,session=load_session(root)
    ref=load(reference) if reference else None
    grids={}
    result={"read_only_robot":True,"restore_supported":False,
            "note":"Cloud transport slots, not proof of persistent navigation maps.",
            "slots":{},"slot_comparisons":[]}
    for slot in (0,1,2):
        raw,meta=fetch(server,did,session,slot)
        item=dict(meta)
        result["slots"][str(slot)]=item
        if raw is None:
            continue
        item["compressed_bytes"]=len(raw)
        item["sha256"]=hashlib.sha256(raw).hexdigest()
        try:
            grid=read_grid(raw)
        except (ValueError,zlib.error,struct.error) as e:
            item["status"]="not_a_valid_viomi_grid"
            item["parse_error_type"]=type(e).__name__
            continue
        grids[slot]=grid
        item["status"]="valid_grid"
        item["geometry"]=report(grid)
        if ref is not None:
            c=compare(ref,grid)
            item["reference_comparison"]={k:c[k] for k in ("same_raw_file","same_nonzero_image_id","same_original_grid_geometry","best_normalized_geometry")}
        if save:
            item["saved_to"]=save_slot(root,slot,raw)
    for i in sorted(grids):
        for j in sorted(grids):
            if i>=j:
                continue
            c=compare(grids[i],grids[j])
            result["slot_comparisons"].append({"slots":[i,j],**{k:c[k] for k in ("same_raw_file","same_nonzero_image_id","same_original_grid_geometry","best_normalized_geometry")}})
    return result

def self_test():
    assert allowed_download_url("https://awsde0.fds.api.xiaomi.com/map?x=abc")
    for bad in ("http://mi.com/x","https://xiaomi.com.evil.example/a","https://xiaomi.com@evil.example/a","https://mi.com:8443/x"):
        assert not allowed_download_url(bad)
    assert rc4(b"Key",b"Plaintext",0).hex()=="bbf316e8d940af0ad3"
    raw=zlib.compress(struct.pack("<II",2,123)+bytes(8)+struct.pack("<II",2,2)+bytes(20)+bytes([0,10,60,255]))
    a=read_grid(raw)
    assert a["floor_cells"]==2
    assert compare(a,a)["same_original_grid_geometry"]
    print("PASS: URL validation, RC4 vector and map geometry")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir",type=Path,default=Path("/config"))
    parser.add_argument("--reference",type=Path)
    parser.add_argument("--save",action="store_true",help="Save valid raw grids privately, never overwrite")
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return
    try:
        print(json.dumps(audit(args.config_dir,args.reference,args.save),indent=2,allow_nan=False))
    except Exception as e:
        # Never disclose a URL, cookie, secret, or exception contents.
        raise SystemExit("Audit failed: "+type(e).__name__) from None

if __name__=="__main__":
    main()

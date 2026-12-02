#!/usr/bin/env python3
"""Read official firmware metadata for the owned Viomi V8, and optionally
download an exact, independently identified stock 0017 image for offline analysis.
No device RPC, OTA, firmware installation, SSH, or configuration changes.
References:
https://miecosystem.github.io/miot-plugin-sdk/module-miot_service_smarthome.html
https://github.com/syssi/esphome-yeelight-ceiling-light/blob/main/docs/xiaomi-cloud-firmware.md
https://robotinfo.dev/firmwares/viomi.vacuum.v8.html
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



import tempfile
import zipfile

MODEL="viomi.vacuum.v8"
TARGET="3.5.3_0017"
TARGET_MD5="9f866f4b8c1d3163e49b17c336adc909"
FILE_LIMIT=64*1024*1024
API_LIMIT=2*1024*1024


def cloud_api(server,did,session,path,payload):
    # Restrict to official, documented read-only metadata calls.
    if path == "/home/latest_version":
        if payload not in ({"model":MODEL},{"model":MODEL,"version":TARGET}):
            raise ValueError("Invalid model query")
    elif path == "/home/checkversion":
        if payload != {"did":did,"pid":0}:
            raise ValueError("Invalid device version query")
    elif path == "/v2/device/get_firmware_history":
        if payload != {"did":did}:
            raise ValueError("Invalid history query")
    else:
        raise ValueError("Not a read-only endpoint")
    fields,key=signed_fields(path,payload,session["ssecurity"])
    host="api.io.mi.com" if server=="cn" else server+".api.io.mi.com"
    url="https://"+host+"/app"+path+"?"+urllib.parse.urlencode(fields)
    cookies={"userId":session["user_id"],"cUserId":session.get("c_user_id"),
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
            raise ValueError("Invalid cached session cookie")
        parts.append(k+"="+v)
    req=urllib.request.Request(url,data=b"",method="POST",headers={
        "Cookie":"; ".join(parts),"User-Agent":"viomi-ha-fw-research APP/com.xiaomi.mihome APPV/10.5.201",
        "Content-Type":"application/x-www-form-urlencoded","Accept-Encoding":"identity",
        "x-xiaomi-protocal-flag-cli":"PROTOCAL-HTTP2","MIOT-ENCRYPT-ALGORITHM":"ENCRYPT-RC4"})
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(req,timeout=25) as response:
        raw=response.read(API_LIMIT+1)
    if len(raw)>API_LIMIT:
        raise ValueError("API response too large")
    obj=json.loads(raw) if raw.lstrip().startswith(b"{") else json.loads(rc4(key,base64.b64decode(raw.strip(),validate=True)))
    return obj


def allowed_download_url(url):
    if not isinstance(url,str) or len(url)>16384:
        return False
    try:
        p=urllib.parse.urlsplit(url)
        host=p.hostname or ""
        return (p.scheme=="https" and p.username is None and p.password is None
                and p.port in (None,443) and not p.fragment
                and any(host==d or host.endswith("."+d)
                        for d in ("mi.com","mi-img.com","xiaomi.com")))
    except ValueError:
        return False


def objects(value,depth=0):
    if depth>7:
        return
    if isinstance(value,dict):
        yield value
        for v in list(value.values())[:100]:
            yield from objects(v,depth+1)
    elif isinstance(value,list):
        for v in value[:100]:
            yield from objects(v,depth+1)


def metadata(obj):
    out=[]
    for v in objects(obj):
        row={}
        for k in ("version","fw_version","current_version","latest_version","curr","latest"):
            x=v.get(k)
            if isinstance(x,str) and re.fullmatch(r"[0-9.]+(?:_[0-9]+)?",x):
                row[k]=x
        for k in ("code","ota_status","ota_progress","isLatest"):
            x=v.get(k)
            if type(x) in (int,bool):
                row[k]=x
        md5=v.get("md5")
        if isinstance(md5,str) and re.fullmatch(r"[a-fA-F0-9]{32}",md5):
            row["md5"]=md5.lower()
        if any(k in v for k in ("url","safe_url")):
            row["download_url_present"]=any(isinstance(v.get(k),str) and v[k] for k in ("url","safe_url"))
            row["download_host_allowed"]=any(allowed_download_url(v.get(k)) for k in ("url","safe_url"))
        if row and row not in out:
            out.append(row)
    return out


def matching_url(obj):
    if not isinstance(obj,dict) or obj.get("code")!=0:
        return None
    for v in objects(obj.get("result")):
        if v.get("version")!=TARGET or str(v.get("md5","")).lower()!=TARGET_MD5:
            continue
        for k in ("safe_url","url"):
            url=v.get(k)
            if allowed_download_url(url):
                return url
    return None


def inspect_archive(p):
    md5=hashlib.md5()
    sha=hashlib.sha256()
    size=0
    with p.open("rb") as f:
        head=f.read(16)
        f.seek(0)
        while chunk:=f.read(1024*1024):
            size+=len(chunk)
            if size>FILE_LIMIT:
                raise ValueError("Firmware exceeds size limit")
            md5.update(chunk)
            sha.update(chunk)
    result={"file":str(p),"bytes":size,"md5":md5.hexdigest(),"sha256":sha.hexdigest(),
            "matches_stock_0017":md5.hexdigest()==TARGET_MD5,"header_hex":head.hex()}
    if zipfile.is_zipfile(p):
        result["format"]="zip"
        with zipfile.ZipFile(p) as z:
            infos=z.infolist()
            result["member_count"]=len(infos)
            result["members"]=[{"name":i.filename,"bytes":i.file_size,
                                "encrypted":bool(i.flag_bits&1)} for i in infos[:100]]
    elif head[:2]==b"\x1f\x8b":
        result["format"]="gzip"
    elif head[:4] in (b"hsqs",b"sqsh"):
        result["format"]="squashfs"
    else:
        result["format"]="unrecognized_or_encrypted"
    return result


def download(url,root):
    if not allowed_download_url(url):
        raise ValueError("Untrusted firmware URL")
    folder=root/"viomi-firmware"
    if folder.is_symlink():
        raise ValueError("Unsafe output folder")
    folder.mkdir(mode=0o700,exist_ok=True)
    dest=folder/(MODEL+"-"+TARGET+".bin")
    if dest.exists():
        if dest.is_symlink():
            raise ValueError("Unsafe existing firmware file")
        report=inspect_archive(dest)
        if not report["matches_stock_0017"]:
            raise ValueError("Existing file does not match expected MD5")
        return report
    fd,tmp=tempfile.mkstemp(prefix=".firmware-",dir=folder)
    try:
        digest=hashlib.md5()
        size=0
        with os.fdopen(fd,"wb") as f:
            opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
            # The signed CDN URL is used WITHOUT Xiaomi authentication headers.
            with opener.open(urllib.request.Request(url,headers={"Accept-Encoding":"identity"}),timeout=45) as res:
                while chunk:=res.read(1024*1024):
                    size+=len(chunk)
                    if size>FILE_LIMIT:
                        raise ValueError("Firmware too large")
                    digest.update(chunk)
                    f.write(chunk)
        if digest.hexdigest()!=TARGET_MD5:
            raise ValueError("Firmware MD5 differs from independent 0017 reference")
        os.link(tmp,dest)
        return inspect_archive(dest)
    finally:
        Path(tmp).unlink(missing_ok=True)


def run(root,save):
    server,did,session=load_session(root)
    report={"read_only_robot":True,"target":TARGET,"target_md5":TARGET_MD5,"queries":{}}
    queries=[
        ("latest_model","/home/latest_version",{"model":MODEL}),
        ("exact_requested","/home/latest_version",{"model":MODEL,"version":TARGET}),
        ("device_version","/home/checkversion",{"did":did,"pid":0}),
        ("history","/v2/device/get_firmware_history",{"did":did})]
    found=None
    for label,path,payload in queries:
        try:
            obj=cloud_api(server,did,session,path,payload)
            report["queries"][label]={"metadata":metadata(obj),"response_type":type(obj).__name__}
            if label in ("latest_model","exact_requested"):
                found=found or matching_url(obj)
        except urllib.error.HTTPError as e:
            report["queries"][label]={"http_status":e.code}
        except Exception as e:
            report["queries"][label]={"error_type":type(e).__name__}
    report["exact_0017_download_available"]=bool(found)
    if save and found:
        try:
            report["archive"]=download(found,root)
        except urllib.error.HTTPError as e:
            report["download_error"]={"http_status":e.code}
        except Exception as e:
            report["download_error"]={"error_type":type(e).__name__}
    elif save:
        report["download_status"]="not_available_or_checksum_unverified"
    return report


def self_test():
    assert rc4(b"Key",b"Plaintext",0).hex()=="bbf316e8d940af0ad3"
    sample={"code":0,"result":{"version":TARGET,"md5":TARGET_MD5,
                              "safe_url":"https://fk-res-abroad-cdn.home.mi.com/default/sample.bin?secret=PRIVATE"}}
    assert matching_url(sample)
    assert "PRIVATE" not in json.dumps(metadata(sample))
    for k,v in (("version","3.5.8_0021"),("md5","0"*32),("safe_url","https://mi.com.evil.example/a")):
        wrong={"code":0,"result":{**sample["result"],k:v}}
        assert matching_url(wrong) is None
    assert matching_url({**sample,"code":-8}) is None
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"fixture.zip"
        with zipfile.ZipFile(p,"w") as z:
            z.writestr("rootfs.img",b"hsqs")
        info=inspect_archive(p)
        assert info["format"]=="zip" and info["member_count"]==1 and not info["matches_stock_0017"]
    print("PASS: firmware identity check, URL allowlist, response redaction and archive inspection")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir",type=Path,default=Path("/config"))
    parser.add_argument("--download",action="store_true",help="Save only exact 0017 matching independent MD5")
    parser.add_argument("--inspect",type=Path,help="Inspect an existing local firmware file without network")
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return
    try:
        result=inspect_archive(args.inspect) if args.inspect else run(args.config_dir,args.download)
        print(json.dumps(result,indent=2,allow_nan=False))
    except Exception as e:
        raise SystemExit("Firmware research failed: "+type(e).__name__) from None


if __name__=="__main__":
    main()

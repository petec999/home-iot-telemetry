#!/usr/bin/env python3
"""Read-only Viomi V8 cloud map capability probe.

Uses the existing Robot Vacuum Map Xiaomi session from local HA storage.
No account login, no new token, no robot writes, no map file transfers.
Requests go only to the official regional Xiaomi HTTPS endpoint.
RPC v2 path and encryption follow the upstream Robot Vacuum Map connector.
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


def rpc(server,did,session,endpoint,method,params):
    if method not in ("get_prop","get_map"):
        raise ValueError("Only read methods are permitted")
    if method == "get_prop" and params not in (["sw_info"],["map_id"],["cur_mapid"],["map_num"],["has_map"],["has_newmap"],["remember_map"]):
        raise ValueError("Property not permitted")
    if method == "get_map" and params != []:
        raise ValueError("Unexpected map list parameters")
    path = ("/v2/home/rpc/" if endpoint=="v2" else "/home/rpc/")+did
    payload = {"method":method,"params":params}
    if endpoint == "legacy":
        payload["id"] = secrets.randbelow(999999)+1
    fields,key = signed_fields(path,payload,session["ssecurity"])
    host = "api.io.mi.com" if server=="cn" else server+".api.io.mi.com"
    url = "https://"+host+"/app"+path+"?"+urllib.parse.urlencode(fields)
    cookies = {"userId":session["user_id"],"cUserId":session.get("c_user_id"),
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
    req = urllib.request.Request(url,data=b"",method="POST",headers={
        "Cookie":"; ".join(parts),"User-Agent":"viomi-ha-map-probe APP/com.xiaomi.mihome APPV/10.5.201",
        "Content-Type":"application/x-www-form-urlencoded","Accept-Encoding":"identity",
        "x-xiaomi-protocal-flag-cli":"PROTOCAL-HTTP2",
        "MIOT-ENCRYPT-ALGORITHM":"ENCRYPT-RC4"})
    opener = urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(req,timeout=20) as response:
        raw = response.read(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE:
        raise ValueError("Cloud response too large")
    if raw.lstrip().startswith(b"{"):
        return json.loads(raw)
    return json.loads(rc4(key,base64.b64decode(raw.strip(),validate=True)))


def summarize(value, method, params):
    codes=[]
    depth=0
    while isinstance(value,dict) and depth<4:
        if type(value.get("code")) is int:
            codes.append(value["code"])
        if "result" not in value:
            return {"codes":codes,"result_type":"object_without_result",
                    "field_count":len(value)}
        value=value["result"]
        depth+=1
    result={"codes":codes,"result_type":type(value).__name__}
    if isinstance(value,list):
        result["count"]=len(value)
        if method=="get_map":
            result["maps"]=[{k:v for k,v in m.items()
                             if k in {"id","map_id","mapID","cur"} and
                             (type(v) in (int,bool) or (isinstance(v,str) and re.fullmatch(r"[0-9]{1,20}",v)))}
                            for m in value[:20] if isinstance(m,dict)]
        elif len(value)==1:
            v=value[0]
            if type(v) in (int,float,bool) or v is None:
                result["value"]=v
            elif params==["sw_info"] and isinstance(v,str) and re.fullmatch(r"[0-9.]+_[0-9]+",v):
                result["value"]=v
            elif isinstance(v,str) and re.fullmatch(r"[0-9]{1,20}",v):
                result["value"]=v
    return result


# Only known metadata is printed verbatim. Unknown values remain typed.
DETAIL_SCALARS = {"code","errno","error_code","errorCode","status","state",
                  "map_id","mapID","mapid","map_num","cur","count","has_map",
                  "has_newmap","remember_map"}
DETAIL_CONTAINERS = {"result","data","error","errors","maps","map_list",
                     "mapList","map","response","details"}
ERROR_WORDS = {
    "timeout": r"time[ _-]?out|timed out",
    "unsupported": r"not supported|unsupported|not support|method not found|unknown method",
    "offline": r"offline|not online",
    "invalid_params": r"invalid param|bad param|parameter error",
    "no_response": r"no response|no reply",
    "permission": r"permission denied|unauthorized|forbidden",
}

def response_shape(value, depth=0, field=""):
    """Never emit unknown string values, account IDs, URLs or credentials."""
    if depth >= 6:
        return {"type":type(value).__name__}
    if isinstance(value,dict):
        fields={}
        hidden=0
        for k,v in list(value.items())[:50]:
            if not isinstance(k,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,40}",k):
                hidden+=1
                continue
            if re.search(r"token|secret|password|security|cookie|nonce|sign|url|uid|user|account|mac|did|device",k,re.I):
                fields[k]={"type":type(v).__name__,"redacted":True}
            elif k in DETAIL_CONTAINERS or k in DETAIL_SCALARS or k in {"message","msg","reason","description"}:
                fields[k]=response_shape(v,depth+1,k)
            elif k=="id" and field in {"maps","map_list","mapList","map"}:
                fields[k]=response_shape(v,depth+1,"map_id")
            else:
                fields[k]={"type":type(v).__name__}
                if isinstance(v,(list,dict,str)):
                    fields[k]["length"]=len(v)
        return {"type":"object","field_count":len(value),"fields":fields,
                "omitted_key_count":hidden+max(0,len(value)-50)}
    if isinstance(value,list):
        return {"type":"list","count":len(value),
                "items":[response_shape(v,depth+1,field) for v in value[:5]]}
    if field in DETAIL_SCALARS and (type(value) in (int,bool) or
            isinstance(value,str) and re.fullmatch(r"-?[0-9]{1,20}",value)):
        return {"type":type(value).__name__,"value":value}
    if isinstance(value,str):
        tags=[k for k,p in ERROR_WORDS.items() if re.search(p,value,re.I)] if field in {"error","message","msg","reason","description"} else []
        return {"type":"str","length":len(value),**({"error_tags":tags} if tags else {})}
    return {"type":type(value).__name__}


def probe_details(root):
    server,did,session=load_session(root)
    report={"read_only":True,"endpoints":{}}
    for endpoint in ("v2","legacy"):
        result={}
        report["endpoints"][endpoint]=result
        for method,params,label in (("get_prop",["sw_info"],"sw_info"),("get_map",[],"get_map")):
            try:
                raw=rpc(server,did,session,endpoint,method,params)
                result[label]={"summary":summarize(raw,method,params),
                               "structure":response_shape(raw)}
            except urllib.error.HTTPError as e:
                result[label]={"http_status":e.code}
            except Exception as e:
                result[label]={"error_type":type(e).__name__}
    return report


def probe(root):
    server,did,session=load_session(root)
    def run(endpoint,method,params):
        try:
            return summarize(rpc(server,did,session,endpoint,method,params),method,params)
        except urllib.error.HTTPError as e:
            return {"http_status":e.code}
        except Exception as e:
            # Never include exceptions, request URLs, headers or session data.
            return {"error_type":type(e).__name__}
    report={"model":"viomi.vacuum.v8","endpoints":{},"read_only":True}
    for endpoint in ("v2","legacy"):
        baseline=run(endpoint,"get_prop",["sw_info"])
        result={"sw_info":baseline}
        report["endpoints"][endpoint]=result
        if not isinstance(baseline.get("value"),str):
            continue
        for prop in ("map_id","cur_mapid","map_num","has_map","has_newmap","remember_map"):
            result[prop]=run(endpoint,"get_prop",[prop])
        result["get_map"]=run(endpoint,"get_map",[])
        # A working first endpoint is enough to test the cloud transport.
        break
    return report


def self_test():
    assert rc4(b"Key",b"Plaintext",0).hex()=="bbf316e8d940af0ad3"
    test=b"Viomi V8 test"
    assert rc4(b"abc",rc4(b"abc",test))==test
    fields,key=signed_fields("/v2/home/rpc/123",{"method":"get_map","params":[]},b64(b"abc"))
    assert json.loads(rc4(key,base64.b64decode(fields["data"])))=={"method":"get_map","params":[]}
    assert summarize({"code":0,"result":[{"id":123,"cur":True,"name":"private"}]},"get_map",[])["maps"]==[{"id":123,"cur":True}]
    assert summarize({"code":0,"result":{"result":["3.5.3_0017"]}},"get_prop",["sw_info"])["value"]=="3.5.3_0017"
    detail=response_shape({"code":0,"result":{"error":{"code":-32601,"message":"method not found"},"token":"PRIVATE","device_id":"PRIVATE"}})
    assert detail["fields"]["result"]["fields"]["error"]["fields"]["code"]["value"]==-32601
    assert detail["fields"]["result"]["fields"]["error"]["fields"]["message"]["error_tags"]==["unsupported"]
    assert "PRIVATE" not in json.dumps(detail)
    print("PASS: RC4 vector, request encoding and sanitized response")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir",type=Path,default=Path("/config"))
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--details",action="store_true",help="Compare get_map response structures on both cloud endpoints")
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return
    try:
        print(json.dumps((probe_details if args.details else probe)(args.config_dir),indent=2,allow_nan=False))
    except (ValueError,KeyError,OSError) as exc:
        # Only known validation messages above are safe; other errors are typed.
        raise SystemExit("Local session setup failed ("+type(exc).__name__+"). Check HA config path and map integration session.") from None


if __name__=="__main__":
    main()

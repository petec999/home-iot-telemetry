#!/usr/bin/env python3
"""Recover Growatt daily history from existing HA statistics, with a separate non-overlapping archive."""
import argparse
import base64
import hashlib
import json
import os
import pathlib
import socket
import struct
import sys
import time
import urllib.error
import urllib.request

HOST = "supervisor"
BASE = "http://supervisor/core/api"

def token():
    value = os.environ.get("SUPERVISOR_TOKEN")
    if not value:
        raise RuntimeError("Run in HA Terminal & SSH (SUPERVISOR_TOKEN required)")
    return value

def api(path, body=None, method=None, missing_ok=False):
    req = urllib.request.Request(
        BASE + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"},
        method=method or ("GET" if body is None else "POST"),
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            raw = response.read().decode()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        if missing_ok and exc.code == 404:
            return None
        raise RuntimeError("HA REST " + path + ": HTTP " + str(exc.code)) from None

class WS:
    """Small standard-library RFC6455 client for the local Supervisor proxy."""
    def __init__(self):
        self.sock = socket.create_connection((HOST, 80), timeout=90)
        self.stream = self.sock.makefile("rb")
        key = base64.b64encode(os.urandom(16)).decode()
        headers = (
            "GET /core/websocket HTTP/1.1\r\nHost: supervisor\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + key + "\r\n\r\n"
        )
        self.sock.sendall(headers.encode())
        status = self.stream.readline().decode().strip()
        if not status.startswith("HTTP/1.1 101 "):
            self.close()
            raise RuntimeError("WebSocket handshake failed: " + status)
        response_headers = {}
        while True:
            line = self.stream.readline()
            if line == b"\r\n":
                break
            if not line:
                raise RuntimeError("Incomplete WebSocket handshake")
            k, _, v = line.decode().partition(":")
            response_headers[k.lower()] = v.strip()
        expected = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
        ).digest()).decode()
        if response_headers.get("sec-websocket-accept") != expected:
            raise RuntimeError("WebSocket handshake validation failed")
        first = self.recv_json()
        if first.get("type") == "auth_required":
            self.send_json({"type": "auth", "access_token": token()})
            first = self.recv_json()
        if first.get("type") != "auth_ok":
            raise RuntimeError("WebSocket authentication failed")
        self.request_id = 0

    def close(self):
        self.stream.close()
        self.sock.close()

    def exact(self, count):
        data = self.stream.read(count)
        if len(data) != count:
            raise RuntimeError("WebSocket connection closed")
        return data

    def send_frame(self, opcode, data):
        size = len(data)
        head = bytes([0x80 | opcode])
        if size < 126:
            head += bytes([0x80 | size])
        elif size <= 65535:
            head += bytes([0x80 | 126]) + struct.pack("!H", size)
        else:
            head += bytes([0x80 | 127]) + struct.pack("!Q", size)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def send_json(self, msg):
        self.send_frame(1, json.dumps(msg).encode())

    def recv_json(self):
        parts = bytearray()
        while True:
            first, second = self.exact(2)
            opcode = first & 0x0F
            size = second & 0x7F
            if size == 126:
                size = struct.unpack("!H", self.exact(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self.exact(8))[0]
            if size > 16 * 1024 * 1024:
                raise RuntimeError("WebSocket response too large")
            mask = self.exact(4) if second & 0x80 else None
            data = self.exact(size)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 9:
                self.send_frame(10, data)
                continue
            if opcode == 10:
                continue
            if opcode == 8:
                raise RuntimeError("WebSocket closed by HA")
            if opcode not in (0, 1):
                raise RuntimeError("Unexpected WebSocket frame")
            parts.extend(data)
            if first & 0x80:
                return json.loads(parts)

    def call(self, kind, **kwargs):
        self.request_id += 1
        rid = self.request_id
        self.send_json({"id": rid, "type": kind, **kwargs})
        while True:
            msg = self.recv_json()
            if msg.get("id") != rid:
                continue
            if msg.get("success") is not True:
                raise RuntimeError("WebSocket " + kind + " failed: " +
                                   str(msg.get("error", {}).get("code", "unknown")))
            return msg.get("result")




import copy
import csv
import datetime as dt
import math
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

ZONE=ZoneInfo("Europe/Warsaw")
UTC=dt.timezone.utc
START=dt.date(2026,1,1)
CUTOVER=dt.date(2026,12,3)
OUTAGE_START=dt.date(2026,6,5)
OUTAGE_END=dt.date(2026,6,19)
DAILY="sensor.garaz_total_energy_today"
LIFE="sensor.garaz_total_lifetime_energy_output"
SOLIS_DAILY="sensor.solis_energy_today"
SOLIS_TOTAL="sensor.solis_energy_total"
GROTT="sensor.vwhhd9u00p_generated_energy_total"
GROTT_DAILY="sensor.vwhhd9u00p_generated_energy_today"
ARCHIVE="pv_history:growatt_archive_2026"
ARCHIVE_NAME="Growatt - archiwum 2026 (rekonstrukcja)"
MAX_DAY=120.0
MAX_HOUR=12.0
# Daily production is the requested resolution. Historical hourly allocation is
# measured where supported, otherwise estimated; provenance is retained locally.

def timestamp(x):
    if isinstance(x,(int,float)) and not isinstance(x,bool):
        return int(round(x/1000 if x>1e12 else x))
    return int(round(dt.datetime.fromisoformat(x.replace("Z","+00:00")).timestamp()))

def iso(t):
    return dt.datetime.fromtimestamp(t,UTC).isoformat()

def midnight(d):
    return int(dt.datetime.combine(d,dt.time(),tzinfo=ZONE).timestamp())

def local_day(t):
    return dt.datetime.fromtimestamp(t,ZONE).date()

def dates(a,b):
    return [a+dt.timedelta(days=i) for i in range((b-a).days)]

def num(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def valid(x):
    return num(x) and 0<=x<=MAX_DAY

def units(x):
    return int(math.floor(x*10+.500000001))

def root_dir():
    for d in (pathlib.Path("/config"),pathlib.Path("/homeassistant")):
        if (d/".storage").is_dir():
            return d
    raise RuntimeError("HA configuration directory not accessible")

def stat_query(ws,ids,start,end,period,types=("state","sum","change")):
    result=ws.call("recorder/statistics_during_period",statistic_ids=list(ids),
                   start_time=iso(start),end_time=iso(end),period=period,types=list(types))
    if not isinstance(result,dict):
        raise RuntimeError("Unexpected statistics response")
    return {k:[r for r in v if start<=timestamp(r["start"])<end]
            for k,v in result.items() if isinstance(v,list)}

def stat_meta(ws):
    return {x["statistic_id"]:x for x in ws.call("recorder/list_statistic_ids",statistic_type="sum")
            if isinstance(x,dict) and x.get("statistic_id")}

def energy_stat(meta,e):
    r=meta.get(e,{})
    return r.get("has_sum") and r.get("statistics_unit_of_measurement",r.get("unit_of_measurement"))=="kWh"

def preferences(ws):
    p=ws.call("energy/get_prefs")
    if not isinstance(p,dict) or not isinstance(p.get("energy_sources"),list):
        raise RuntimeError("Unexpected Energy preferences")
    return p

def meter_export(p,meta):
    grids=[g for g in p["energy_sources"] if g.get("type")=="grid"]
    if len(grids)!=1:
        raise RuntimeError("System Energy must first use one verified Tauron grid connection (rebuild-system-energy.py)")
    g=grids[0]
    imp=g.get("stat_energy_from") or ""
    exp=g.get("stat_energy_to") or ""
    if not (imp.startswith("tauron_importer:") and imp.endswith("_consumption")
            and "_balanced_" not in imp and exp==imp.removesuffix("_consumption")+"_generation"):
        raise RuntimeError("System Energy is not using the verified unbalanced Tauron import/export statistics")
    if not all(energy_stat(meta,e) for e in (imp,exp)):
        raise RuntimeError("Tauron statistics missing")
    return exp

def plan_energy(p,meta):
    sources=copy.deepcopy(p["energy_sources"])
    solar=[g for g in sources if g.get("type")=="solar"]
    ids=[g.get("stat_energy_from") for g in solar]
    if ids.count(SOLIS_TOTAL)!=1 or ids.count(GROTT)!=1 or ids.count(ARCHIVE)>1 or any(
            e not in {SOLIS_TOTAL,GROTT,ARCHIVE} for e in ids):
        raise RuntimeError("Expected one Solis lifetime source and one Grott lifetime source; rebuild system Energy first")
    if not all(energy_stat(meta,e) for e in (SOLIS_TOTAL,GROTT)):
        raise RuntimeError("Inverter lifetime statistics missing")
    if ARCHIVE not in ids:
        sources.append({"type":"solar","name":ARCHIVE_NAME,
                        "stat_energy_from":ARCHIVE,"config_entry_solar_forecast":None})
    return sources

def map_daily(data,e):
    out={}
    for r in data.get(e,[]):
        d=local_day(timestamp(r["start"]))
        if d in out:
            raise RuntimeError("Duplicate daily statistics for "+e)
        out[d]=r
    return out

def field(mapping,d,k):
    return mapping.get(d,{}).get(k)

def allocate(total,keys,weights,minimum=None,maximum=None):
    """Integer largest-remainder allocation; exact sum and fixed lower bounds."""
    keys=list(keys)
    minimum=minimum or {}
    if total<0 or sum(minimum.get(k,0) for k in keys)>total or (not keys and total):
        raise RuntimeError("Infeasible allocation")
    if maximum is not None and total>maximum*len(keys):
        raise RuntimeError("Allocation exceeds plausible limit")
    result={}
    active=keys[:]
    remain=total
    while active:
        w={k:max(float(weights.get(k,0)),.01) for k in active}
        sw=sum(w.values())
        below=[k for k in active if remain*w[k]/sw<minimum.get(k,0)-1e-8]
        if below:
            for k in below:
                result[k]=minimum.get(k,0)
                remain-=result[k]
                active.remove(k)
            if remain<0:
                raise RuntimeError("Allocation lower bounds exceed residual")
            continue
        if maximum is not None:
            above=[k for k in active if remain*w[k]/sw>maximum+1e-8]
            if above:
                for k in above:
                    result[k]=maximum
                    remain-=maximum
                    active.remove(k)
                continue
        raw={k:remain*w[k]/sw for k in active}
        result.update({k:math.floor(x) for k,x in raw.items()})
        left=remain-sum(result[k] for k in active)
        order=sorted(active,key=lambda k:(-(raw[k]%1),k))
        for k in order[:left]:
            result[k]+=1
        break
    if sum(result.values())!=total or any(result[k]<minimum.get(k,0) for k in keys):
        raise RuntimeError("Allocation did not preserve total")
    if maximum is not None and any(x>maximum for x in result.values()):
        raise RuntimeError("Allocation exceeds limit")
    return result

def reconstruct(all_days,daily,life,solis,export):
    value={}
    method={}
    floors={}
    anchors=[]
    partial=set()
    outage_base=field(life,OUTAGE_START-dt.timedelta(days=1),"state")
    for idx,d in enumerate(all_days):
        raw=field(daily,d,"state")
        cumulative=field(life,d,"state")
        s=field(solis,d,"state")
        ex=field(export,d,"change")
        lower=max(0,math.ceil((ex-s-.15)*10-1e-6)) if valid(s) and num(ex) and ex>=0 else 0
        floors[d]=max(lower,units(raw) if valid(raw) else 0)
        if OUTAGE_START<=d<=OUTAGE_END:
            if raw!=0 or not num(cumulative) or not num(outage_base) or abs(cumulative-outage_base)>.05:
                raise RuntimeError("Confirmed cable-outage interval conflicts with original data: "+str(d))
            value[d]=0
            method[d]="confirmed_outage"
            continue
        if valid(raw) and raw>0:
            # A PV total below metered grid export indicates an incomplete
            # day. Treat the observed value as a floor rather than an anchor.
            if lower>units(raw)+2:
                partial.add(d)
                continue
            value[d]=units(raw)
            method[d]="daily_state"
            if num(cumulative) and cumulative>0:
                anchors.append((idx,d,units(cumulative)))
    if len(anchors)<2 or anchors[-1][1]!=all_days[-1]:
        raise RuntimeError("Insufficient valid cumulative counter anchors through cutover day")
    for a,b in zip(anchors,anchors[1:]):
        ia,da,va=a
        ib,db,vb=b
        segment=all_days[ia+1:ib+1]
        unknown=[d for d in segment if d not in value]
        residual=vb-va-sum(value[d] for d in segment if d in value)
        if not unknown:
            if abs(residual)>1:
                raise RuntimeError("Unresolved counter conflict "+str(da)+" -> "+str(db))
            continue
        minv={d:floors[d] for d in unknown}
        weights={d:max(.05,field(solis,d,"state") or 0) for d in unknown}
        if residual<sum(minv.values()) or residual>units(MAX_DAY)*len(unknown):
            raise RuntimeError("Cannot reconcile counter interval "+str(da)+" -> "+str(db))
        alloc=allocate(residual,unknown,weights,minv,units(MAX_DAY))
        for d in unknown:
            value[d]=alloc[d]
            method[d]=("partial_day_repaired" if d in partial else
                       "counter_zero" if residual==0 else
                       "counter_single_day" if len(unknown)==1 else "counter_split")
    ratios=[]
    for d in all_days:
        s=field(solis,d,"state")
        if method.get(d)=="daily_state" and valid(s) and s>=2:
            ratio=value[d]/10/s
            if .4<=ratio<=2.5:
                ratios.append(ratio)
    if len(ratios)<20:
        raise RuntimeError("Too few paired Solis/Growatt days to estimate missing early days")
    ratios.sort()
    ratio=ratios[len(ratios)//2]
    for d in all_days:
        if d in value:
            continue
        s=field(solis,d,"state")
        raw=field(daily,d,"state")
        if raw==0 and valid(s) and s<=2 and floors[d]==0:
            value[d]=0
            method[d]="reported_zero_unconfirmed"
        else:
            if not valid(s):
                raise RuntimeError("No defensible estimate for "+str(d))
            value[d]=max(floors[d],units(min(MAX_DAY,s*ratio)))
            method[d]="solis_estimate"
    if len(value)!=len(all_days) or any(x<0 or x>units(MAX_DAY) for x in value.values()):
        raise RuntimeError("Invalid reconstructed daily series")
    for d in all_days:
        s=field(solis,d,"state")
        ex=field(export,d,"change")
        if valid(s) and num(ex) and value[d]/10+s<ex-.3:
            raise RuntimeError("Remaining inconsistent daily PV/export balance: "+str(d))
    return value,method,ratio

def cutover(ws,daily,life,values):
    a=midnight(CUTOVER)
    b=midnight(CUTOVER+dt.timedelta(days=1))
    stats=stat_query(ws,[GROTT,GROTT_DAILY],a,b,"hour")
    rows=sorted(stats.get(GROTT,[]),key=lambda r:timestamp(r["start"]))
    today=sorted(stats.get(GROTT_DAILY,[]),key=lambda r:timestamp(r["start"]))
    if not rows or not today:
        raise RuntimeError("Grott cutover-day statistics missing")
    first=timestamp(rows[0]["start"])
    # Import must never touch a native Grott hour.
    if not (a<first<b and first%3600==0):
        raise RuntimeError("Unexpected first native Grott statistics hour")
    delta=[r.get("change") for r in rows]
    if any(not num(x) or x<-.00001 or x>MAX_HOUR for x in delta):
        raise RuntimeError("Invalid native Grott changes")
    observed=sum(delta)
    cloud_day=field(daily,CUTOVER,"state")
    cloud_life=field(life,CUTOVER,"state")
    grott_life=rows[-1].get("state")
    grott_day=today[-1].get("state")
    if not all(num(x) for x in (cloud_day,cloud_life,grott_life,grott_day)):
        raise RuntimeError("Cannot validate cloud/local overlap")
    if abs(cloud_life-grott_life)>.11 or abs(cloud_day-grott_day)>.11:
        raise RuntimeError("Cloud and local end-of-cutover readings disagree")
    if abs(cloud_day-values[CUTOVER]/10)>.11:
        raise RuntimeError("Cutover daily value is not a direct confirmed reading")
    missing=values[CUTOVER]*100-int(round(observed*1000))
    if missing<0 or missing>MAX_DAY*1000:
        raise RuntimeError("Invalid production before Grott first recorded hour")
    # Verify original Grott archive contains no earlier periods. If a separate
    # historic import has already modified native Grott, stop to avoid overlap.
    older=stat_query(ws,[GROTT],midnight(START),first,"day")
    # Daily aggregation can include the cutover day even for a partial range:
    # only consider dates strictly earlier than the cutover date.
    if any(local_day(timestamp(x["start"]))<CUTOVER for x in older.get(GROTT,[])):
        raise RuntimeError("Native Grott already has pre-cutover history; do not duplicate")
    print("CUTOVER:",iso(first),"cloud full day",cloud_day,"native recorded",round(observed,3),
          "archive morning",round(missing/1000,3))
    return first,missing,rows

def hourly_sources(ws,first):
    d=START
    result={DAILY:{},SOLIS_DAILY:{}}
    while midnight(d)<first:
        next_day=min(d+dt.timedelta(days=31),CUTOVER+dt.timedelta(days=1))
        a=midnight(d)
        b=min(midnight(next_day),first)
        data=stat_query(ws,[DAILY,SOLIS_DAILY],a,b,"hour",("change","state"))
        for e in result:
            for r in data.get(e,[]):
                t=timestamp(r["start"])
                if t%3600:
                    raise RuntimeError("Unaligned original hourly statistic")
                if t in result[e]:
                    raise RuntimeError("Duplicate original hourly statistic")
                result[e][t]=r.get("change")
        d=next_day
    return result

def hourly_profile(d,hours,target,method,src):
    direct=src[DAILY]
    solar=src[SOLIS_DAILY]
    if target==0:
        return {h:0 for h in hours},"zero"
    if not hours:
        raise RuntimeError("No historical hour for "+str(d))
    vals=[direct[h] for h in hours if h in direct]
    # Use original cloud hour increments only on measured, complete-consistent
    # days; do not carry delayed lifetime-counter jumps into hourly charts.
    if method=="daily_state" and vals and all(num(v) and -.00001<=v<=MAX_HOUR for v in vals) and abs(sum(vals)*1000-target)<=110:
        weights={h:max(0,direct.get(h,0) or 0) for h in hours}
        profile="cloud_hourly_consistent"
    elif d==CUTOVER and vals and all(num(v) and -.00001<=v<=MAX_HOUR for v in vals) and sum(vals)>0:
        weights={h:max(0,direct.get(h,0) or 0) for h in hours}
        profile="cloud_hourly_scaled_cutover"
    else:
        weights={h:(max(0,solar[h]) if num(solar.get(h)) and 0<solar[h]<=MAX_HOUR else 0) for h in hours}
        profile="solis_hourly_scaled"
        if sum(weights.values())==0:
            # Very rare: no useful hourly profile. Represent only a broad
            # daylight-shaped estimate, never call this a measured hour.
            weights={h:max(0,1-abs(dt.datetime.fromtimestamp(h,ZONE).hour+0.5-12.5)/5)
                     for h in hours}
            profile="daylight_estimate"
    active=[h for h in hours if weights.get(h,0)>0]
    if not active:
        active=hours
        weights={h:1 for h in hours}
        profile="unresolved_hourly_uniform"
    # If a sparse hourly profile could not accommodate the daily energy at a
    # plausible rate, prefer the independent Solis profile instead.
    if target>int(MAX_HOUR*1000)*len(active):
        weights={h:(max(0,solar[h]) if num(solar.get(h)) and 0<solar[h]<=MAX_HOUR else 0) for h in hours}
        active=[h for h in hours if weights[h]>0]
        profile="solis_hourly_scaled"
    if target>int(MAX_HOUR*1000)*len(active):
        weights={h:max(0,1-abs(dt.datetime.fromtimestamp(h,ZONE).hour+0.5-12.5)/6)
                 for h in hours}
        active=[h for h in hours if weights[h]>0]
        profile="daylight_estimate"
    if target>int(MAX_HOUR*1000)*len(active):
        raise RuntimeError("No plausible hourly distribution for "+str(d))
    if not active:
        raise RuntimeError("No available hourly distribution for "+str(d))
    shares=allocate(target,active,weights,maximum=int(MAX_HOUR*1000))
    return {h:shares.get(h,0) for h in hours},profile

def build_archive(all_days,values,methods,first,morning,src):
    running=0
    baseline=midnight(START)-3600
    rows=[{"start":iso(baseline),"state":0.0,"sum":0.0}]
    audit={}
    for d in all_days:
        hours=list(range(midnight(d),min(midnight(d+dt.timedelta(days=1)),first),3600))
        target=morning if d==CUTOVER else values[d]*100
        alloc,profile=hourly_profile(d,hours,target,methods[d],src)
        for h in hours:
            running+=alloc[h]
            rows.append({"start":iso(h),"state":alloc[h]/1000,"sum":running/1000})
        audit[d]={"archive_kwh":target/1000,"hourly_profile":profile}
    if timestamp(rows[-1]["start"])!=first-3600:
        raise RuntimeError("Archive and native Grott would not join without a gap")
    if abs(running/1000-(sum(values[d] for d in all_days if d<CUTOVER)/10+morning/1000))>.0001:
        raise RuntimeError("Archive total mismatch")
    return rows,audit

def existing_rows(ws,first):
    a=midnight(START)-3600
    result=stat_query(ws,[ARCHIVE],a,first,"hour",("state","sum"))
    # Explicitly disallow any existing archive data in the native interval.
    later=stat_query(ws,[ARCHIVE],first,max(first+3600,int(time.time())+3600),"hour",("state","sum"))
    if later.get(ARCHIVE):
        raise RuntimeError("Existing archive overlaps native Grott; no changes made")
    return {timestamp(x["start"]):x for x in result.get(ARCHIVE,[])}

def same_row(a,b):
    return all(num(a.get(k)) and abs(a[k]-b[k])<.00051 for k in ("state","sum"))

def missing_rows(existing,rows):
    planned={timestamp(x["start"]):x for x in rows}
    for t,x in existing.items():
        if t not in planned or not same_row(x,planned[t]):
            raise RuntimeError("Existing archive differs from calculated plan; will not overwrite at "+iso(t))
    return [x for t,x in planned.items() if t not in existing]

def write_backup(root,prefs,rows,all_days,daily,life,solis,export,values,methods,audit,ratio,first,native):
    folder=root/"lovelace-backups"
    folder.mkdir(exist_ok=True)
    tag="growatt-history-"+str(time.time_ns())
    csv_path=folder/(tag+".csv")
    data=[]
    for d in all_days:
        data.append({"date":d.isoformat(),
            "cloud_daily_state":field(daily,d,"state"),"cloud_recorder_change":field(daily,d,"change"),
            "cloud_lifetime":field(life,d,"state"),"solis_daily":field(solis,d,"state"),
            "tauron_export":field(export,d,"change"),"reconstructed_daily_kwh":values[d]/10,
            "daily_method":methods[d],**audit[d]})
    with open(csv_path,"x",encoding="utf-8",newline="") as f:
        os.chmod(csv_path,0o600)
        writer=csv.DictWriter(f,fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)
    backup=folder/(tag+".json")
    fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump({"old_energy_preferences":prefs,"archive_statistic_id":ARCHIVE,
                   "first_native_hour":iso(first),"solis_ratio":ratio,
                   "daily_audit":data,"native_cutover_rows":native,"archive_rows":rows},f,ensure_ascii=False,indent=2)
    print("Backup:",backup)
    print("Daily provenance:",csv_path)

def verify(ws,rows,first,all_days,values,morning):
    for attempt in range(25):
        current=existing_rows(ws,first)
        missing=missing_rows(current,rows)
        if not missing:
            break
        if attempt==24:
            raise RuntimeError("Recorder has not confirmed all archive rows; Energy was not changed; rerun safely")
        time.sleep(2)
    data=stat_query(ws,[ARCHIVE],midnight(START),midnight(CUTOVER+dt.timedelta(days=1)),"day",("change","sum"))
    observed=map_daily(data,ARCHIVE)
    for d in all_days:
        expected=morning/1000 if d==CUTOVER else values[d]/10
        x=field(observed,d,"change")
        if not num(x) or abs(x-expected)>.002:
            raise RuntimeError("Daily archive total not verified for "+str(d))
    print("VERIFIED: all",len(rows),"hourly records and",len(all_days),"daily totals; no native overlap.")

def main(apply):
    root=root_dir()
    ws=WS()
    try:
        meta=stat_meta(ws)
        prefs=preferences(ws)
        export_id=meter_export(prefs,meta)
        sources=plan_energy(prefs,meta)
        required=[DAILY,LIFE,SOLIS_DAILY,export_id,GROTT,GROTT_DAILY]
        if not all(energy_stat(meta,e) for e in required):
            raise RuntimeError("Required historical source metadata missing")
        all_days=dates(START,CUTOVER+dt.timedelta(days=1))
        raw=stat_query(ws,required,midnight(START),midnight(CUTOVER+dt.timedelta(days=1)),"day")
        daily,life,solis,export=[map_daily(raw,e) for e in (DAILY,LIFE,SOLIS_DAILY,export_id)]
        values,methods,ratio=reconstruct(all_days,daily,life,solis,export)
        first,morning,native=cutover(ws,daily,life,values)
        print("Historic reconstruction through",CUTOVER-dt.timedelta(days=1),
              "kWh",round(sum(values[d] for d in all_days if d<CUTOVER)/10,1))
        print("Daily methods:",dict(Counter(methods[d] for d in all_days if d<CUTOVER)))
        print("Solis ratio for unanchored days:",round(ratio,4))
        print("June 5-19 locked at zero based on confirmed cable outage and flat original meter.")
        print("Dec 2 recovered:",values[CUTOVER-dt.timedelta(days=1)]/10,"kWh")
        print("Monthly Growatt (daily reconstruction):")
        for month in range(1,13):
            subtotal=sum(values[d] for d in all_days if d.month==month and d<CUTOVER)/10
            print(f"  {month:02d}: {subtotal:.1f} kWh")
        src=hourly_sources(ws,first)
        rows,audit=build_archive(all_days,values,methods,first,morning,src)
        print("Historical hourly profiles (days):",dict(Counter(v["hourly_profile"] for v in audit.values())))
        print("Archive records:",len(rows),"total kWh",rows[-1]["sum"],"last hour",rows[-1]["start"])
        existing=existing_rows(ws,first)
        pending=missing_rows(existing,rows)
        print("Records to import:",len(pending),"existing identical:",len(existing))
        if not apply:
            print("AUDIT ONLY - no changes. Use --apply to import and connect archive.")
            return
        write_backup(root,prefs,rows,all_days,daily,life,solis,export,values,methods,audit,ratio,first,native)
        if pending:
            metadata={"statistic_id":ARCHIVE,"source":"pv_history","name":ARCHIVE_NAME,
                      "unit_of_measurement":"kWh","unit_class":"energy","has_sum":True,"mean_type":0}
            for offset in range(0,len(pending),500):
                ws.call("recorder/import_statistics",metadata=metadata,stats=pending[offset:offset+500])
                print("Queued archive rows:",min(offset+500,len(pending)),"/",len(pending))
        verify(ws,rows,first,all_days,values,morning)
        if not energy_stat(stat_meta(ws),ARCHIVE):
            raise RuntimeError("Archive metadata not confirmed; Energy unchanged")
        if preferences(ws)!=prefs:
            raise RuntimeError("Energy preferences changed concurrently; archive safe but not attached")
        if sources!=prefs["energy_sources"]:
            ws.call("energy/save_prefs",energy_sources=sources)
        saved=preferences(ws)
        if len(saved["energy_sources"])!=len(sources) or any(
            not all(a.get(k)==v for k,v in b.items()) for a,b in zip(saved["energy_sources"],sources)):
            raise RuntimeError("Energy preferences save not verified; backup available")
        if saved.get("device_consumption")!=prefs.get("device_consumption") or saved.get("device_consumption_water")!=prefs.get("device_consumption_water"):
            raise RuntimeError("Unexpected device preferences change; backup available")
        print("PASS: archive attached to system /energy; native Grott and original cloud history untouched.")
        print("Historical daily totals include documented estimates; estimated hourly profiles are not precise measurements.")
        print("Refresh /energy and choose an older date. No restart and no cloud login.")
    finally:
        ws.close()

def self_test():
    assert allocate(10,["a","b"],{"a":1,"b":1})=={"a":5,"b":5}
    assert allocate(10,["a","b"],{"a":9,"b":1},{"b":4})=={"b":4,"a":6}
    assert allocate(10,["a","b"],{"a":9,"b":1},maximum=6)=={"a":6,"b":4}
    d=dt.date(2026,3,29)
    assert (midnight(d+dt.timedelta(days=1))-midnight(d))//3600==23
    d=dt.date(2026,10,25)
    assert (midnight(d+dt.timedelta(days=1))-midnight(d))//3600==25
    t=midnight(START)-3600
    r=[{"start":iso(t),"state":0.0,"sum":0.0}]
    assert missing_rows({},r)==r
    assert missing_rows({t:r[0]},r)==[]
    try:
        missing_rows({t:{**r[0],"sum":1}},r)
    except RuntimeError:
        pass
    else:
        raise AssertionError("Mismatching archive was not rejected")
    hs=list(range(midnight(START),midnight(START)+24*3600,3600))
    a,p=hourly_profile(START,hs,2000,"daily_state",{DAILY:{hs[10]:1.2,hs[11]:.8},SOLIS_DAILY:{}})
    assert sum(a.values())==2000 and a[hs[10]]==1200 and a[hs[11]]==800 and p=="cloud_hourly_consistent"
    a,p=hourly_profile(START,hs,3000,"counter_split",{DAILY:{},SOLIS_DAILY:{hs[10]:1,hs[11]:2}})
    assert sum(a.values())==3000 and a[hs[10]]==1000 and a[hs[11]]==2000
    # Simulated consecutive anchors, missing day and physically incomplete day.
    ds=dates(dt.date(2026,2,1),dt.date(2026,2,27))
    s={d:{"state":10.0} for d in ds}
    c={d:{"state":12.0} for d in ds}
    l={d:{"state":1000+12*i} for i,d in enumerate(ds)}
    e={d:{"change":10.0} for d in ds}
    del c[ds[5]]
    del l[ds[5]]
    c[ds[10]]={"state":1.0}
    l[ds[10]]={"state":l[ds[9]]["state"]+1}
    e[ds[10]]={"change":20.0}
    v,m,_=reconstruct(ds,c,l,s,e)
    assert v[ds[5]]==120 and m[ds[5]]=="counter_single_day"
    assert v[ds[10]]==120 and m[ds[10]]=="partial_day_repaired"
    assert sum(v.values())==len(ds)*120
    print("PASS: allocation, outage-independent reconstruction, overlap prevention and DST self-tests.")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    try:
        self_test()
        if not args.self_test:
            main(args.apply)
    except Exception as exc:
        print("ERROR:",type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

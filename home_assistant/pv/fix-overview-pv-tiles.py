#!/usr/bin/env python3
"""Repair only PV overview tiles: live/night power and persistent dated daily display."""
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
import math
from datetime import datetime

def read_dashboards(ws,root):
    raw=ws.call("lovelace/dashboards/list")
    if not isinstance(raw,list):
        raise RuntimeError("Unexpected dashboard list")
    result={}
    for d in raw:
        path=d.get("url_path")
        if not isinstance(path,str) or d.get("mode")!="storage" or path=="energy":
            continue
        try:
            cfg=ws.call("lovelace/config",url_path=path)
        except RuntimeError as exc:
            print("SKIP dashboard:",path,str(exc))
            continue
        if isinstance(cfg,dict) and isinstance(cfg.get("views"),list):
            result[path]=cfg
    # Older default dashboard can be absent from list. Confirm stored config exists.
    if "lovelace" not in result and (root/".storage/lovelace").is_file():
        try:
            cfg=ws.call("lovelace/config")
            if isinstance(cfg,dict) and isinstance(cfg.get("views"),list):
                result[None]=cfg
        except RuntimeError as exc:
            print("SKIP default dashboard:",str(exc))
    return result

POWER_STATE = "{% set t=as_timestamp(now()) %}\n{% set night=is_state('sun.sun','below_horizon') %}\n{% set p=namespace(s=none,g=none) %}\n{% for group,entity,unit,scale,age,source in [\n('s','sensor.solis_inverter_load_power','kW',1000,180,''),\n('s','sensor.solis_ac_output_total_power','W',1,1800,'sensor.solis_timestamp_measurements_received'),\n('g','sensor.vwhhd9u00p_pv_output_actual','W',1,720,'sensor.vwhhd9u00p_grott_last_data_push'),\n('g','sensor.garaz_total_output_power','W',1,900,'')] %}\n{% set v=states(entity) %}\n{% set reported=as_timestamp(states[entity].last_reported,0) if states[entity] is not none else 0 %}\n{% set measured=as_timestamp(states(source),0) if source else reported %}\n{% if source=='sensor.solis_timestamp_measurements_received' %}{% set measured=states(source)|float(0) %}{% endif %}\n{% if is_number(v) and state_attr(entity,'unit_of_measurement')==unit and 0<=v|float(0)*scale<=20000 and 0<=t-reported<=age and 0<=t-measured<=age %}\n{% if group=='s' and p.s is none %}{% set p.s=v|float(0)*scale %}{% elif group=='g' and p.g is none %}{% set p.g=v|float(0)*scale %}{% endif %}\n{% endif %}\n{% endfor %}\n{{ ((p.s|float(0))+(p.g|float(0)))|round(1) if night or (p.s is not none and p.g is not none) else none }}"
POWER_AVAIL = "{% set t=as_timestamp(now()) %}\n{% set night=is_state('sun.sun','below_horizon') %}\n{% set p=namespace(s=none,g=none) %}\n{% for group,entity,unit,scale,age,source in [\n('s','sensor.solis_inverter_load_power','kW',1000,180,''),\n('s','sensor.solis_ac_output_total_power','W',1,1800,'sensor.solis_timestamp_measurements_received'),\n('g','sensor.vwhhd9u00p_pv_output_actual','W',1,720,'sensor.vwhhd9u00p_grott_last_data_push'),\n('g','sensor.garaz_total_output_power','W',1,900,'')] %}\n{% set v=states(entity) %}\n{% set reported=as_timestamp(states[entity].last_reported,0) if states[entity] is not none else 0 %}\n{% set measured=as_timestamp(states(source),0) if source else reported %}\n{% if source=='sensor.solis_timestamp_measurements_received' %}{% set measured=states(source)|float(0) %}{% endif %}\n{% if is_number(v) and state_attr(entity,'unit_of_measurement')==unit and 0<=v|float(0)*scale<=20000 and 0<=t-reported<=age and 0<=t-measured<=age %}\n{% if group=='s' and p.s is none %}{% set p.s=v|float(0)*scale %}{% elif group=='g' and p.g is none %}{% set p.g=v|float(0)*scale %}{% endif %}\n{% endif %}\n{% endfor %}\n{{ night or (p.s is not none and p.g is not none) }}"
DAY_STATE = "{% set day=now().date() %}\n{% set d=day|string %}\n{% set rise=as_datetime(state_attr('sun.sun','next_rising'),none) %}\n{% set after_rise=is_state('sun.sun','above_horizon') or (is_state('sun.sun','below_horizon') and rise is not none and as_local(rise).date()>day) %}\n{% set text=states('input_text.pv_kafelki_dzien_cache') %}\n{% set raw=text[7:]|from_json({}) if text.startswith('pvday1:') else {} %}\n{% set old=raw if raw is mapping and raw.get('d')==d and after_rise else {} %}\n{% set s0=old.get('s',0)|float(0) %}{% set g0=old.get('g',0)|float(0) %}\n{% set v=namespace(s=s0 if 0<=s0<=150 else 0,g=g0 if 0<=g0<=150 else 0) %}\n{% if after_rise %}\n{% for group,e,source in [\n('s','sensor.solis_inverter_today_production',''),\n('s','sensor.solis_energy_today','sensor.solis_timestamp_measurements_received'),\n('g','sensor.vwhhd9u00p_generated_energy_today','sensor.vwhhd9u00p_grott_last_data_push'),\n('g','sensor.garaz_total_energy_today',''),\n('g','sensor.pv_audit_growatt_energy_today','')] %}\n{% set z=states(e) %}\n{% set st=states[e] %}\n{% set measured=states(source)|float(0) if source=='sensor.solis_timestamp_measurements_received' else as_timestamp(states(source),0) if source else 0 %}\n{% set day_ok=st is not none and as_local(st.last_reported).date()==day and (z|float(0)==0 or as_local(st.last_changed).date()==day) %}\n{% if source %}{% set day_ok=day_ok and measured>0 and as_local(as_datetime(measured)).date()==day %}{% endif %}\n{% if day_ok and is_number(z) and state_attr(e,'unit_of_measurement')=='kWh' and 0<=z|float(0)<=150 %}\n{% if group=='s' %}{% set v.s=[v.s,z|float(0)]|max %}{% else %}{% set v.g=[v.g,z|float(0)]|max %}{% endif %}\n{% endif %}\n{% endfor %}\n{% endif %}\n{{ (v.s+v.g)|round(2) }}"
CACHE_STATE = "{% set day=now().date() %}\n{% set d=day|string %}\n{% set rise=as_datetime(state_attr('sun.sun','next_rising'),none) %}\n{% set after_rise=is_state('sun.sun','above_horizon') or (is_state('sun.sun','below_horizon') and rise is not none and as_local(rise).date()>day) %}\n{% set text=states('input_text.pv_kafelki_dzien_cache') %}\n{% set raw=text[7:]|from_json({}) if text.startswith('pvday1:') else {} %}\n{% set old=raw if raw is mapping and raw.get('d')==d and after_rise else {} %}\n{% set s0=old.get('s',0)|float(0) %}{% set g0=old.get('g',0)|float(0) %}\n{% set v=namespace(s=s0 if 0<=s0<=150 else 0,g=g0 if 0<=g0<=150 else 0) %}\n{% if after_rise %}\n{% for group,e,source in [\n('s','sensor.solis_inverter_today_production',''),\n('s','sensor.solis_energy_today','sensor.solis_timestamp_measurements_received'),\n('g','sensor.vwhhd9u00p_generated_energy_today','sensor.vwhhd9u00p_grott_last_data_push'),\n('g','sensor.garaz_total_energy_today',''),\n('g','sensor.pv_audit_growatt_energy_today','')] %}\n{% set z=states(e) %}\n{% set st=states[e] %}\n{% set measured=states(source)|float(0) if source=='sensor.solis_timestamp_measurements_received' else as_timestamp(states(source),0) if source else 0 %}\n{% set day_ok=st is not none and as_local(st.last_reported).date()==day and (z|float(0)==0 or as_local(st.last_changed).date()==day) %}\n{% if source %}{% set day_ok=day_ok and measured>0 and as_local(as_datetime(measured)).date()==day %}{% endif %}\n{% if day_ok and is_number(z) and state_attr(e,'unit_of_measurement')=='kWh' and 0<=z|float(0)<=150 %}\n{% if group=='s' %}{% set v.s=[v.s,z|float(0)]|max %}{% else %}{% set v.g=[v.g,z|float(0)]|max %}{% endif %}\n{% endif %}\n{% endfor %}\n{% endif %}\npvday1:{{ dict(d=d,s=v.s|round(3),g=v.g|round(3))|to_json }}"

CACHE='input_text.pv_kafelki_dzien_cache'
CACHE_ID='pv_kafelki_dzien_cache'
CACHE_NAME='PV Kafelki Dzien Cache'
AUTO='pv_kafelki_dzien_cache_v1'
DESC='Managed PV overview dated daily cache v1. Display only.'
PWR='sensor.pv_kafelki_moc'
DAY='sensor.pv_kafelki_dzis'
FLOW='/config/config_entries/flow'
SPECS={
    PWR: {'name':'PV Kafelki Moc','state':POWER_STATE,
          'unit_of_measurement':'W','device_class':'power',
          'additional_options':{'availability':POWER_AVAIL}},
    DAY: {'name':'PV Kafelki Dzis','state':DAY_STATE,
          'unit_of_measurement':'kWh','device_class':'energy'}
}
TILES={
    'Produkcja PV teraz':(PWR,{'sensor.sum_produkcja_chwilowa',
        'sensor.pv_produkcja_moc_chwilowa','sensor.sum_pv_current_production',PWR}),
    'Produkcja PV dziś':(DAY,{'sensor.produkcja_pv_suma_dzienna',
        'sensor.pv_audit_produkcja_dzienna',DAY})
}
SOURCES=['sensor.solis_inverter_today_production','sensor.solis_energy_today',
         'sensor.solis_timestamp_measurements_received',
         'sensor.vwhhd9u00p_generated_energy_today',
         'sensor.vwhhd9u00p_grott_last_data_push',
         'sensor.garaz_total_energy_today','sensor.pv_audit_growatt_energy_today','sun.sun']

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def states_map():
    return {s['entity_id']:s for s in api('/states')}

def root_dir():
    for root in (pathlib.Path('/config'),pathlib.Path('/homeassistant')):
        if (root/'.storage/core.config_entries').is_file(): return root
    raise RuntimeError('Brak konfiguracji HA')

def render(template):
    req=urllib.request.Request(BASE+'/template',data=json.dumps({'template':template}).encode(),
        headers={'Authorization':'Bearer '+token(),'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=40) as r: return r.read(100000).decode().strip()

def parse_cache(raw):
    require(isinstance(raw,str) and raw.startswith('pvday1:') and len(raw)<=255,'Nieprawidlowy cache')
    d=json.loads(raw[7:])
    datetime.strptime(d['d'],'%Y-%m-%d')
    require(set(d)=={'d','s','g'} and all(type(d[k]) in (int,float) and math.isfinite(d[k]) and 0<=d[k]<=150 for k in ('s','g')),'Nieprawidlowe dane cache')
    return d

def auto_config():
    return {'alias':'PV - zapamietaj dzienna produkcje do polnocy',
            'description':DESC,'initial_state':True,'mode':'single',
            'triggers':[{'trigger':'state','entity_id':SOURCES},
                        {'trigger':'time_pattern','minutes':'/1'},
                        {'trigger':'time','at':'00:00:00'},
                        {'trigger':'homeassistant','event':'start'}],
            'actions':[{'variables':{'pv_snapshot':CACHE_STATE}},
                       {'if':[{'condition':'template','value_template':"{{ pv_snapshot != states('"+CACHE+"') }}"}],
                        'then':[{'action':'input_text.set_value','target':{'entity_id':CACHE},
                                 'data':{'value':'{{ pv_snapshot }}'}}]}]}

def plan(dashboards):
    plans=[]
    counts={n:0 for n in TILES}
    def visit(o):
        if isinstance(o,list):
            for x in o: visit(x)
        elif isinstance(o,dict):
            if o.get('type')=='tile' and o.get('name') in TILES:
                name=o['name']; new,allowed=TILES[name]
                require(o.get('entity') in allowed,'Nieznana encja kafelka: '+name)
                counts[name]+=1
                o['entity']=new
            for v in o.values():
                if isinstance(v,(dict,list)): visit(v)
    for path,cfg in dashboards.items():
        new=copy.deepcopy(cfg);visit(new)
        if cfg!=new: plans.append((path,cfg,new))
    require(all(counts.values()),'Nie znaleziono obu kafelkow PV; dashboard bez zmian')
    return plans,counts

def registry(root):
    d=root/'.storage'
    entries={x['entry_id']:x for x in json.loads((d/'core.config_entries').read_text())['data']['entries']}
    entities={x['entity_id']:x for x in json.loads((d/'core.entity_registry').read_text())['data']['entities']}
    return entries,entities

def verify_existing(root,entity,spec,states):
    entries,entities=registry(root)
    row=entities.get(entity)
    if row is None:
        require(entity not in states,'Kolizja encji: '+entity)
        return False
    entry=entries.get(row.get('config_entry_id'),{})
    opt=entry.get('options',{})
    require(entry.get('domain')=='template' and opt.get('template_type')=='sensor' and
            all(opt.get(k)==spec[k] for k in ('state','device_class','unit_of_measurement')) and
            opt.get('state_class') in (None,'') and
            opt.get('additional_options',{}).get('availability','')==spec.get('additional_options',{}).get('availability',''),
            'Istniejacy helper ma inna konfiguracje: '+entity)
    return True

def wait_state(entity):
    for _ in range(20):
        s=api('/states/'+entity,missing_ok=True)
        if isinstance(s,dict) and s.get('entity_id')==entity:return s
        time.sleep(1)
    raise RuntimeError('Brak encji: '+entity)

def create_sensor(entity,spec):
    r=api(FLOW,{'handler':'template','show_advanced_options':True})
    require(r.get('type')=='menu' and 'sensor' in r.get('menu_options',[]),'Brak formularza template sensor')
    p=FLOW+'/'+r['flow_id']
    r=api(p,{'next_step_id':'sensor'})
    require(r.get('type')=='form','Brak formularza sensora')
    r=api(p,spec)
    require(r.get('type')=='create_entry','Nie utworzono '+entity+': '+str(r.get('errors',{})))
    wait_state(entity)
    print('CREATED:',entity,flush=True)

def selftest():
    fixture={'lovelace':{'views':[{'cards':[
        {'type':'tile','name':'Produkcja PV teraz','entity':'sensor.sum_produkcja_chwilowa','icon':'mdi:solar-power'},
        {'type':'tile','name':'Produkcja PV dziś','entity':'sensor.produkcja_pv_suma_dzienna'},
        {'type':'history-graph','entities':['sensor.produkcja_pv_suma_dzienna']}]}]}}
    plans,counts=plan(fixture)
    require(len(plans)==1 and counts=={'Produkcja PV teraz':1,'Produkcja PV dziś':1},'Selftest plans')
    new=plans[0][2]
    cards=new['views'][0]['cards']
    require(cards[0]['entity']==PWR and cards[0]['icon']=='mdi:solar-power' and cards[1]['entity']==DAY,'Selftest tiles')
    require(cards[2]==fixture['lovelace']['views'][0]['cards'][2] and not plan({'lovelace':new})[0],'Selftest history/idempotence')
    require(parse_cache('pvday1:{"d":"2026-12-05","s":1.1,"g":1.8}')['g']==1.8,'Selftest cache')
    print('PASS: narrow tile change, unchanged history, idempotence and cache format',flush=True)

def main(apply):
    selftest()
    root=root_dir();ws=WS()
    try:
        dashboards=read_dashboards(ws,root)
        plans,counts=plan(dashboards)
        states=states_map()
        existing={x.get('id'):x for x in ws.call('input_text/list')}
        oldcache=existing.get(CACHE_ID)
        require(oldcache is not None or CACHE not in states,'Kolizja cache')
        if oldcache is not None:
            require(oldcache.get('name')==CACHE_NAME and oldcache.get('max')==255 and oldcache.get('mode','text')=='text','Inny helper cache')
        present={e:verify_existing(root,e,spec,states) for e,spec in SPECS.items()}
        ap='/config/automation/config/'+AUTO
        prev=api(ap,missing_ok=True)
        require(prev is None or prev.get('description')==DESC,'Kolizja automatyzacji')
        raw=render(CACHE_STATE);parse_cache(raw)
        print('PREVIEW: moc',render(POWER_STATE),'W; dzis',render(DAY_STATE),'kWh; cache',raw,flush=True)
        print('Kafelki:',counts,flush=True)
        if not apply:
            print('DRY RUN - bez zmian');return
        folder=root/'lovelace-backups'
        folder.mkdir(exist_ok=True)
        backup=folder/('pv-overview-'+str(time.time_ns())+'.json')
        fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:
            json.dump({'dashboards':[{'url_path':p,'config':o} for p,o,n in plans],
                       'old_cache':states.get(CACHE,{}).get('state'),'old_automation':prev},f,ensure_ascii=False,indent=2)
        print('Backup:',backup,flush=True)
        if oldcache is None:
            item=ws.call('input_text/create',name=CACHE_NAME,min=0,max=255,mode='text',icon='mdi:calendar-today')
            require(item.get('id')==CACHE_ID,'Nieoczekiwany ID cache')
        wait_state(CACHE)
        raw=render(CACHE_STATE);parse_cache(raw)
        api('/services/input_text/set_value',{'entity_id':CACHE,'value':raw})
        require(wait_state(CACHE)['state']==raw,'Cache nie zostal zapisany')
        conf=auto_config()
        if {k:v for k,v in (prev or {}).items() if k!='id'}!=conf:api(ap,conf)
        saved=api(ap)
        require(saved.get('description')==DESC and saved.get('actions')==conf['actions'],'Automatyzacja nie zostala zweryfikowana')
        for _ in range(15):
            hits=[s for s in states_map().values() if s['entity_id'].startswith('automation.') and
                  (s['attributes'].get('id')==AUTO or s['attributes'].get('friendly_name')==conf['alias'])]
            if len(hits)==1:
                if hits[0]['state']!='on':api('/services/automation/turn_on',{'entity_id':hits[0]['entity_id']})
                if wait_state(hits[0]['entity_id'])['state']=='on':break
            time.sleep(1)
        else:raise RuntimeError('Brak aktywnej automatyzacji cache; kafelki bez zmian')
        for entity,spec in SPECS.items():
            if not present[entity]:create_sensor(entity,spec)
        for e,t,unit in [(PWR,POWER_STATE,'W'),(DAY,DAY_STATE,'kWh')]:
            for _ in range(15):
                s=wait_state(e)
                expected=render(t)
                try:ok=abs(float(s['state'])-float(expected))<.021
                except (ValueError,TypeError):
                    ok=e==PWR and s['state'] in ('unknown','unavailable') and render(POWER_AVAIL).lower()=='false'
                if ok and s['attributes'].get('unit_of_measurement')==unit:break
                time.sleep(1)
            else:raise RuntimeError('Nie zweryfikowano sensora '+e+'; kafelki bez zmian')
            print('VERIFIED:',e,s['state'],unit,flush=True)
        for p,o,n in plans:
            kw={'url_path':p} if p is not None else {}
            require(ws.call('lovelace/config',**kw)==o,'Dashboard zmieniony rownoczesnie')
            ws.call('lovelace/config/save',config=n,**kw)
            require(ws.call('lovelace/config',**kw)==n,'Zapis dashboardu niepotwierdzony')
        print('SUCCESS: dwa kafelki PV; reset o polnocy, cache dzienny, moc 0 W w nocy gdy brak odczytu.')
        print('Nie zmieniono Energy, statystyk, falownikow ani ustawien MQTT. Odswiez dashboard.')
    finally:ws.close()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--self-test',action='store_true')
    a=p.parse_args()
    try:
        if a.self_test:selftest()
        else:main(a.apply)
    except Exception as e:
        print('ERROR:',type(e).__name__,str(e),file=sys.stderr)
        sys.exit(1)

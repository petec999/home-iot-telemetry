#!/usr/bin/env python3
"""Persist up to 100 locally observed Viomi V8 cleaning cycles.
Default dry run; --apply validates config, reloads templates and adds a dashboard card.
"""
import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

VAC = "vacuum.viomi_v8_local"
SENSOR = "sensor.viomi_v8_local_cleaning_history"
BEGIN = "# BEGIN VIOMI_CLEANING_HISTORY_V1"
END = "# END VIOMI_CLEANING_HISTORY_V1"
MARK = "VIOMI_CLEANING_HISTORY_CARD_V1"
HELPER = "https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py"
BLOCK = "- triggers:\n    - trigger: state\n      entity_id: vacuum.viomi_v8_local\n    - trigger: time_pattern\n      minutes: \"/1\"\n    - trigger: homeassistant\n      event: start\n  actions:\n    - variables:\n        journal: >-\n          {% macro step(old, status, a, stamp) -%}\n          {% set old = old if old is mapping else {} %}\n          {% set n = namespace(h=old.get('history', []), r=old.get('active'), off=old.get('offline_since'), p=old.get('previous', {}), ready=old.get('initialized', false)) %}\n          {% set m = a.get('cleaning_time')|float(default=none) %}\n          {% set area = a.get('cleaned_area')|float(default=none) %}\n          {% set b = a.get('battery_level')|int(default=none) %}\n          {% set mode = a.get('cleaning_mode') %}\n          {% if status not in ['unknown','unavailable'] and b is not none %}\n            {% if not n.ready %}\n              {% set n.ready = true %}\n              {% if status == 'docked' and m is not none and area is not none and (m > 0 or area > 0) %}\n                {% set n.h = [dict(start_at=none,end_at=stamp,minutes=m,area=area,battery=none,mode=mode,result='imported',error=none)] %}\n              {% endif %}\n            {% endif %}\n            {% if n.r is not none and n.off is not none and status == 'cleaning' and ((m is not none and n.r.minutes is not none and m+1 < n.r.minutes) or (area is not none and n.r.area is not none and area+1 < n.r.area)) %}\n              {% set n.h = ([dict(n.r,end_at=n.off,result='offline')] + n.h)[:100] %}\n              {% set n.r = none %}\n            {% endif %}\n            {% if n.r is none and status == 'cleaning' %}\n              {% set stale = n.p.get('status') in ['docked','idle','error'] and n.p.get('minutes') == m and n.p.get('area') == area %}\n              {% set n.r = dict(start_at=stamp,minutes=none if stale else m,area=none if stale else area,battery=b,mode=mode,error=none,waiting=stale,base_m=m,base_area=area,outage=false,last_state=status) %}\n            {% endif %}\n            {% if n.r is not none %}\n              {% set r = n.r %}\n              {% set waiting = r.waiting and m == r.base_m and area == r.base_area %}\n              {% set nm = r.minutes if waiting or m is none else m %}\n              {% set na = r.area if waiting or area is none else area %}\n              {% if status in ['docked','idle','error'] %}\n                {% set nm = r.minutes if r.minutes is not none and (nm is none or nm < r.minutes) else nm %}\n                {% set na = r.area if r.area is not none and (na is none or na < r.area) else na %}\n              {% endif %}\n              {% set outage = r.outage or (n.off is not none and stamp-n.off >= 300) %}\n              {% set err = (a.get('error_message') or a.get('error_code')) if status == 'error' else r.error %}\n              {% set n.r = dict(r,minutes=nm,area=na,battery=b,mode=mode or r.mode,waiting=waiting,last_state=status,outage=outage,error=err) %}\n              {% if status in ['docked','idle','error'] %}\n                {% set outcome = 'error' if status == 'error' else 'idle' if status == 'idle' else 'docked_after_offline' if outage else 'docked' %}\n                {% set n.h = ([dict(n.r,end_at=stamp,result=outcome)] + n.h)[:100] %}\n                {% set n.r = none %}\n              {% endif %}\n            {% endif %}\n            {% set n.p = dict(status=status,minutes=m,area=area) %}\n            {% set n.off = none %}\n          {% elif n.r is not none and n.off is none %}\n            {% set n.off = stamp %}\n          {% endif %}\n          {{ dict(history=n.h,active=n.r,offline_since=n.off,previous=n.p,initialized=n.ready)|to_json }}\n          {%- endmacro %}\n          {% set source = states.vacuum.viomi_v8_local %}\n          {{ step(state_attr('sensor.viomi_v8_local_cleaning_history','journal'), states('vacuum.viomi_v8_local'), source.attributes if source is not none else {}, as_timestamp(now())|int) | from_json }}\n  sensor:\n    - name: Viomi V8 Local Cleaning History\n      unique_id: viomi_v8_local_cleaning_history_v1\n      default_entity_id: sensor.viomi_v8_local_cleaning_history\n      icon: mdi:history\n      state: \"{{ journal.history | count }}\"\n      attributes:\n        journal: \"{{ journal }}\"\n"
CARD = {"type": "markdown", "title": "Historia sprzątań", "content": "<!-- VIOMI_CLEANING_HISTORY_CARD_V1 -->\n{% set j = state_attr('sensor.viomi_v8_local_cleaning_history','journal') or {} %}\n{% set h = j.get('history',[]) %}\n{% set r = j.get('active') %}\n{% set off = j.get('offline_since') %}\n{% set labels = {'imported':'Odczyt przy instalacji','docked':'W bazie','idle':'Zatrzymane / gotowy','error':'Błąd','offline':'Utrata łączności','docked_after_offline':'W bazie po utracie łączności'} %}\n{% macro date(t) %}{{ as_local(as_datetime(t)).strftime('%d.%m.%Y %H:%M') if t is not none else '—' }}{% endmacro %}\n{% macro val(v,u) %}{{ v ~ u if v is not none else '—' }}{% endmacro %}\n{% if r %}\n**Bieżący cykl:** {{ date(r.start_at) }} · {{ val(r.minutes,' min') }} · {{ val(r.area,' m²') }}\n{% if off %}\n\n**Brak łączności od {{ date(off) }}.** {% if as_timestamp(now())-off >= 300 %}Cykl prawdopodobnie przerwany; zapis zachowany do ponownego połączenia.{% else %}Oczekiwanie na ponowne połączenie.{% endif %}\n{% else %}\n\nStan: {{ {'cleaning':'Sprzątanie','paused':'Pauza','returning':'Powrót do bazy'}.get(r.last_state,r.last_state) }}\n{% endif %}\n{% endif %}\n**Zapisane cykle: {{ h|count }} / 100**\n\n{% if h %}\n| Koniec / odczyt | Czas | Pow. | Wynik |\n|:--|--:|--:|:--|\n{% for c in h[:15] -%}\n| {{ date(c.end_at) }} | {{ val(c.minutes,' min') }} | {{ val(c.area,' m²') }} | {{ labels.get(c.result,c.result) }} |\n{% endfor %}\n\nWyświetlane: 15 ostatnich. Pełne dane (do 100, również tryb, bateria i błąd) w atrybucie journal encji historii.\n{% else %}\nBrak zapisanych cykli. Historia będzie uzupełniana automatycznie.\n{% endif %}"}
TEST_TEMPLATE = "{% macro step(old, status, a, stamp) -%}\n{% set old = old if old is mapping else {} %}\n{% set n = namespace(h=old.get('history', []), r=old.get('active'), off=old.get('offline_since'), p=old.get('previous', {}), ready=old.get('initialized', false)) %}\n{% set m = a.get('cleaning_time')|float(default=none) %}\n{% set area = a.get('cleaned_area')|float(default=none) %}\n{% set b = a.get('battery_level')|int(default=none) %}\n{% set mode = a.get('cleaning_mode') %}\n{% if status not in ['unknown','unavailable'] and b is not none %}\n  {% if not n.ready %}\n    {% set n.ready = true %}\n    {% if status == 'docked' and m is not none and area is not none and (m > 0 or area > 0) %}\n      {% set n.h = [dict(start_at=none,end_at=stamp,minutes=m,area=area,battery=none,mode=mode,result='imported',error=none)] %}\n    {% endif %}\n  {% endif %}\n  {% if n.r is not none and n.off is not none and status == 'cleaning' and ((m is not none and n.r.minutes is not none and m+1 < n.r.minutes) or (area is not none and n.r.area is not none and area+1 < n.r.area)) %}\n    {% set n.h = ([dict(n.r,end_at=n.off,result='offline')] + n.h)[:100] %}\n    {% set n.r = none %}\n  {% endif %}\n  {% if n.r is none and status == 'cleaning' %}\n    {% set stale = n.p.get('status') in ['docked','idle','error'] and n.p.get('minutes') == m and n.p.get('area') == area %}\n    {% set n.r = dict(start_at=stamp,minutes=none if stale else m,area=none if stale else area,battery=b,mode=mode,error=none,waiting=stale,base_m=m,base_area=area,outage=false,last_state=status) %}\n  {% endif %}\n  {% if n.r is not none %}\n    {% set r = n.r %}\n    {% set waiting = r.waiting and m == r.base_m and area == r.base_area %}\n    {% set nm = r.minutes if waiting or m is none else m %}\n    {% set na = r.area if waiting or area is none else area %}\n    {% if status in ['docked','idle','error'] %}\n      {% set nm = r.minutes if r.minutes is not none and (nm is none or nm < r.minutes) else nm %}\n      {% set na = r.area if r.area is not none and (na is none or na < r.area) else na %}\n    {% endif %}\n    {% set outage = r.outage or (n.off is not none and stamp-n.off >= 300) %}\n    {% set err = (a.get('error_message') or a.get('error_code')) if status == 'error' else r.error %}\n    {% set n.r = dict(r,minutes=nm,area=na,battery=b,mode=mode or r.mode,waiting=waiting,last_state=status,outage=outage,error=err) %}\n    {% if status in ['docked','idle','error'] %}\n      {% set outcome = 'error' if status == 'error' else 'idle' if status == 'idle' else 'docked_after_offline' if outage else 'docked' %}\n      {% set n.h = ([dict(n.r,end_at=stamp,result=outcome)] + n.h)[:100] %}\n      {% set n.r = none %}\n    {% endif %}\n  {% endif %}\n  {% set n.p = dict(status=status,minutes=m,area=area) %}\n  {% set n.off = none %}\n{% elif n.r is not none and n.off is none %}\n  {% set n.off = stamp %}\n{% endif %}\n{{ dict(history=n.h,active=n.r,offline_since=n.off,previous=n.p,initialized=n.ready)|to_json }}\n{%- endmacro %}\n{% set a = dict(battery_level=35,cleaning_time=57,cleaned_area=49.97,cleaning_mode='vacuum') %}\n{% set s0 = step({},'docked',a,100)|from_json %}\n{% set s1 = step(s0,'docked',a,101)|from_json %}\n{% set s2 = step(s1,'cleaning',a,200)|from_json %}\n{% set s3 = step(s2,'cleaning',dict(a,cleaning_time=2,cleaned_area=1),260)|from_json %}\n{% set s4 = step(s3,'paused',dict(a,cleaning_time=3,cleaned_area=2),300)|from_json %}\n{% set s5 = step(s4,'unavailable',{},310)|from_json %}\n{% set s6 = step(s5,'unavailable',{},800)|from_json %}\n{% set s7 = step(s6,'cleaning',dict(a,cleaning_time=4,cleaned_area=3),810)|from_json %}\n{% set s8 = step(s7,'returning',dict(a,cleaning_time=12,cleaned_area=10),1200)|from_json %}\n{% set s9 = step(s8,'docked',dict(a,cleaning_time=0,cleaned_area=0),1300)|from_json %}\n{% set s10 = step(s9,'docked',a,1400)|from_json %}\n{% set x0 = step(s8,'unavailable',{},1300)|from_json %}\n{% set x1 = step(x0,'cleaning',dict(a,cleaning_time=1,cleaned_area=0),1800)|from_json %}\n{% set x2 = step(x1,'error',dict(a,cleaning_time=2,cleaned_area=1,error_message='stuck'),1900)|from_json %}\n{% set capped = step(dict(s8,history=[s0.history[0]]*100),'docked',a,1400)|from_json %}\n{{ dict(import_once=s0.history|length == 1 and s1==s0,no_stale=s2.active.minutes is none,reset=s3.active.minutes==2,pause_kept=s4.active is not none,offline_kept=s6==s5 and s6.offline_since==310,resume=s7.active.start_at==200 and s7.active.outage,docked=s9.history|length==2 and s9.history[0].minutes==12 and s9.history[0].area==10 and s9.history[0].result=='docked_after_offline',no_duplicate=s10.history==s9.history,offline_new=x1.history[0].result=='offline' and x1.active.start_at==1800,error=x2.history[0].result=='error' and x2.history[0].error=='stuck',cap=capped.history|length==100)|to_json }}"


def marked(indent=0):
    return ''.join(' '*indent + line + '\n' for line in (BEGIN+'\n'+BLOCK+END).splitlines())


def append_block(old, indent=0):
    if BEGIN in old or END in old:
        if old.count(BEGIN) != 1 or old.count(END) != 1 or marked(indent).strip() not in old:
            raise RuntimeError('Existing Viomi block differs; refusing overwrite')
        return old
    return old.rstrip()+'\n\n'+marked(indent) if old.strip() else marked(indent)


def in_config(root, name):
    path = (root/name.strip('"\'')).resolve()
    if not path.is_relative_to(root.resolve()):
        raise RuntimeError('Template include outside /config; refusing')
    return path


def plan(root):
    config = root/'configuration.yaml'
    old = config.read_text()
    found = list(re.finditer(r'^template\s*:[ \t]*([^\n#]*)(?:#[^\n]*)?$', old, re.M))
    if not found:
        return config, old, old.rstrip()+'\n\ntemplate:\n'+marked(2)
    if len(found) != 1:
        raise RuntimeError('Multiple template sections; manual installation required')
    m = found[0]
    val = m.group(1).strip()
    if val.startswith('!include_dir_merge_list '):
        dest = in_config(root, val.split(None,1)[1])/'viomi_cleaning_history.yaml'
        if not dest.parent.is_dir():
            raise RuntimeError('Template directory does not exist')
        before = dest.read_text() if dest.exists() else None
        if before is not None and before != marked():
            raise RuntimeError('Template file already exists with different content')
        return dest, before, marked()
    if val.startswith('!include '):
        dest = in_config(root,val.split(None,1)[1])
        before = dest.read_text()
        lines = [l for l in before.splitlines() if l.strip() and not l.lstrip().startswith('#')]
        if lines and not re.match(r'^\s*-\s',lines[0]):
            raise RuntimeError('Included template is not a block list; manual installation required')
        indent = len(lines[0])-len(lines[0].lstrip()) if lines else 0
        return dest, before, append_block(before,indent)
    if val:
        raise RuntimeError('Unsupported template configuration; manual installation required')
    rest = old[m.end():]
    # Match the first existing child, allowing indentationless YAML sequences.
    lines = [l for l in rest.splitlines() if l.strip() and not l.lstrip().startswith('#')]
    first = lines[0] if lines else ''
    if first and re.match(r'^\s*-\s',first):
        indent = len(first)-len(first.lstrip())
    elif first and first[0].isspace():
        raise RuntimeError('Unexpected template block format; manual installation required')
    else:
        indent = 2
    if BEGIN in old or END in old:
        if old.count(BEGIN)!=1 or old.count(END)!=1 or marked(indent).strip() not in old:
            raise RuntimeError('Existing Viomi block differs; refusing overwrite')
        return config, old, old
    return config,old,old[:m.end()]+'\n'+marked(indent)+old[m.end():]


def transform(original):
    result=copy.deepcopy(original)
    views=[v for v in result.get('views',[]) if v.get('path')=='odkurzacz']
    if len(views)!=1 or 'VIOMI_DASHBOARD_V1' not in json.dumps(views[0]):
        raise RuntimeError('Expected existing managed Odkurzacz view')
    cards=views[0]['cards']
    found=[i for i,c in enumerate(cards) if MARK in c.get('content','')]
    if len(found)>1: raise RuntimeError('Duplicate history cards')
    if found: cards[found[0]]=copy.deepcopy(CARD)
    else: cards.insert(3,copy.deepcopy(CARD))
    return result


def write_atomic(path, data):
    mode=path.stat().st_mode & 0o777 if path.exists() else 0o600
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f: f.write(data)
        os.chmod(tmp,mode)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def self_test():
    with tempfile.TemporaryDirectory() as d:
        p=Path(d); c=p/'configuration.yaml'
        for source in ('default_config:\n','template:\n  - sensor: []\nother: true\n','template:\n- sensor: []\nother: true\n'):
            c.write_text(source); dest,old,new=plan(p)
            assert dest==c and BEGIN in new and END in new
            c.write_text(new); assert plan(p)[2]==new
        c.write_text('template: !include templates.yaml\n'); t=p/'templates.yaml';t.write_text('- sensor: []\n')
        dest,old,new=plan(p); assert dest==t and old in new;t.write_text(new);assert plan(p)[2]==new
        c.write_text('template: !include_dir_merge_list templates\n');(p/'templates').mkdir()
        dest,old,new=plan(p);assert old is None and dest.name=='viomi_cleaning_history.yaml';dest.write_text(new);assert plan(p)[2]==new
        c.write_text('template: []\n')
        try: plan(p)
        except RuntimeError: pass
        else: raise AssertionError('unsafe config accepted')
    original={'views':[{'path':'odkurzacz','cards':[{'type':'markdown','content':'VIOMI_DASHBOARD_V1'},{'type':'custom:viomi-status-card','entity':VAC}]},{'path':'other','cards':[]}]}
    new=transform(original);assert transform(new)==new and original['views'][1]==new['views'][1] and len(new['views'][0]['cards'])==3
    assert len(original['views'][0]['cards'])==2
    print('Self-test: configuration patterns, idempotency, dashboard preservation OK')


def main():
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--self-test',action='store_true');p.add_argument('--dashboard');p.add_argument('--skip-dashboard',action='store_true');args=p.parse_args()
    self_test()
    if args.self_test:return
    root=Path('/config');dest,old,new=plan(root)
    print('Template target:',dest)
    if not args.apply:print('Dry run. Add --apply to install.');return
    token=os.environ.get('SUPERVISOR_TOKEN')
    if not token or not shutil.which('ha'):raise RuntimeError('Run in HA Terminal with Supervisor API and ha CLI')
    def api(path,body=None):
        req=urllib.request.Request('http://supervisor/core/api/'+path,data=None if body is None else json.dumps(body).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=60) as f:return json.load(f)
    # Verify permissions before editing configuration.
    api('config')
    # Validate exactly the same state machine against the running HA Jinja environment.
    req=urllib.request.Request('http://supervisor/core/api/template',data=json.dumps({'template':TEST_TEMPLATE}).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=60) as f: checks=json.loads(f.read())
    if isinstance(checks,str): checks=json.loads(checks)
    if not isinstance(checks,dict) or len(checks)!=11 or not all(v is True for v in checks.values()):
        raise RuntimeError('History state machine tests failed: '+str(checks))
    print('PASS: 11 live HA template simulation checks')
    if new!=old:
        backup=dest.with_name(dest.name+'.viomi-backup-'+str(time.time_ns()))
        # Never leave extra YAML files in a merge-list include directory.
        if old is not None:
            backup=root/'viomi-config-backups'/backup.name
            backup.parent.mkdir(exist_ok=True)
            write_atomic(backup,old)
            print('Backup:',backup)
        write_atomic(dest,new)
        try:subprocess.run(['ha','core','check'],check=True,timeout=180)
        except BaseException:
            if old is None:dest.unlink()
            else:write_atomic(dest,old)
            raise
    api('services/template/reload',{})
    print('Templates reloaded. Cleaning history records local cycles.')
    if args.skip_dashboard:return
    with urllib.request.urlopen(HELPER,timeout=25) as f:source=f.read(200000)
    scope={'__name__':'helper'};exec(compile(source,HELPER,'exec'),scope)
    ws=scope['WS']('supervisor',80,'/core/websocket')
    try:
        if ws.recv().get('type')!='auth_required':raise RuntimeError('Unexpected handshake')
        ws.send({'type':'auth','access_token':token})
        if ws.recv().get('type')!='auth_ok':raise RuntimeError('Authentication failed')
        kw={'url_path':args.dashboard} if args.dashboard else {}
        original=ws.call('lovelace/config',force=True,**kw);out=transform(original)
        if out!=original:
            path=root/'lovelace-backups'/('before-viomi-cleaning-history-'+str(time.time_ns())+'.json');path.parent.mkdir(exist_ok=True)
            write_atomic(path,json.dumps(original,ensure_ascii=False,indent=2))
            if ws.call('lovelace/config',force=True,**kw)!=original:raise RuntimeError('Dashboard changed concurrently')
            ws.call('lovelace/config/save',config=out,**kw)
            if ws.call('lovelace/config',force=True,**kw)!=out:raise RuntimeError('Dashboard verification failed')
        print('SUCCESS: cleaning history card installed. Refresh dashboard.')
    finally:ws.close()

if __name__=='__main__':main()

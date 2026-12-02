#!/usr/bin/env python3
"""Persist last known Viomi V8 telemetry independently of the local integration.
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
SENSOR = "sensor.viomi_v8_local_last_status"
BEGIN = "# BEGIN VIOMI_LAST_STATUS_V1"
END = "# END VIOMI_LAST_STATUS_V1"
MARK = "VIOMI_LAST_STATUS_CARD_V1"
HELPER = "https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py"
BLOCK = '''- triggers:
    - trigger: state
      entity_id: vacuum.viomi_v8_local
    - trigger: time_pattern
      seconds: "/15"
    - trigger: homeassistant
      event: start
  conditions:
    - condition: template
      value_template: >-
        {{ states('vacuum.viomi_v8_local') not in ['unknown', 'unavailable']
           and is_number(state_attr('vacuum.viomi_v8_local', 'battery_level')) }}
  sensor:
    - name: Viomi V8 Local Last Status
      unique_id: viomi_v8_local_last_status_v1
      default_entity_id: sensor.viomi_v8_local_last_status
      icon: mdi:history
      state: "{{ states('vacuum.viomi_v8_local') }}"
      attributes:
        source_entity: vacuum.viomi_v8_local
        last_data_at: "{{ states.vacuum.viomi_v8_local.last_updated.isoformat() }}"
'''
for key in ("battery_level", "cleaning_time", "cleaned_area", "error_code", "error_message", "error_hint", "cleaning_mode", "charging", "position_x", "position_y", "position_heading", "map_id"):
    BLOCK += f'        {key}: "{{{{ state_attr(\'{VAC}\', \'{key}\') }}}}"\n'
CARD = {"type": "markdown", "title": "Ostatni zapamiętany stan", "content": '''<!-- VIOMI_LAST_STATUS_CARD_V1 -->
{% set e = 'sensor.viomi_v8_local_last_status' %}
{% set s = states(e) %}
{% set labels = {'cleaning':'Sprzątanie','returning':'Powrót do bazy','docked':'W bazie','idle':'Gotowy','paused':'Wstrzymany','error':'Błąd'} %}
{% macro value(key, unit='') -%}
{% set v = state_attr(e,key) -%}
{{ (v|string ~ unit) if v is not none else 'Brak danych' }}
{%- endmacro %}
{% if s in ['unknown','unavailable'] %}
Brak zapamiętanego odczytu. Poczekaj na połączenie z robotem.
{% else %}
{% if states('vacuum.viomi_v8_local') in ['unknown','unavailable'] %}
**Brak połączenia – poniżej ostatnie znane dane.**
{% endif %}
**Stan: {{ labels.get(s,s) }}**

Bateria: **{{ value('battery_level','%') }}** · Powierzchnia: **{{ value('cleaned_area',' m²') }}** · Czas: **{{ value('cleaning_time',' min') }}**

Błąd: {{ value('error_message') }}{% if state_attr(e,'error_code') is not none %} (kod {{ value('error_code') }}){% endif %}
{% if s == 'error' and state_attr(e,'error_hint') %}

{{ state_attr(e,'error_hint') }}
{% endif %}
{% set t = state_attr(e,'last_data_at') %}

Ostatnia aktualizacja danych HA: {{ as_local(as_datetime(t)).strftime('%d.%m.%Y %H:%M:%S') if t else 'Brak danych' }}
{% endif %}'''}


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
        dest = in_config(root, val.split(None,1)[1])/'viomi_last_status.yaml'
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
    if len(found)>1: raise RuntimeError('Duplicate status cards')
    if found: cards[found[0]]=copy.deepcopy(CARD)
    else: cards.insert(2,copy.deepcopy(CARD))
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
        dest,old,new=plan(p);assert old is None and dest.name=='viomi_last_status.yaml';dest.write_text(new);assert plan(p)[2]==new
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
    print('Templates reloaded. Last status updates within 15 seconds when robot is online.')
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
            path=root/'lovelace-backups'/('before-viomi-last-status-'+str(time.time_ns())+'.json');path.parent.mkdir(exist_ok=True)
            write_atomic(path,json.dumps(original,ensure_ascii=False,indent=2))
            if ws.call('lovelace/config',force=True,**kw)!=original:raise RuntimeError('Dashboard changed concurrently')
            ws.call('lovelace/config/save',config=out,**kw)
            if ws.call('lovelace/config',force=True,**kw)!=out:raise RuntimeError('Dashboard verification failed')
        print('SUCCESS: last-status card installed. Refresh dashboard.')
    finally:ws.close()

if __name__=='__main__':main()

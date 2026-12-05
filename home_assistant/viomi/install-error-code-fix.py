#!/usr/bin/env python3
"""Viomi V8 complete known-code display patch, without restarting Core.

Status codes: python-miio upstream documentation. 507 and 2100 additionally
from the published Viomi community err_state table. 2108/2109 remain
provisional and keep conservative navigation blocking.
"""
import argparse
import ast
import copy
import json
import os
from pathlib import Path
import tempfile
import time
import urllib.request

TARGET=Path('/config/custom_components/xiaomi_viomi/telemetry.py')
MARK='# VIOMI_KNOWN_CODES_V2'
STATUS={"0":"Brak błędów","2102":"Powrót do bazy","2103":"Ładowanie","2104":"Powrót do bazy","2105":"Akumulator naładowany","2110":"Autodiagnostyka"}
EXTRA={"507":["Nie udało się ustalić położenia","Przenieś robota na znany fragment mapy. Znaczenie według społeczności Viomi."],"2100":["Niski poziom baterii","Umieść odkurzacz w stacji ładowania."],"2101":["Niski poziom baterii – oczekiwanie na doładowanie","Robot może wznowić sprzątanie po naładowaniu."],"2108":["Prawdopodobnie powrót do poprzedniego miejsca","Znaczenie tego stanu nie jest potwierdzone dla firmware 0017."],"2109":["Prawdopodobnie ponowne sprzątanie","Znaczenie tego stanu nie jest potwierdzone dla firmware 0017."]}
STATUS={int(k):v for k,v in STATUS.items()}
EXTRA={int(k):tuple(v) for k,v in EXTRA.items()}
HELPER='https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py'
OLD_BLOCK="{% set msg = state_attr(e,'error_message') %}\n{% set code = state_attr(e,'error_code') %}\n{% if msg == 'Brak błędu' and s != 'error' %}\nBrak błędów.\n{% elif msg and msg != 'Brak błędu' %}\n**Błąd: {{ msg }}{% if code is not none %} (kod {{ code }}){% endif %}**\n{% elif s == 'error' %}\n**Błąd robota{% if code is not none %} (kod {{ code }}){% endif %}**\n{% else %}\nInformacja o błędach niedostępna.\n{% endif %}\n{% if state_attr(e,'error_hint') and s == 'error' %}\n\n{{ state_attr(e,'error_hint') }}\n{% endif %}\n"
SIMPLE_BLOCK="Błąd: {{ value('error_message') }}{% if state_attr(e,'error_code') is not none %} (kod {{ value('error_code') }}){% endif %}\n{% if s == 'error' and state_attr(e,'error_hint') %}\n\n{{ state_attr(e,'error_hint') }}\n{% endif %}\n"
NEW_BLOCK="{% set msg = state_attr(e,'error_message') %}\n{% set code = state_attr(e,'error_code') %}\n{% set known = {0:\"Brak błędów\",502:\"Niski poziom baterii\",507:\"Nie udało się ustalić położenia\",2100:\"Niski poziom baterii\",2101:\"Niski poziom baterii – oczekiwanie na doładowanie\",2102:\"Powrót do bazy\",2103:\"Ładowanie\",2104:\"Powrót do bazy\",2105:\"Akumulator naładowany\",2108:\"Prawdopodobnie powrót do poprzedniego miejsca\",2109:\"Prawdopodobnie ponowne sprzątanie\",2110:\"Autodiagnostyka\"} %}\n{% if code is not none %}\n{% set desc = known.get(code|int(-1),msg or 'Kod nieopisany w dokumentacji') %}\n{% if code|int(-1) in [0,2102,2103,2104,2105,2110] %}\n**Komunikat: {{ desc }}** (kod {{ code }})\n{% elif code|int(-1) in [502,2100,2101] %}\n**Ostrzeżenie: {{ desc }}** (kod {{ code }})\n{% elif code|int(-1) in [2108,2109] %}\n**Stan niepotwierdzony: {{ desc }}** (kod {{ code }})\n{% else %}\n**Błąd: {{ desc }}** (kod {{ code }})\n{% endif %}\n{% elif msg %}\n{{ msg }}\n{% else %}\nInformacja o stanie niedostępna.\n{% endif %}\n{% if state_attr(e,'error_hint') and s == 'error' %}\n\n{{ state_attr(e,'error_hint') }}\n{% endif %}\n"
HISTORY_OLD="| {{ date(c.end_at) }} | {{ val(c.minutes,' min') }} | {{ val(c.area,' m²') }} | {{ labels.get(c.result,c.result) }} |"
HISTORY_NEW="{% set err = c.get('error') or '' -%}\n{% set aliases = {\"Nieznany kod błędu 2100\":\"Niski poziom baterii (2100)\",\"Nieznany kod błędu 2102\":\"Powrót do bazy (2102) – dawniej błędnie zaklasyfikowany\",\"Nieznany kod błędu 507\":\"Brak relokalizacji (507; opis społeczności)\"} -%}\n{% set result = 'Powrót do bazy (2102) – koniec niepotwierdzony' if err=='Nieznany kod błędu 2102' else 'Przerwane: niski poziom baterii (2100)' if err=='Nieznany kod błędu 2100' else labels.get(c.result,c.result) ~ (' – ' ~ aliases.get(err,err) if err else '') -%}\n| {{ date(c.end_at) }} | {{ val(c.minutes,' min') }} | {{ val(c.area,' m²') }} | {{ result }} |"
DETAIL="def error_details(code):\n    if code is None:\n        return None,None\n    if code in STATUS_MESSAGES:\n        return STATUS_MESSAGES[code],None\n    return ERROR_MESSAGES.get(code,(f\"Kod {code:g} – brak potwierdzonego opisu\",\"Sprawdź komunikat głosowy lub aplikację Xiaomi Home.\"))\n"

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def definition(tree,name,typ):
    if typ is ast.Assign:
        hits=[x for x in tree.body if isinstance(x,ast.Assign) and len(x.targets)==1 and
              isinstance(x.targets[0],ast.Name) and x.targets[0].id==name]
    else:
        hits=[x for x in tree.body if isinstance(x,typ) and x.name==name]
    require(len(hits)==1,'Nie znaleziono jednoznacznego '+name)
    return hits[0]

def transform(old):
    if MARK in old:
        validate(old,False)
        return old
    tree=ast.parse(old)
    normal=definition(tree,'NORMAL_ERRORS',ast.Assign)
    errors=definition(tree,'ERROR_MESSAGES',ast.Assign)
    detail=definition(tree,'error_details',ast.FunctionDef)
    known=ast.literal_eval(normal.value)
    messages=ast.literal_eval(errors.value)
    require(known in ({0,2103,2104,2105,2110},{0,2102,2103,2104,2105,2110}),
            'Inny zestaw normalnych kodow; nie nadpisuje')
    require(isinstance(messages,dict) and all(type(k) is int and isinstance(v,tuple) and len(v)==2 for k,v in messages.items()),
            'Inna tabela bledow')
    require({500,501,502,503,508,509,510,511,512,513,514,515,516,521,522,525,527,528,529,530,531,2101}<=set(messages),
            'Niepelna baza kodow')
    expected=ast.get_source_segment(old,detail)
    require('if code in NORMAL_ERRORS:' in expected and 'return ERROR_MESSAGES.get(code,' in expected,
            'Inny dekoder; nie nadpisuje')
    messages.update(EXTRA)
    # Keep safety guards conservative: battery interruption and provisional
    # statuses are still excluded from NORMAL_ERRORS.
    normal_line=MARK+'\nNORMAL_ERRORS={'+','.join(str(k) for k in sorted(STATUS))+'}\n'
    message_lines='ERROR_MESSAGES={\n'+''.join('    '+str(k)+': '+repr(v)+',\n' for k,v in sorted(messages.items()))+'}\n'
    detail_lines='STATUS_MESSAGES='+repr(STATUS)+'\n\n'+DETAIL
    lines=old.splitlines(keepends=True)
    for node,replacement in sorted([(normal,normal_line),(errors,message_lines),(detail,detail_lines)],key=lambda p:p[0].lineno,reverse=True):
        lines[node.lineno-1:node.end_lineno]=[replacement]
    new=''.join(lines)
    return new

def validate(source,announce=True):
    ast.parse(source)
    scope={'__name__':'viomi_telemetry_test'}
    exec(compile(source,'<telemetry-test>','exec'),scope)
    decode=scope['decode']
    require(scope['NORMAL_ERRORS']==set(STATUS),'Normal codes mismatch')
    known=set(scope['ERROR_MESSAGES'])|set(STATUS)
    for code in known:
        d=decode({'err_state':code,'run_state':4,'battary_life':6})
        require(d['error_code']==code and d['error_message'] and 'brak potwierdzonego opisu' not in d['error_message'],
                'Niepoprawny opis '+str(code))
        require(d['activity']==('returning' if code in STATUS else 'error'),'Niepoprawna klasyfikacja '+str(code))
    for code,label,state in ((2103,'Ładowanie','docked'),(2105,'Akumulator naładowany','docked'),
                            (2102,'Powrót do bazy','returning'),(2110,'Autodiagnostyka','cleaning')):
        r=decode({'err_state':code,'run_state':{'docked':5,'returning':4,'cleaning':3}[state]})
        require(r['error_message']==label and r['activity']==state,'Test stanu '+str(code))
    require(decode({'err_state':2100,'run_state':0,'battary_life':6})['error_message']=='Niski poziom baterii','Test baterii')
    require('brak potwierdzonego opisu' in decode({'err_state':999,'run_state':3})['error_message'],'Test nieznanego kodu')
    require(decode({})['error_message'] is None,'Test braku danych')
    if announce:print('PASS: wszystkie',len(known),'znane kody, klasyfikacja stanow, brak danych i nieznany kod',flush=True)

def walk(o):
    if isinstance(o,dict):
        yield o
        for v in o.values():yield from walk(v)
    elif isinstance(o,list):
        for v in o:yield from walk(v)

def patch_dashboard(original):
    out=copy.deepcopy(original)
    views=[v for v in out.get('views',[]) if v.get('path')=='odkurzacz']
    require(len(views)==1,'Nie znaleziono widoku odkurzacz')
    cards=[n for n in walk(views[0]) if n.get('type')=='markdown']
    hits=[c for c in cards if 'VIOMI_LAST_STATUS_CARD_V1' in c.get('content','')]
    require(len(hits)==1,'Brak jednoznacznej karty stanu')
    c=hits[0];s=c['content']
    if NEW_BLOCK not in s:
        matching=[x for x in (OLD_BLOCK,SIMPLE_BLOCK) if s.count(x)==1]
        require(len(matching)==1,'Inny wariant karty stanu; nie nadpisuje')
        c['content']=s.replace(matching[0],NEW_BLOCK,1)
    hist=[c for c in cards if 'VIOMI_CLEANING_HISTORY_CARD_V1' in c.get('content','')]
    if len(hist)==1:
        s=hist[0]['content']
        if HISTORY_NEW not in s:
            if s.count(HISTORY_OLD)==1:hist[0]['content']=s.replace(HISTORY_OLD,HISTORY_NEW,1)
            else:print('NOTICE: inny wariant historii; pozostawiono bez zmian',flush=True)
    return out

def atomic(path,text):
    fd,tmp=tempfile.mkstemp(prefix='.viomi-codes-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(text);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,path.stat().st_mode & 0o777)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--dashboard')
    a=p.parse_args()
    require(TARGET.is_file() and not TARGET.is_symlink(),'Brak telemetry.py')
    old=TARGET.read_text(encoding='utf-8')
    new=transform(old);validate(new);require(transform(new)==new,'Test idempotencji')
    token=os.environ.get('SUPERVISOR_TOKEN')
    require(bool(token),'Uruchom w terminalu HA')
    with urllib.request.urlopen(HELPER,timeout=25) as f:source=f.read(200000)
    scope={'__name__':'helper'};exec(compile(source,HELPER,'exec'),scope)
    ws=scope['WS']('supervisor',80,'/core/websocket')
    try:
        require(ws.recv().get('type')=='auth_required','Unexpected handshake')
        ws.send({'type':'auth','access_token':token})
        require(ws.recv().get('type')=='auth_ok','Authentication failed')
        kw={'url_path':a.dashboard} if a.dashboard else {}
        original=ws.call('lovelace/config',force=True,**kw)
        patched=patch_dashboard(original)
        require(patch_dashboard(patched)==patched,'Test idempotencji dashboardu')
        print('PASS: karta stanu, zachowanie pozostalych elementow',flush=True)
        if not a.apply:print('DRY RUN - bez zmian');return
        folder=Path('/config/viomi-ui-backups')
        require(not folder.is_symlink(),'Niebezpieczny katalog kopii')
        folder.mkdir(mode=0o700,exist_ok=True)
        backup=folder/('all-known-codes-'+str(time.time_ns()));backup.mkdir(mode=0o700)
        for name,value in [('telemetry.py',old),('dashboard.json',json.dumps(original,ensure_ascii=False,indent=2))]:
            fd=os.open(backup/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(value)
        require(TARGET.read_text(encoding='utf-8')==old and ws.call('lovelace/config',force=True,**kw)==original,'Zmiana rownoczesna')
        try:
            if new!=old:atomic(TARGET,new)
            if patched!=original:ws.call('lovelace/config/save',config=patched,**kw)
            require(TARGET.read_text(encoding='utf-8')==new and ws.call('lovelace/config',force=True,**kw)==patched,'Brak potwierdzenia zapisu')
        except Exception:
            if new!=old and TARGET.read_text(encoding='utf-8')==new:atomic(TARGET,old)
            try:
                if patched!=original and ws.call('lovelace/config',force=True,**kw)==patched:ws.call('lovelace/config/save',config=original,**kw)
            except Exception:print('Sprawdz kopie:',backup)
            raise
        print('Backup:',backup)
        print('SUCCESS: opisy kodow i karta stanu. Nie zmieniono robota ani zapisanej historii.')
        print('Nowy dekoder aktywny po restarcie HA; dashboard odswiez od razu.')
    finally:ws.close()

if __name__=='__main__':main()

#!/usr/bin/env python3
"""Correct Viomi V8 status/error 2100 and 2102 without replacing integration."""
import argparse
import ast
import os
from pathlib import Path
import tempfile
import time

TARGET=Path('/config/custom_components/xiaomi_viomi/telemetry.py')
MARK='# VIOMI_ERROR_CODES_2100_2102_V1'
OLD='NORMAL_ERRORS={0,2103,2104,2105,2110}'
NEW='NORMAL_ERRORS={0,2102,2103,2104,2105,2110}'
ANCHOR='    2101: ("Niski poziom baterii", "Odkurzacz powinien wznowić sprzątanie po naładowaniu."),'
LOW='    2100: ("Niski poziom baterii", "Umieść odkurzacz w stacji ładowania."),'
DETAIL='    if code in NORMAL_ERRORS:\n        return "Brak błędu",None'
DETAIL_NEW='    if code == 2102:\n        return "Powrót do bazy",None\n'+DETAIL

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def transform(old):
    if MARK in old:
        require(all(x in old for x in (NEW,LOW,DETAIL_NEW)),'Nieznana wersja poprawki')
        return old
    require(all(old.count(x)==1 for x in (OLD,ANCHOR,DETAIL)),'Inna wersja telemetry.py; nic nie zmieniono')
    return old.replace(OLD,MARK+'\n'+NEW,1).replace(ANCHOR,LOW+'\n'+ANCHOR,1).replace(DETAIL,DETAIL_NEW,1)

def validate(source):
    ast.parse(source)
    scope={'__name__':'viomi_telemetry_test'}
    exec(compile(source,'<telemetry-test>','exec'),scope)
    decode=scope['decode']
    a=decode({'err_state':2100,'run_state':0,'battary_life':6})
    require(a['activity']=='error' and a['error_message']=='Niski poziom baterii' and a['battery_level']==6,'Test kodu 2100')
    b=decode({'err_state':2102,'run_state':4})
    require(b['activity']=='returning' and b['error_message']=='Powrót do bazy','Test kodu 2102')
    c=decode({'err_state':501,'run_state':3})
    require(c['activity']=='error' and c['error_message']=='Zablokowane koła','Test kodu 501')
    d=decode({'err_state':2105,'run_state':5})
    require(d['activity']=='docked' and d['error_message']=='Brak błędu','Test kodu 2105')
    e=decode({'err_state':999,'run_state':3})
    require(e['activity']=='error' and 'Nieznany' in e['error_message'],'Test nieznanego kodu')
    print('PASS: 2100, 2102, 501, 2105 i nieznany kod; test rzeczywistego dekodera HA',flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    require(TARGET.is_file() and not TARGET.is_symlink(),'Brak telemetry.py')
    old=TARGET.read_text(encoding='utf-8')
    new=transform(old)
    validate(new)
    require(transform(new)==new,'Test idempotencji')
    if not a.apply:
        print('DRY RUN - bez zmian')
        return
    if old==new:
        print('Poprawka juz zainstalowana; restart jesli jeszcze nie wykonano')
        return
    folder=Path('/config/viomi-ui-backups')
    require(not folder.is_symlink(),'Niebezpieczny katalog kopii')
    folder.mkdir(mode=0o700,exist_ok=True)
    backup=folder/('telemetry-before-error-fix-'+str(time.time_ns())+'.py')
    fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:
        f.write(old);f.flush();os.fsync(f.fileno())
    require(TARGET.read_text(encoding='utf-8')==old,'Plik zmieniony rownoczesnie')
    fd,tmp=tempfile.mkstemp(prefix='.viomi-error-',dir=TARGET.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            f.write(new);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,TARGET.stat().st_mode & 0o777)
        os.replace(tmp,TARGET)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    require(TARGET.read_text(encoding='utf-8')==new,'Nie potwierdzono zapisu')
    print('Backup:',backup)
    print('SUCCESS: poprawka kodow 2100/2102 zapisana. Nie restartowano HA.')

if __name__=='__main__':main()

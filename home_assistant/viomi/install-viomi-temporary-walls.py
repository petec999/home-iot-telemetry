#!/usr/bin/env python3
"""Install the tested Viomi temporary-wall extension; dry run by default.
No device commands. Existing component and interactive map are patched narrowly.
"""
import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

VERSION='0.1.12'
BASE_VERSION='0.1.11'
MARK='// VIOMI_TEMP_WALLS_V1'
RESOURCE='/local/viomi/viomi-room-map.js'
RESOURCE_URL=RESOURCE+'?v=14-temp-walls1'
HELPER='https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py'
C='custom_components/xiaomi_viomi/'
JS='www/viomi/viomi-room-map.js'
VAC='vacuum.viomi_v8_local'
MAP='image.salon_mi_robot_vacuum_mop_p_live_map'
NAMES=('walls_core.py','walls_manager.py','walls_ui.js','test_walls.py','test_ui.js')
# The distributed installer appends an immutable source bundle at build time.
BUNDLE=(
    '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'
)


def sources():
    if BUNDLE is not None:
        v=json.loads(zlib.decompress(base64.b64decode(BUNDLE,validate=True)))
        if set(v)!=set(NAMES) or not all(isinstance(s,str) for s in v.values()):raise RuntimeError('Invalid source bundle')
        return v
    return {n:(Path(__file__).parent/n).read_text(encoding='utf-8') for n in NAMES}


def replace_once(text,a,b):
    if text.count(a)!=1:raise RuntimeError('Nieobsługiwana wersja zainstalowanego komponentu: '+a[:70])
    return text.replace(a,b,1)


def transform(old,src):
    result=dict(old)
    manifest=json.loads(old[C+'manifest.json'])
    if manifest.get('domain')!='xiaomi_viomi' or manifest.get('version') not in (BASE_VERSION,VERSION):raise RuntimeError('Wymagany Viomi V8 Local 0.1.11 lub już zainstalowana 0.1.12')
    if manifest['version']==VERSION:
        if ('from .walls_manager import WallManager' not in old[C+'__init__.py'] or 'self.wall_manager.guard(method,args)' not in old[C+'coordinator.py'] or MARK not in old[JS] or any(old.get(C+n)!=src[n] for n in ('walls_core.py','walls_manager.py')) or not old[JS].endswith(src['walls_ui.js'])):raise RuntimeError('Wersja 0.1.12 nie odpowiada temu instalatorowi; nie nadpisujemy')
        return result
    if old.get(C+'walls_core.py') is not None or old.get(C+'walls_manager.py') is not None or MARK in old[JS]:raise RuntimeError('Wykryto inną poprawkę blokad; nie nadpisujemy')
    init=old[C+'__init__.py']
    init=replace_once(init,'from .map_profiles import ProfileStore,register\n','from .map_profiles import ProfileStore,register\nfrom .walls_manager import WallManager, register as register_walls\n')
    init=replace_once(init,'    register(hass)\n','    register(hass)\n    register_walls(hass)\n')
    init=replace_once(init,'    await coordinator.async_config_entry_first_refresh()\n','    await coordinator.async_config_entry_first_refresh()\n    coordinator.wall_manager=WallManager(hass,entry,coordinator)\n    await coordinator.wall_manager.init()\n    entry.async_on_unload(coordinator.wall_manager.close)\n')
    init=replace_once(init,'    except Exception:\n        hass.data[DOMAIN].pop(entry.entry_id, None)','    except Exception:\n        coordinator.wall_manager.close()\n        hass.data[DOMAIN].pop(entry.entry_id, None)')
    init=replace_once(init,'    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):\n        hass.data[DOMAIN].pop(entry.entry_id, None)','    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):\n        coordinator=hass.data[DOMAIN].pop(entry.entry_id, None)\n        if coordinator is not None:coordinator.wall_manager.close()')
    coord=old[C+'coordinator.py']
    coord=replace_once(coord,'    async def command(self,method,*args):\n        async with self.io_lock:\n            try:\n','    async def command(self,method,*args):\n        async with self.io_lock:\n            try:\n                if hasattr(self,"wall_manager"):self.wall_manager.guard(method,args)\n')
    for anchor in ('class ViomiRoomMap extends HTMLElement','renderRooms(){','this.crop={left,top,cw,ch}','viomi_clean_rooms_profile_checked','customElements.define("viomi-room-map",ViomiRoomMap)'):
        if anchor not in old[JS]:raise RuntimeError('Niekompatybilna karta: '+anchor)
    manifest['version']=VERSION
    result.update({C+'__init__.py':init,C+'coordinator.py':coord,C+'manifest.json':json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',C+'walls_core.py':src['walls_core.py'],C+'walls_manager.py':src['walls_manager.py'],JS:old[JS]+'\n'+src['walls_ui.js']})
    for name,value in result.items():
        if value is not None and name.endswith('.py'):compile(value,name,'exec')
    return result


def test_transform(src):
    init='from .map_profiles import ProfileStore,register\nasync def async_setup(hass,config):\n    register(hass)\n    return True\nasync def async_setup_entry(hass,entry):\n    await coordinator.async_config_entry_first_refresh()\n    try:\n        pass\n    except Exception:\n        hass.data[DOMAIN].pop(entry.entry_id, None)\n        raise\nasync def async_unload_entry(hass,entry):\n    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):\n        hass.data[DOMAIN].pop(entry.entry_id, None)\n        return True\n'
    co='class ViomiCoordinator:\n    async def command(self,method,*args):\n        async with self.io_lock:\n            try:\n                await self.hass.async_add_executor_job(method,*args)\n            except ValueError:\n                raise\n'
    js='class ViomiRoomMap extends HTMLElement{ renderRooms(){ this.crop={left,top,cw,ch}; } }\ncustomElements.define("viomi-room-map",ViomiRoomMap);\n// viomi_clean_rooms_profile_checked\n// previous UI patch retained\n'
    old={C+'__init__.py':init,C+'coordinator.py':co,C+'manifest.json':json.dumps({'domain':'xiaomi_viomi','version':BASE_VERSION}),C+'walls_core.py':None,C+'walls_manager.py':None,JS:js}
    new=transform(old,src)
    assert new[JS].startswith(js) and new[JS].count(MARK)==1 and transform(new,src)==new
    assert old[C+'walls_core.py'] is None and json.loads(new[C+'manifest.json'])['version']==VERSION
    for bad in ({**old,JS:'unrelated'}, {**old,C+'coordinator.py':'wrong'}, {**old,C+'manifest.json':'{"domain":"xiaomi_viomi","version":"0.9"}'}):
        try:transform(bad,src)
        except RuntimeError:pass
        else:raise AssertionError('Unsupported install accepted')
    print('PASS: narrow patch, preservation of old UI, idempotency, unsupported versions rejected',flush=True)


def test_all(src):
    test_transform(src)
    with tempfile.TemporaryDirectory(prefix='viomi-walls-tests-') as tmp:
        d=Path(tmp)
        for n,s in src.items():(d/n).write_text(s,encoding='utf-8')
        subprocess.run([sys.executable,str(d/'test_walls.py')],check=True)
        node=shutil.which('node')
        if node:
            subprocess.run([node,'--check',str(d/'walls_ui.js')],check=True)
            subprocess.run([node,str(d/'test_ui.js')],check=True)
        else:print('Node not installed; JS tests were run in development environment, skipped on this host')


def sha(s):return None if s is None else hashlib.sha256(s.encode()).hexdigest()


def atomic(p,s):
    if p.is_symlink():raise RuntimeError('Unsafe symlink: '+str(p))
    if s is None:
        p.unlink(missing_ok=True);return
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.viomi-wall-',dir=p.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(s);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,(p.stat().st_mode&0o777) if p.exists() else 0o644)
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def load_ws():
    token=os.environ.get('SUPERVISOR_TOKEN') or os.environ.get('HA_TOKEN')
    if not token:raise RuntimeError('Uruchom w Terminalu HA z uprawnieniami API')
    with urllib.request.urlopen(HELPER,timeout=25) as f:s=f.read(200000)
    scope={'__name__':'ws_helper'};exec(compile(s,HELPER,'exec'),scope)
    if os.environ.get('SUPERVISOR_TOKEN'):host,port,path='supervisor',80,'/core/websocket'
    else:host,port,path=os.environ.get('HA_WS_HOST','homeassistant'),int(os.environ.get('HA_WS_PORT','8123')),'/api/websocket'
    ws=scope['WS'](host,port,path)
    if ws.recv().get('type')!='auth_required':ws.close();raise RuntimeError('Unexpected handshake')
    ws.send({'type':'auth','access_token':token})
    if ws.recv().get('type')!='auth_ok':ws.close();raise RuntimeError('Authentication failed')
    return ws


def preflight(root,ws):
    states={s['entity_id']:s for s in ws.call('get_states')}
    vac=states.get(VAC,{});m=states.get(MAP,{})
    if vac.get('state')!='docked' or vac.get('attributes',{}).get('firmware')!='3.5.3_0017':raise RuntimeError('Robot musi być w bazie, firmware 3.5.3_0017')
    if m.get('state') in (None,'unknown','unavailable'):raise RuntimeError('Brak encji mapy')
    journal=root/'viomi-map-backups/mixed-wall-test.json'
    if journal.exists() and json.loads(journal.read_text()).get('phase')!='complete':raise RuntimeError('Niezakończony wcześniejszy test blokad')
    for path in (root/'.storage').glob('xiaomi_viomi.temporary_walls.*'):
        if json.loads(path.read_text()).get('data',{}).get('tx') is not None:raise RuntimeError('Aktywna sesja blokad — najpierw zakończ/odzyskaj ją w HA')
    resources=[r for r in ws.call('lovelace/resources') if r.get('url','').split('?')[0]==RESOURCE]
    if len(resources)!=1:raise RuntimeError('Wymagana dokładnie jedna zainstalowana karta Viomi')
    return resources[0]


def read_target(root):
    out={}
    for n in (C+'__init__.py',C+'coordinator.py',C+'manifest.json',C+'walls_core.py',C+'walls_manager.py',JS):
        p=root/n
        if p.is_symlink() or any(q.is_symlink() for q in p.parents if q!=root.parent):raise RuntimeError('Unsafe path: '+str(p))
        out[n]=p.read_text(encoding='utf-8') if p.is_file() else None
    if any(out[n] is None for n in (C+'__init__.py',C+'coordinator.py',C+'manifest.json',JS)):raise RuntimeError('Brak istniejącej integracji lub karty')
    return out


def backup(root,old,new,res):
    d=root/'viomi-wall-ui-backups'/datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%fZ')
    d.mkdir(mode=0o700,parents=True,exist_ok=False)
    report={'resource':res,'files':{n:{'old':old[n],'old_sha':sha(old[n]),'new_sha':sha(new[n])} for n in old}}
    fd=os.open(d/'backup.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
    return d


def resource(ws,r,url):
    if r['url']!=url:ws.call('lovelace/resources/update',resource_id=r['id'],res_type='module',url=url)
    if not any(x['id']==r['id'] and x['url']==url for x in ws.call('lovelace/resources')):raise RuntimeError('Nie potwierdzono zasobu JS')


def install(root,src,apply):
    old=read_target(root);new=transform(old,src)
    if not apply:print('DRY RUN: compatible files; no robot commands or configuration writes');return
    ws=load_ws()
    try:
        res=preflight(root,ws)
        if read_target(root)!=old:raise RuntimeError('Pliki zmieniły się podczas kontroli')
        if old==new and res['url']==RESOURCE_URL:print('Already installed. Restart HA if not yet done.');return
        d=backup(root,old,new,res);print('Backup:',d,flush=True)
        changed=[]
        try:
            # Write new dependencies before updating imports; no HA restart inside installer.
            for n in (C+'walls_core.py',C+'walls_manager.py',C+'coordinator.py',C+'__init__.py',C+'manifest.json',JS):
                if old[n]!=new[n]:atomic(root/n,new[n]);changed.append(n)
            resource(ws,res,RESOURCE_URL)
            if read_target(root)!=new:raise RuntimeError('Verification of installed files failed')
        except BaseException:
            for n in reversed(changed):
                if (root/n).read_text(encoding='utf-8')==new[n]:atomic(root/n,old[n])
            try:resource(ws,{'id':res['id'],'url':RESOURCE_URL},res['url'])
            except Exception:print('Check Lovelace resource; backup:',d, file=sys.stderr)
            raise
        print('SUCCESS: Viomi temporary walls installed. No robot commands. Restart HA Core, then reload frontend.')
    finally:ws.close()


def rollback(root,folder):
    folder=folder.resolve();parent=(root/'viomi-wall-ui-backups').resolve()
    if folder.parent!=parent or not (folder/'backup.json').is_file():raise RuntimeError('Invalid backup directory')
    report=json.loads((folder/'backup.json').read_text(encoding='utf-8'));old=read_target(root)
    if set(report['files'])!=set(old):raise RuntimeError('Unexpected backup files')
    for n,entry in report['files'].items():
        if sha(old[n])!=entry['new_sha'] or sha(entry['old'])!=entry['old_sha']:raise RuntimeError('Changed files or invalid backup; do not overwrite')
    ws=load_ws()
    try:
        res=preflight(root,ws)
        if res['id']!=report['resource']['id']:raise RuntimeError('Resource changed')
        if read_target(root)!=old:raise RuntimeError('Files changed concurrently')
        changed=[]
        try:
            for n,entry in report['files'].items():
                if old[n]!=entry['old']:atomic(root/n,entry['old']);changed.append(n)
            resource(ws,res,report['resource']['url'])
        except BaseException:
            for n in changed:atomic(root/n,old[n])
            try:resource(ws,{'id':res['id'],'url':report['resource']['url']},res['url'])
            except Exception:pass
            raise
        print('Rollback complete. Restart HA Core and reload frontend.')
    finally:ws.close()


def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group();g.add_argument('--apply',action='store_true');g.add_argument('--self-test',action='store_true');g.add_argument('--extract',type=Path);g.add_argument('--rollback',type=Path);p.add_argument('--config',type=Path,default=Path('/config'));a=p.parse_args()
    src=sources();a.config=a.config.resolve()
    if a.extract:
        a.extract.mkdir(parents=True,exist_ok=True)
        for n,s in src.items():
            with (a.extract/n).open('x',encoding='utf-8') as f:f.write(s)
        print('Readable sources extracted:',a.extract);return
    if a.rollback:rollback(a.config,a.rollback);return
    test_all(src)
    if not a.self_test:install(a.config,src,a.apply)

if __name__=='__main__':
    try:main()
    except Exception as e:raise SystemExit(str(e)) from None

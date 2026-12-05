#!/usr/bin/env python3
"""Viomi local get_curpos every active 15-second poll; no cloud/path approximation.
Stages the integration and UI patch. HA Core restart is deliberately manual.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
from datetime import datetime, timezone

ROOT=Path('/config')
TARGET=ROOT/'www/viomi/viomi-room-map.js'
COORD=ROOT/'custom_components/xiaomi_viomi/coordinator.py'
RESOURCE='/local/viomi/viomi-room-map.js'
HELPER='https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py'
MARK="// VIOMI_ROBOT_POSITION_DOT_V3"
CLASS="class ViomiRoomMap extends HTMLElement {"
PREVIOUS_V1="// VIOMI_ROBOT_POSITION_DOT_V1\nfunction viomiRobotDotPoint(card){\n  const v=card.vac,c=card.crop,img=card.img;\n  if(!v||!card.loaded||!card.url||!img?.complete||!c||!(c.cw>0&&c.ch>0)||card.mapSwitchBusy||card.mapReview||v.attributes?.map_conflict===true)return null;\n  if(![\"cleaning\",\"returning\",\"paused\",\"idle\",\"docked\"].includes(v.state))return null;\n  const {position_x:x,position_y:y}=v.attributes||{};\n  if(!Number.isFinite(x)||!Number.isFinite(y))return null;\n  // Slow cached telemetry has no explicit sample time. Use the most recent\n  // coordinate change as a conservative age bound, never label it real-time.\n  const states=card._hass?.states||{};\n  const xs=states[\"sensor.viomi_v8_local_map_position_x\"],ys=states[\"sensor.viomi_v8_local_map_position_y\"];\n  if(!xs||!ys||[\"unknown\",\"unavailable\"].includes(xs.state)||[\"unknown\",\"unavailable\"].includes(ys.state))return null;\n  if(Math.abs(Number(xs.state)-x)>1e-5||Math.abs(Number(ys.state)-y)>1e-5)return null;\n  const times=[xs.last_changed,ys.last_changed].map(t=>Date.parse(t)).filter(Number.isFinite);\n  if(!times.length||Date.now()-Math.max(...times)>420000)return null;\n  const p=card.project(x,y);\n  if(!p||!p.every(Number.isFinite))return null;\n  const left=100*(p[0]-c.left)/c.cw,top=100*(p[1]-c.top)/c.ch;\n  if(left<0||left>100||top<0||top>100)return null;\n  return {left,top};\n}\n\nfunction viomiDrawRobotDot(card){\n  const box=card.img?.parentElement;\n  if(!box)return;\n  let dot=box.querySelector(\".viomi-robot-location-dot\");\n  if(!dot){\n    dot=document.createElement(\"span\");\n    dot.className=\"viomi-robot-location-dot\";\n    dot.setAttribute(\"role\",\"img\");\n    dot.setAttribute(\"aria-label\",\"Ostatnia odczytana pozycja odkurzacza\");\n    dot.title=\"Ostatnia pozycja z MiIO (odczyt okresowy)\";\n    Object.assign(dot.style,{position:\"absolute\",width:\"13px\",height:\"13px\",borderRadius:\"50%\",background:\"#e21c29\",border:\"2px solid white\",boxShadow:\"0 1px 5px #000b\",transform:\"translate(-50%,-50%)\",zIndex:\"7\",pointerEvents:\"none\",boxSizing:\"border-box\"});\n    box.appendChild(dot);\n  }\n  const p=viomiRobotDotPoint(card);\n  dot.style.display=p?\"block\":\"none\";\n  if(p){dot.style.left=p.left+\"%\";dot.style.top=p.top+\"%\";}\n}\n\n"
PREVIOUS_V2="// VIOMI_ROBOT_POSITION_DOT_V2\nfunction viomiRobotDotPoint(card){\n  const v=card.vac,c=card.crop,img=card.img;\n  if(!v||!card.loaded||!card.url||!img?.complete||!c||!(c.cw>0&&c.ch>0)||card.mapSwitchBusy||card.mapReview||v.attributes?.map_conflict===true)return null;\n  if(![\"cleaning\",\"returning\",\"paused\",\"idle\",\"docked\"].includes(v.state))return null;\n  const {position_x:x,position_y:y}=v.attributes||{};\n  if(!Number.isFinite(x)||!Number.isFinite(y))return null;\n  // Slow cached telemetry has no explicit sample time. Use the most recent\n  // coordinate change as a conservative age bound, never label it real-time.\n  const states=card._hass?.states||{};\n  const xs=states[\"sensor.viomi_v8_local_map_position_x\"],ys=states[\"sensor.viomi_v8_local_map_position_y\"];\n  if(!xs||!ys||[\"unknown\",\"unavailable\"].includes(xs.state)||[\"unknown\",\"unavailable\"].includes(ys.state))return null;\n  if(Math.abs(Number(xs.state)-x)>1e-5||Math.abs(Number(ys.state)-y)>1e-5)return null;\n  const times=[xs.last_changed,ys.last_changed].map(t=>Date.parse(t)).filter(Number.isFinite);\n  if(!times.length||Date.now()-Math.max(...times)>420000)return null;\n  const p=card.project(x,y);\n  if(!p||!p.every(Number.isFinite))return null;\n  const left=100*(p[0]-c.left)/c.cw,top=100*(p[1]-c.top)/c.ch;\n  if(left<0||left>100||top<0||top>100)return null;\n  return {left,top};\n}\n\nfunction viomiDrawRobotDot(card){\n  const box=card.img?.parentElement;\n  if(!box)return;\n  let dot=box.querySelector(\".viomi-robot-location-dot\");\n  if(!dot){\n    dot=document.createElement(\"span\");\n    dot.className=\"viomi-robot-location-dot\";\n    dot.setAttribute(\"role\",\"img\");\n    dot.setAttribute(\"aria-label\",\"Ostatnia odczytana pozycja odkurzacza\");\n    dot.title=\"Ostatnia pozycja z MiIO (odczyt okresowy)\";\n    Object.assign(dot.style,{position:\"absolute\",width:\"13px\",height:\"13px\",borderRadius:\"50%\",background:\"#e21c29\",border:\"2px solid white\",boxShadow:\"0 1px 5px #000b\",transform:\"translate(-50%,-50%)\",zIndex:\"7\",pointerEvents:\"none\",boxSizing:\"border-box\"});\n    box.appendChild(dot);\n  }\n  viomiFastDotTick(card);\n  const fast=viomiFastDotProject(card),p=fast||viomiRobotDotPoint(card);\n  dot.style.display=p?\"block\":\"none\";\n  if(p){\n    dot.style.left=p.left+\"%\";dot.style.top=p.top+\"%\";\n    dot.style.background=p.kind===\"path\"?\"#e21c29a6\":\"#e21c29\";\n    dot.style.borderStyle=p.kind===\"path\"?\"dashed\":\"solid\";\n    dot.title=p.kind===\"pose\"?\"Pozycja z mapy (odczyt co 15 s)\":p.kind===\"path\"?\"Ostatni punkt trasy – przybliżenie, odczyt co 15 s\":\"Ostatni odczyt lokalny MiIO (do 5 min)\";\n    dot.setAttribute(\"aria-label\",dot.title);\n  }\n}\n\nfunction viomiFastDotCal(cal){\n  if(!Array.isArray(cal)||cal.length!==3)return \"\";\n  const v=cal.map(p=>[p?.vacuum?.x,p?.vacuum?.y,p?.map?.x,p?.map?.y]);\n  return v.every(p=>p.every(Number.isFinite))?JSON.stringify(v):\"\";\n}\n\nfunction viomiFastDotStamp(t){return typeof t===\"string\"?t.replace(\" \",\"T\").slice(0,19):\"\";}\n\nfunction viomiFastDotExtract(data,cal,stamp){\n  const md=data?.map_data;\n  if(!md||!cal||viomiFastDotCal(md.calibration)!==cal||!stamp)return null;\n  const times=[data.last_image_update_timestamp,data.last_successful_update_timestamp,data.last_update_timestamp].map(viomiFastDotStamp);\n  if(!times.includes(stamp))return null;\n  const valid=p=>p&&Number.isFinite(p.x)&&Number.isFinite(p.y)&&Math.abs(p.x)<100&&Math.abs(p.y)<100;\n  const p=md.vacuum_position;\n  if(valid(p))return {x:p.x,y:p.y,kind:\"pose\"};\n  // On the partial zero-ID V8 maps, upstream may intentionally omit realtime.\n  // The last recorded path point is an approximation, never an exact pose.\n  const path=md.path?.path;\n  if(Array.isArray(path)){\n    for(let i=path.length-1;i>=0;i--){\n      const line=path[i];\n      if(!Array.isArray(line)||!line.length)continue;\n      const p=line[line.length-1];\n      if(valid(p))return {x:p.x,y:p.y,kind:\"path\"};\n      break;\n    }\n  }\n  return null;\n}\n\nfunction viomiFastDotContext(card){\n  const v=card.vac,m=card.map,cal=viomiFastDotCal(card.cal);\n  if(!card.isConnected||!card.loaded||!card.url||!card.img?.complete||!v||!m||!cal||\n    ![\"cleaning\",\"returning\"].includes(v.state)||card.mapSwitchBusy||card.mapReview||v.attributes?.map_conflict===true||\n    [\"unknown\",\"unavailable\"].includes(m.state))return null;\n  const age=Date.now()-Date.parse(m.last_updated);\n  if(!Number.isFinite(age)||age>45000||age< -10000)return null;\n  return {entity:card.cfg.map_entity,cal,stamp:viomiFastDotStamp(m.state),run:JSON.stringify([v.state,v.last_changed,card.mapId||\"\",cal])};\n}\n\nfunction viomiFastDotTick(card){\n  if(document.hidden||!viomiFastDotContext(card)){\n    if(card._vdTimer){clearTimeout(card._vdTimer);card._vdTimer=null;}\n    card._vdFastSample=null;\n    return;\n  }\n  if(card._vdPending||card._vdTimer)return;\n  const delay=Math.max(0,15000-(Date.now()-(card._vdAttempt||0)));\n  card._vdTimer=setTimeout(async()=>{\n    card._vdTimer=null;\n    const c=viomiFastDotContext(card);\n    if(!c||document.hidden)return;\n    card._vdPending=true;card._vdAttempt=Date.now();\n    try{\n      if(card._vdEntry?.entity!==c.entity){\n        const e=await card._hass.callWS({type:\"config/entity_registry/get\",entity_id:c.entity});\n        if(e.platform!==\"robot_vacuum_map\"||!(/^[a-zA-Z0-9_-]+$/).test(e.config_entry_id||\"\"))throw Error(\"Wrong map integration\");\n        card._vdEntry={entity:c.entity,id:e.config_entry_id};\n      }\n      const report=await card._hass.callApi(\"GET\",\"diagnostics/config_entry/\"+card._vdEntry.id);\n      const now=viomiFastDotContext(card);\n      if(!now||now.entity!==c.entity||now.run!==c.run)return;\n      const p=viomiFastDotExtract(report?.data?.device_data,now.cal,now.stamp);\n      if(p)card._vdFastSample={...p,at:Date.now(),entity:now.entity,run:now.run};\n    }catch(e){/* Never send a robot command or use stale map coordinates. */}\n    finally{\n      card._vdPending=false;\n      if(card.isConnected){viomiDrawRobotDot(card);viomiFastDotTick(card);}\n    }\n  },delay);\n}\n\nfunction viomiFastDotProject(card){\n  const c=viomiFastDotContext(card),s=card._vdFastSample,b=card.crop;\n  if(!c||!s||s.entity!==c.entity||s.run!==c.run||Date.now()-s.at>30000||!b||!(b.cw>0&&b.ch>0))return null;\n  const p=card.project(s.x,s.y);\n  if(!p||!p.every(Number.isFinite))return null;\n  const left=100*(p[0]-b.left)/b.cw,top=100*(p[1]-b.top)/b.ch;\n  if(left<0||left>100||top<0||top>100)return null;\n  return {left,top,kind:s.kind};\n}\n\n"
HELPERS="// VIOMI_ROBOT_POSITION_DOT_V3\nfunction viomiRobotDotPoint(card){\n  const v=card.vac,c=card.crop,img=card.img,m=card.map;\n  if(!v||!m||[\"unknown\",\"unavailable\"].includes(m.state)||!card.loaded||!card.url||!img?.complete||!c||!(c.cw>0&&c.ch>0)||card.mapSwitchBusy||card.mapReview||v.attributes?.map_conflict===true)return null;\n  if(![\"cleaning\",\"returning\",\"paused\",\"idle\",\"docked\"].includes(v.state))return null;\n  const {position_x:x,position_y:y,position_sampled_at:ts}=v.attributes||{};\n  if(![x,y,ts].every(Number.isFinite)||Math.abs(x)>=100||Math.abs(y)>=100)return null;\n  const age=Date.now()/1000-ts;\n  if(age< -5||age>60)return null;\n  const p=card.project(x,y);\n  if(!p||!p.every(Number.isFinite))return null;\n  const left=100*(p[0]-c.left)/c.cw,top=100*(p[1]-c.top)/c.ch;\n  if(left<0||left>100||top<0||top>100)return null;\n  return {left,top,age:Math.max(0,age)};\n}\n\nfunction viomiDrawRobotDot(card){\n  const box=card.img?.parentElement;\n  if(!box)return;\n  let dot=box.querySelector(\".viomi-robot-location-dot\");\n  if(!dot){\n    dot=document.createElement(\"span\");\n    dot.className=\"viomi-robot-location-dot\";\n    dot.setAttribute(\"role\",\"img\");\n    Object.assign(dot.style,{position:\"absolute\",width:\"13px\",height:\"13px\",borderRadius:\"50%\",background:\"#e21c29\",border:\"2px solid white\",boxShadow:\"0 1px 5px #000b\",transform:\"translate(-50%,-50%)\",zIndex:\"7\",pointerEvents:\"none\",boxSizing:\"border-box\"});\n    box.appendChild(dot);\n  }\n  const p=viomiRobotDotPoint(card);\n  dot.style.display=p?\"block\":\"none\";\n  if(p){\n    dot.style.left=p.left+\"%\";dot.style.top=p.top+\"%\";\n    dot.title=\"Pozycja z get_curpos, odczyt \"+Math.round(p.age)+\" s temu\";\n    dot.setAttribute(\"aria-label\",dot.title);\n  }\n}\n\n"
ANCHOR="this.crop={left,top,cw,ch};"
NEW="this.crop={left,top,cw,ch};\n    viomiDrawRobotDot(this);"
OLD_POSE="            # Map ID/number are available locally; image is a separate cloud integration.\n            try:\n                point=self.device.get_current_position()\n                if point is not None:\n                    self.slow.update(position_x=point.pos_x,position_y=point.pos_y,\n                                     position_heading=point.phi)\n            except READ_ERRORS:\n                pass\n        data.update(self.slow)\n"
NEW_POSE="        # VIOMI_DIRECT_POSITION_15S_V1: one source, actual query receipt time.\n        data.update(self.slow)\n        data.update(position_x=None,position_y=None,position_heading=None,\n                    position_sampled_at=None)\n        try:\n            point=self.device.get_current_position()\n            if point is not None:\n                x,y=float(point.pos_x),float(point.pos_y)\n                if _viomi_pose_math.isfinite(x) and _viomi_pose_math.isfinite(y) and abs(x)<100 and abs(y)<100:\n                    data.update(position_x=x,position_y=y,position_sampled_at=time.time())\n                    try:\n                        a=float(point.phi)\n                        if _viomi_pose_math.isfinite(a):\n                            data[\"position_heading\"]=a\n                    except (ValueError,TypeError,AttributeError):\n                        pass\n        except READ_ERRORS:\n            pass\n"
OLD_REFRESH="                return await self.hass.async_add_executor_job(self._poll)"
NEW_REFRESH="                data=await self.hass.async_add_executor_job(self._poll)\n                self.update_interval=timedelta(seconds=15 if data.get(\"activity\") in (\"cleaning\",\"returning\") else 30)\n                return data"
CMARK='VIOMI_DIRECT_POSITION_15S_V1'

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def transform_coord(source):
    if CMARK in source:
        require(source.count(CMARK)==1 and NEW_POSE in source and NEW_REFRESH in source,
                'Nieznana wersja szybkiej pozycji; bez zmian')
        return source
    require(source.count(OLD_POSE)==1 and source.count(OLD_REFRESH)==1 and
            source.count('import time\n')==1 and '_viomi_pose_math' not in source,
            'Nieznany coordinator.py; bez zmian')
    new=source.replace('import time\n','import time\nimport math as _viomi_pose_math\n',1)
    new=new.replace(OLD_POSE,NEW_POSE,1).replace(OLD_REFRESH,NEW_REFRESH,1)
    ast.parse(new);compile(new,str(COORD),'exec')
    return new

def transform_js(source):
    if MARK in source:
        require(source.count(MARK)==1 and HELPERS in source and NEW in source,
                'Nieznany znacznik pozycji; bez zmian')
        return source
    require(source.count(CLASS)==1 and source.count(ANCHOR)==1,'Nieznana karta Viomi')
    cls=source.index(CLASS);render=source.find('renderRooms(){',cls);pos=source.index(ANCHOR)
    require(cls<render<pos and 'project(x,y)' in source[cls:render],'Nieznany uklad mapy')
    for previous,marker in ((PREVIOUS_V2,'VIOMI_ROBOT_POSITION_DOT_V2'),(PREVIOUS_V1,'VIOMI_ROBOT_POSITION_DOT_V1')):
        if marker in source:
            require(source.count(previous)==1 and source.count(NEW)==1,'Nieznana poprzednia wersja znacznika')
            return source.replace(previous,HELPERS,1)
    require('viomiDrawRobotDot' not in source,'Nieznany znacznik')
    return source.replace(ANCHOR,NEW,1).replace(CLASS,HELPERS+CLASS,1)

def selftest():
    mock=CLASS+'\n  project(x,y){}\n  renderRooms(){\n    '+ANCHOR+'\n  }\n}\n// other patches preserved'
    new=transform_js(mock)
    assert transform_js(new)==new
    for old in (PREVIOUS_V1,PREVIOUS_V2):
        assert transform_js(mock.replace(CLASS,old+CLASS).replace(ANCHOR,NEW))==new
    assert new.replace(HELPERS,'',1).replace(NEW,ANCHOR,1)==mock
    sample='import time\nfrom datetime import timedelta\nREAD_ERRORS=(ValueError,TypeError,OSError)\nclass Test:\n    def _poll(self):\n        data={"activity":self.activity}\n        if True:\n            pass\n'+OLD_POSE+'        return data\n    async def _async_update_data(self):\n        if True:\n            if True:\n'+OLD_REFRESH+'\n'
    patched=transform_coord(sample)
    assert transform_coord(patched)==patched
    import asyncio
    from types import SimpleNamespace
    scope={}
    exec(compile(patched,'<test>','exec'),scope)
    c=scope['Test']()
    c.slow={'position_x':99,'position_y':99,'unrelated':123}
    c.activity='cleaning'
    c.device=SimpleNamespace(get_current_position=lambda:SimpleNamespace(pos_x=1.5,pos_y=-2,phi=0))
    async def runner(fn):return fn()
    c.hass=SimpleNamespace(async_add_executor_job=runner)
    d=asyncio.run(c._async_update_data())
    assert d['position_x']==1.5 and d['position_y']==-2 and d['unrelated']==123
    assert d['position_sampled_at']>0 and c.update_interval.total_seconds()==15
    c.activity='idle';c.device.get_current_position=lambda:None
    d=asyncio.run(c._async_update_data())
    assert d['position_x'] is None and d['position_sampled_at'] is None and c.update_interval.total_seconds()==30
    c.device.get_current_position=lambda:SimpleNamespace(pos_x=1100,pos_y=0,phi=0)
    assert c._poll()['position_sampled_at'] is None
    def fail():raise OSError('test')
    c.device.get_current_position=fail
    assert c._poll()['position_x'] is None
    print('PASS: direct position, 15/30 s cadence, stale/failed sample cleared, previous UI preserved',flush=True)

def atomic(path,content):
    fd,tmp=tempfile.mkstemp(prefix='.viomi-pos-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            f.write(content);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,path.stat().st_mode & 0o777)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--self-test',action='store_true')
    args=p.parse_args()
    selftest()
    if args.self_test:return
    for path in (TARGET,COORD):
        require(path.is_file() and not path.is_symlink(),'Brak pliku: '+str(path))
    old={p:p.read_text(encoding='utf-8') for p in (TARGET,COORD)}
    new={TARGET:transform_js(old[TARGET]),COORD:transform_coord(old[COORD])}
    version=RESOURCE+'?v=direct-position-15s-'+hashlib.sha256(new[TARGET].encode()).hexdigest()[:12]
    if shutil.which('node'):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'card.js';f.write_text(new[TARGET],encoding='utf-8')
            subprocess.run(['node','--check',str(f)],check=True)
        print('PASS: JS syntax')
    if not args.apply:
        print('DRY RUN: kompatybilne pliki, bez zmian');return
    token=os.environ.get('SUPERVISOR_TOKEN') or os.environ.get('HA_TOKEN')
    require(bool(token),'Uruchom w HA Terminal')
    with urllib.request.urlopen(HELPER,timeout=25) as f:source=f.read(200000)
    scope={'__name__':'helper'};exec(compile(source,HELPER,'exec'),scope)
    if os.environ.get('SUPERVISOR_TOKEN'):host,port,path='supervisor',80,'/core/websocket'
    else:host,port,path=os.environ.get('HA_WS_HOST','homeassistant'),int(os.environ.get('HA_WS_PORT','8123')),'/api/websocket'
    ws=scope['WS'](host,port,path)
    try:
        require(ws.recv().get('type')=='auth_required','Unexpected handshake')
        ws.send({'type':'auth','access_token':token})
        require(ws.recv().get('type')=='auth_ok','Authentication failed')
        matches=[r for r in ws.call('lovelace/resources') if r.get('url','').split('?')[0]==RESOURCE]
        require(len(matches)==1,'Brak jednoznacznego zasobu karty Viomi')
        res=matches[0]
        require(all(p.read_text(encoding='utf-8')==old[p] for p in old),'Pliki zmienily sie rownoczesnie')
        folder=ROOT/'viomi-ui-backups'
        require(not folder.is_symlink(),'Niebezpieczny katalog kopii')
        folder.mkdir(mode=0o700,exist_ok=True)
        backup=folder/('direct-position-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
        backup.mkdir(mode=0o700)
        for name,value in [('viomi-room-map.js',old[TARGET]),('coordinator.py',old[COORD]),('resource.json',json.dumps(res,indent=2))]:
            fd=os.open(backup/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(value)
        print('Backup:',backup,flush=True)
        try:
            for p in (COORD,TARGET):
                if old[p]!=new[p]:atomic(p,new[p])
            if res.get('url')!=version:
                ws.call('lovelace/resources/update',resource_id=res['id'],res_type='module',url=version)
            require(any(r.get('id')==res['id'] and r.get('url')==version for r in ws.call('lovelace/resources')),'Nie potwierdzono zasobu JS')
            require(all(p.read_text(encoding='utf-8')==new[p] for p in new),'Nie potwierdzono plikow')
        except Exception:
            for p in (TARGET,COORD):
                if old[p]!=new[p] and p.read_text(encoding='utf-8')==new[p]:atomic(p,old[p])
            try:
                current=[r for r in ws.call('lovelace/resources') if r.get('id')==res['id']]
                if len(current)==1 and current[0].get('url')==version and res['url']!=version:
                    ws.call('lovelace/resources/update',resource_id=res['id'],res_type='module',url=res['url'])
            except Exception:print('Resource rollback not verified; backup:',backup)
            raise
        print('SUCCESS: pliki gotowe; nie restartowano HA. Nowa kropka pojawi sie po restarcie Core.')
        print('Najpierw zakoncz sprzatanie pietra i zapisz mape. Potem ha core restart, Ctrl+F5.')
    finally:ws.close()
if __name__=='__main__':main()

#!/usr/bin/env python3
"""Fast map-derived position overlay, with labelled path and local fallback."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
from datetime import datetime, timezone

TARGET=Path('/config/www/viomi/viomi-room-map.js')
RESOURCE='/local/viomi/viomi-room-map.js'
HELPER='https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py'
MARK="// VIOMI_ROBOT_POSITION_DOT_V2"
CLASS='class ViomiRoomMap extends HTMLElement {'
PREVIOUS="// VIOMI_ROBOT_POSITION_DOT_V1\nfunction viomiRobotDotPoint(card){\n  const v=card.vac,c=card.crop,img=card.img;\n  if(!v||!card.loaded||!card.url||!img?.complete||!c||!(c.cw>0&&c.ch>0)||card.mapSwitchBusy||card.mapReview||v.attributes?.map_conflict===true)return null;\n  if(![\"cleaning\",\"returning\",\"paused\",\"idle\",\"docked\"].includes(v.state))return null;\n  const {position_x:x,position_y:y}=v.attributes||{};\n  if(!Number.isFinite(x)||!Number.isFinite(y))return null;\n  // Slow cached telemetry has no explicit sample time. Use the most recent\n  // coordinate change as a conservative age bound, never label it real-time.\n  const states=card._hass?.states||{};\n  const xs=states[\"sensor.viomi_v8_local_map_position_x\"],ys=states[\"sensor.viomi_v8_local_map_position_y\"];\n  if(!xs||!ys||[\"unknown\",\"unavailable\"].includes(xs.state)||[\"unknown\",\"unavailable\"].includes(ys.state))return null;\n  if(Math.abs(Number(xs.state)-x)>1e-5||Math.abs(Number(ys.state)-y)>1e-5)return null;\n  const times=[xs.last_changed,ys.last_changed].map(t=>Date.parse(t)).filter(Number.isFinite);\n  if(!times.length||Date.now()-Math.max(...times)>420000)return null;\n  const p=card.project(x,y);\n  if(!p||!p.every(Number.isFinite))return null;\n  const left=100*(p[0]-c.left)/c.cw,top=100*(p[1]-c.top)/c.ch;\n  if(left<0||left>100||top<0||top>100)return null;\n  return {left,top};\n}\n\nfunction viomiDrawRobotDot(card){\n  const box=card.img?.parentElement;\n  if(!box)return;\n  let dot=box.querySelector(\".viomi-robot-location-dot\");\n  if(!dot){\n    dot=document.createElement(\"span\");\n    dot.className=\"viomi-robot-location-dot\";\n    dot.setAttribute(\"role\",\"img\");\n    dot.setAttribute(\"aria-label\",\"Ostatnia odczytana pozycja odkurzacza\");\n    dot.title=\"Ostatnia pozycja z MiIO (odczyt okresowy)\";\n    Object.assign(dot.style,{position:\"absolute\",width:\"13px\",height:\"13px\",borderRadius:\"50%\",background:\"#e21c29\",border:\"2px solid white\",boxShadow:\"0 1px 5px #000b\",transform:\"translate(-50%,-50%)\",zIndex:\"7\",pointerEvents:\"none\",boxSizing:\"border-box\"});\n    box.appendChild(dot);\n  }\n  const p=viomiRobotDotPoint(card);\n  dot.style.display=p?\"block\":\"none\";\n  if(p){dot.style.left=p.left+\"%\";dot.style.top=p.top+\"%\";}\n}\n\n"
HELPERS="// VIOMI_ROBOT_POSITION_DOT_V2\nfunction viomiRobotDotPoint(card){\n  const v=card.vac,c=card.crop,img=card.img;\n  if(!v||!card.loaded||!card.url||!img?.complete||!c||!(c.cw>0&&c.ch>0)||card.mapSwitchBusy||card.mapReview||v.attributes?.map_conflict===true)return null;\n  if(![\"cleaning\",\"returning\",\"paused\",\"idle\",\"docked\"].includes(v.state))return null;\n  const {position_x:x,position_y:y}=v.attributes||{};\n  if(!Number.isFinite(x)||!Number.isFinite(y))return null;\n  // Slow cached telemetry has no explicit sample time. Use the most recent\n  // coordinate change as a conservative age bound, never label it real-time.\n  const states=card._hass?.states||{};\n  const xs=states[\"sensor.viomi_v8_local_map_position_x\"],ys=states[\"sensor.viomi_v8_local_map_position_y\"];\n  if(!xs||!ys||[\"unknown\",\"unavailable\"].includes(xs.state)||[\"unknown\",\"unavailable\"].includes(ys.state))return null;\n  if(Math.abs(Number(xs.state)-x)>1e-5||Math.abs(Number(ys.state)-y)>1e-5)return null;\n  const times=[xs.last_changed,ys.last_changed].map(t=>Date.parse(t)).filter(Number.isFinite);\n  if(!times.length||Date.now()-Math.max(...times)>420000)return null;\n  const p=card.project(x,y);\n  if(!p||!p.every(Number.isFinite))return null;\n  const left=100*(p[0]-c.left)/c.cw,top=100*(p[1]-c.top)/c.ch;\n  if(left<0||left>100||top<0||top>100)return null;\n  return {left,top};\n}\n\nfunction viomiDrawRobotDot(card){\n  const box=card.img?.parentElement;\n  if(!box)return;\n  let dot=box.querySelector(\".viomi-robot-location-dot\");\n  if(!dot){\n    dot=document.createElement(\"span\");\n    dot.className=\"viomi-robot-location-dot\";\n    dot.setAttribute(\"role\",\"img\");\n    dot.setAttribute(\"aria-label\",\"Ostatnia odczytana pozycja odkurzacza\");\n    dot.title=\"Ostatnia pozycja z MiIO (odczyt okresowy)\";\n    Object.assign(dot.style,{position:\"absolute\",width:\"13px\",height:\"13px\",borderRadius:\"50%\",background:\"#e21c29\",border:\"2px solid white\",boxShadow:\"0 1px 5px #000b\",transform:\"translate(-50%,-50%)\",zIndex:\"7\",pointerEvents:\"none\",boxSizing:\"border-box\"});\n    box.appendChild(dot);\n  }\n  viomiFastDotTick(card);\n  const fast=viomiFastDotProject(card),p=fast||viomiRobotDotPoint(card);\n  dot.style.display=p?\"block\":\"none\";\n  if(p){\n    dot.style.left=p.left+\"%\";dot.style.top=p.top+\"%\";\n    dot.style.background=p.kind===\"path\"?\"#e21c29a6\":\"#e21c29\";\n    dot.style.borderStyle=p.kind===\"path\"?\"dashed\":\"solid\";\n    dot.title=p.kind===\"pose\"?\"Pozycja z mapy (odczyt co 15 s)\":p.kind===\"path\"?\"Ostatni punkt trasy – przybliżenie, odczyt co 15 s\":\"Ostatni odczyt lokalny MiIO (do 5 min)\";\n    dot.setAttribute(\"aria-label\",dot.title);\n  }\n}\n\nfunction viomiFastDotCal(cal){\n  if(!Array.isArray(cal)||cal.length!==3)return \"\";\n  const v=cal.map(p=>[p?.vacuum?.x,p?.vacuum?.y,p?.map?.x,p?.map?.y]);\n  return v.every(p=>p.every(Number.isFinite))?JSON.stringify(v):\"\";\n}\n\nfunction viomiFastDotStamp(t){return typeof t===\"string\"?t.replace(\" \",\"T\").slice(0,19):\"\";}\n\nfunction viomiFastDotExtract(data,cal,stamp){\n  const md=data?.map_data;\n  if(!md||!cal||viomiFastDotCal(md.calibration)!==cal||!stamp)return null;\n  const times=[data.last_image_update_timestamp,data.last_successful_update_timestamp,data.last_update_timestamp].map(viomiFastDotStamp);\n  if(!times.includes(stamp))return null;\n  const valid=p=>p&&Number.isFinite(p.x)&&Number.isFinite(p.y)&&Math.abs(p.x)<100&&Math.abs(p.y)<100;\n  const p=md.vacuum_position;\n  if(valid(p))return {x:p.x,y:p.y,kind:\"pose\"};\n  // On the partial zero-ID V8 maps, upstream may intentionally omit realtime.\n  // The last recorded path point is an approximation, never an exact pose.\n  const path=md.path?.path;\n  if(Array.isArray(path)){\n    for(let i=path.length-1;i>=0;i--){\n      const line=path[i];\n      if(!Array.isArray(line)||!line.length)continue;\n      const p=line[line.length-1];\n      if(valid(p))return {x:p.x,y:p.y,kind:\"path\"};\n      break;\n    }\n  }\n  return null;\n}\n\nfunction viomiFastDotContext(card){\n  const v=card.vac,m=card.map,cal=viomiFastDotCal(card.cal);\n  if(!card.isConnected||!card.loaded||!card.url||!card.img?.complete||!v||!m||!cal||\n    ![\"cleaning\",\"returning\"].includes(v.state)||card.mapSwitchBusy||card.mapReview||v.attributes?.map_conflict===true||\n    [\"unknown\",\"unavailable\"].includes(m.state))return null;\n  const age=Date.now()-Date.parse(m.last_updated);\n  if(!Number.isFinite(age)||age>45000||age< -10000)return null;\n  return {entity:card.cfg.map_entity,cal,stamp:viomiFastDotStamp(m.state),run:JSON.stringify([v.state,v.last_changed,card.mapId||\"\",cal])};\n}\n\nfunction viomiFastDotTick(card){\n  if(document.hidden||!viomiFastDotContext(card)){\n    if(card._vdTimer){clearTimeout(card._vdTimer);card._vdTimer=null;}\n    card._vdFastSample=null;\n    return;\n  }\n  if(card._vdPending||card._vdTimer)return;\n  const delay=Math.max(0,15000-(Date.now()-(card._vdAttempt||0)));\n  card._vdTimer=setTimeout(async()=>{\n    card._vdTimer=null;\n    const c=viomiFastDotContext(card);\n    if(!c||document.hidden)return;\n    card._vdPending=true;card._vdAttempt=Date.now();\n    try{\n      if(card._vdEntry?.entity!==c.entity){\n        const e=await card._hass.callWS({type:\"config/entity_registry/get\",entity_id:c.entity});\n        if(e.platform!==\"robot_vacuum_map\"||!(/^[a-zA-Z0-9_-]+$/).test(e.config_entry_id||\"\"))throw Error(\"Wrong map integration\");\n        card._vdEntry={entity:c.entity,id:e.config_entry_id};\n      }\n      const report=await card._hass.callApi(\"GET\",\"diagnostics/config_entry/\"+card._vdEntry.id);\n      const now=viomiFastDotContext(card);\n      if(!now||now.entity!==c.entity||now.run!==c.run)return;\n      const p=viomiFastDotExtract(report?.data?.device_data,now.cal,now.stamp);\n      if(p)card._vdFastSample={...p,at:Date.now(),entity:now.entity,run:now.run};\n    }catch(e){/* Never send a robot command or use stale map coordinates. */}\n    finally{\n      card._vdPending=false;\n      if(card.isConnected){viomiDrawRobotDot(card);viomiFastDotTick(card);}\n    }\n  },delay);\n}\n\nfunction viomiFastDotProject(card){\n  const c=viomiFastDotContext(card),s=card._vdFastSample,b=card.crop;\n  if(!c||!s||s.entity!==c.entity||s.run!==c.run||Date.now()-s.at>30000||!b||!(b.cw>0&&b.ch>0))return null;\n  const p=card.project(s.x,s.y);\n  if(!p||!p.every(Number.isFinite))return null;\n  const left=100*(p[0]-b.left)/b.cw,top=100*(p[1]-b.top)/b.ch;\n  if(left<0||left>100||top<0||top>100)return null;\n  return {left,top,kind:s.kind};\n}\n\n"
ANCHOR="this.crop={left,top,cw,ch};"
NEW="this.crop={left,top,cw,ch};\n    viomiDrawRobotDot(this);"

def transform(source):
    if MARK in source:
        if source.count(MARK)==1 and HELPERS in source and NEW in source:return source
        raise RuntimeError('Unknown fast position patch; no change')
    if source.count(CLASS)!=1 or source.count(ANCHOR)!=1:
        raise RuntimeError('Unexpected Viomi card or crop anchor; no change')
    cls=source.index(CLASS)
    render=source.find('renderRooms(){',cls)
    pos=source.index(ANCHOR)
    if not cls<render<pos or 'project(x,y)' not in source[cls:render]:
        raise RuntimeError('Unexpected map rendering layout; no change')
    if 'VIOMI_ROBOT_POSITION_DOT_V1' in source:
        if source.count(PREVIOUS)!=1 or source.count(NEW)!=1:
            raise RuntimeError('Unexpected existing position dot; no change')
        return source.replace(PREVIOUS,HELPERS,1)
    if 'viomiDrawRobotDot' in source:
        raise RuntimeError('Unknown existing position marker; no change')
    return source.replace(ANCHOR,NEW,1).replace(CLASS,HELPERS+CLASS,1)

def selftest():
    mock=CLASS+'\n  project(x,y){}\n  renderRooms(){\n    '+ANCHOR+'\n  }\n}\n// other patches preserved'
    updated=transform(mock)
    assert transform(updated)==updated
    assert transform(mock.replace(CLASS,PREVIOUS+CLASS,1).replace(ANCHOR,NEW,1))==updated
    assert updated.replace(HELPERS,'',1).replace(NEW,ANCHOR,1)==mock
    for bad in ('unknown card',mock+CLASS,mock+ANCHOR,mock.replace('project(x,y)','other(x,y)'),mock+'// VIOMI_ROBOT_POSITION_DOT_V1'):
        try:transform(bad)
        except RuntimeError:pass
        else:raise AssertionError('Unknown source accepted')
    print('PASS: fast position marker; previous crop and controls preserved',flush=True)

def atomic(path,content):
    fd,tmp=tempfile.mkstemp(prefix='.viomi-crop-',dir=path.parent)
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
    if not TARGET.is_file() or TARGET.is_symlink():raise RuntimeError('Existing Viomi JS not found')
    old=TARGET.read_text(encoding='utf-8')
    new=transform(old)
    version=RESOURCE+'?v=position-dot-15s-'+hashlib.sha256(new.encode()).hexdigest()[:12]
    if shutil.which('node'):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'card.js';f.write_text(new,encoding='utf-8')
            subprocess.run(['node','--check',str(f)],check=True)
            print('PASS: installed card JS syntax',flush=True)
    if not args.apply:
        print('DRY RUN: compatible installed JS; no changes');return
    token=os.environ.get('SUPERVISOR_TOKEN') or os.environ.get('HA_TOKEN')
    if not token:raise RuntimeError('Run in HA Terminal')
    with urllib.request.urlopen(HELPER,timeout=25) as f:source=f.read(200000)
    scope={'__name__':'helper'};exec(compile(source,HELPER,'exec'),scope)
    if os.environ.get('SUPERVISOR_TOKEN'):host,port,path='supervisor',80,'/core/websocket'
    else:host,port,path=os.environ.get('HA_WS_HOST','homeassistant'),int(os.environ.get('HA_WS_PORT','8123')),'/api/websocket'
    ws=scope['WS'](host,port,path)
    try:
        if ws.recv().get('type')!='auth_required':raise RuntimeError('Unexpected handshake')
        ws.send({'type':'auth','access_token':token})
        if ws.recv().get('type')!='auth_ok':raise RuntimeError('Authentication failed')
        matches=[r for r in ws.call('lovelace/resources') if r.get('url','').split('?')[0]==RESOURCE]
        if len(matches)!=1:raise RuntimeError('Expected exactly one installed Viomi JS resource')
        res=matches[0]
        if TARGET.read_text(encoding='utf-8')!=old:raise RuntimeError('JS changed concurrently')
        if new!=old:
            root=Path('/config/viomi-ui-backups')
            if root.is_symlink():raise RuntimeError('Unsafe backup directory')
            root.mkdir(mode=0o700,exist_ok=True)
            backup=root/('position-dot-15s-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
            backup.mkdir(mode=0o700)
            for name,data in [('viomi-room-map.js',old),('resource.json',json.dumps(res,indent=2))]:
                fd=os.open(backup/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(data)
            print('Backup:',backup,flush=True)
            atomic(TARGET,new)
        try:
            if res.get('url')!=version:
                ws.call('lovelace/resources/update',resource_id=res['id'],res_type='module',url=version)
            if not any(r.get('id')==res['id'] and r.get('url')==version for r in ws.call('lovelace/resources')):
                raise RuntimeError('Resource verification failed')
            if TARGET.read_text(encoding='utf-8')!=new:raise RuntimeError('JS verification failed')
        except Exception:
            if new!=old and TARGET.read_text(encoding='utf-8')==new:atomic(TARGET,old)
            try:
                current=[r for r in ws.call('lovelace/resources') if r.get('id')==res['id']]
                if len(current)==1 and current[0].get('url')==version and res['url']!=version:
                    ws.call('lovelace/resources/update',resource_id=res['id'],res_type='module',url=res['url'])
            except Exception:print('Resource rollback not verified; inspect Lovelace resource')
            raise
        print('SUCCESS: position refresh every 15 s from cached map while cleaning. Refresh frontend. No robot commands or Core restart.')
    finally:ws.close()
if __name__=='__main__':main()

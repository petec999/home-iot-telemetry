#!/usr/bin/env python3
"""Patch only the existing Viomi live map card: pixel bounds, 5% margin."""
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
MARK="// VIOMI_LIVE_CONTENT_CROP_5_V2"
CLASS='class ViomiRoomMap extends HTMLElement {'
HELPERS="// VIOMI_LIVE_CONTENT_CROP_5_V2\nfunction viomiLiveFindBounds(data,w,h){\n  if(w<3||h<3||data.length!==4*w*h)return null;\n  const counts=new Map();\n  const key=i=>data[i+3]<16?0:((data[i]<<24)|(data[i+1]<<16)|(data[i+2]<<8)|255)>>>0;\n  let total=0,bg=0,best=0;\n  const sample=(x,y)=>{const k=key(4*(y*w+x)),n=(counts.get(k)||0)+1;counts.set(k,n);total++;if(n>best){best=n;bg=k;}};\n  for(let x=0;x<w;x++){sample(x,0);sample(x,h-1);}\n  for(let y=1;y<h-1;y++){sample(0,y);sample(w-1,y);}\n  if(best<total*.70)return null;\n  const br=(bg>>>24)&255,bg2=(bg>>>16)&255,bb=(bg>>>8)&255;\n  let x0=w,y0=h,x1=-1,y1=-1;\n  for(let y=0;y<h;y++)for(let x=0;x<w;x++){\n    const i=4*(y*w+x);\n    const same=bg===0?data[i+3]<16:data[i+3]>=16&&Math.max(Math.abs(data[i]-br),Math.abs(data[i+1]-bg2),Math.abs(data[i+2]-bb))<=8;\n    if(!same){x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y);}\n  }\n  return x1<x0||y1<y0?null:[x0,y0,x1+1,y1+1];\n}\n\nfunction viomiLivePadBounds(bounds,w,h){\n  if(!bounds)return [0,0,w,h];\n  const [x0,y0,x1,y1]=bounds;\n  if(!bounds.every(Number.isFinite)||x0<0||y0<0||x1>w||y1>h||x1<=x0||y1<=y0)return [0,0,w,h];\n  const pad=Math.max(2,Math.ceil(Math.max(x1-x0,y1-y0)*.05));\n  return [Math.max(0,Math.floor(x0-pad)),Math.max(0,Math.floor(y0-pad)),Math.min(w,Math.ceil(x1+pad)),Math.min(h,Math.ceil(y1+pad))];\n}\n\nfunction viomiLiveCropFor(card,w,h){\n  const img=card.img,src=img.currentSrc||img.src;\n  if(!img.complete||!src||!w||!h)return null;\n  const key=JSON.stringify([src,w,h]);\n  if(card._viomiLiveCropV2?.key===key)return card._viomiLiveCropV2.bounds;\n  let bounds=null;\n  try{\n    const c=document.createElement(\"canvas\"),ratio=Math.min(1,1200/Math.max(w,h));\n    c.width=Math.max(1,Math.ceil(w*ratio));c.height=Math.max(1,Math.ceil(h*ratio));\n    const ctx=c.getContext(\"2d\",{willReadFrequently:true});\n    ctx.imageSmoothingEnabled=false;\n    ctx.drawImage(img,0,0,c.width,c.height);\n    const b=viomiLiveFindBounds(ctx.getImageData(0,0,c.width,c.height).data,c.width,c.height);\n    if(b)bounds=[Math.max(0,Math.floor((b[0]-1)*w/c.width)),Math.max(0,Math.floor((b[1]-1)*h/c.height)),Math.min(w,Math.ceil((b[2]+1)*w/c.width)),Math.min(h,Math.ceil((b[3]+1)*h/c.height))];\n    c.width=c.height=1;\n  }catch(e){bounds=null;}\n  const crop=bounds?viomiLivePadBounds(bounds,w,h):null;\n  card._viomiLiveCropV2={key,bounds:crop};\n  return crop;\n}\n\n"
ANCHOR='    const cw=right-left,ch=bottom-top;'
NEW="    // Pixel crop is a display-only override; retain previous crop if uncertain.\n    if(this.loaded&&this.url&&!this.fullMap&&w&&h){\n      const livePixelCrop=viomiLiveCropFor(this,w,h);\n      if(livePixelCrop)[left,top,right,bottom]=livePixelCrop;\n    }\n"

def transform(source):
    if MARK in source:
        if source.count(MARK)==1 and HELPERS in source and NEW+ANCHOR in source:
            return source
        raise RuntimeError('Unknown live crop patch; no change')
    if 'VIOMI_LIVE_CONTENT_CROP_5_V1' in source:
        raise RuntimeError('Earlier pixel crop already installed; inspect before upgrading')
    if source.count(CLASS)!=1 or source.count(ANCHOR)!=1:
        raise RuntimeError('Unexpected Viomi card or crop anchor; no change')
    cls=source.index(CLASS)
    render=source.find('renderRooms(){',cls)
    pos=source.index(ANCHOR)
    downstream=source.find('this.crop={left,top,cw,ch}',pos)
    if not cls<render<pos<downstream:
        raise RuntimeError('Unexpected map rendering layout; no change')
    prefix=source[render:pos]
    for anchor in ('this.img.naturalWidth','this.img.naturalHeight','left','top','right','bottom','this.fullMap'):
        if anchor not in prefix:
            raise RuntimeError('Missing crop context: '+anchor)
    return source.replace(ANCHOR,NEW+ANCHOR,1).replace(CLASS,HELPERS+CLASS,1)

def selftest():
    mock=CLASS+'\n  renderRooms(){\n    const w=this.img.naturalWidth,h=this.img.naturalHeight;\n    let left=0,top=0,right=w,bottom=h;\n    if(!this.fullMap){ /* previous crop stays */ }\n'+ANCHOR+'\n    this.crop={left,top,cw,ch};\n  }\n}\n// other patches preserved'
    updated=transform(mock)
    assert transform(updated)==updated
    assert updated.replace(HELPERS,'',1).replace(NEW,'',1)==mock
    assert '/* previous crop stays */' in updated
    for bad in ('unknown card',mock+CLASS,mock+ANCHOR,mock.replace('this.img.naturalWidth','otherWidth'),mock.replace('renderRooms(){','anotherMethod(){')):
        try:transform(bad)
        except RuntimeError:pass
        else:raise AssertionError('Unknown source accepted')
    print('PASS: narrow coordinate-anchor patch, prior crop preserved, idempotence, rejection',flush=True)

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
    version=RESOURCE+'?v=livecrop5-'+hashlib.sha256(new.encode()).hexdigest()[:12]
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
            backup=root/('livecrop5-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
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
        print('SUCCESS: live crop 5%, also without rooms. Refresh frontend. No robot commands or Core restart.')
    finally:ws.close()
if __name__=='__main__':main()

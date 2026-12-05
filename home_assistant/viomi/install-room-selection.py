#!/usr/bin/env python3
"""Add exact Viomi room masks to the existing interactive Lovelace card only."""
import argparse, os, tempfile, urllib.request
from datetime import datetime, timezone
from pathlib import Path
HELPER="https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py"
MARK="// VIOMI_EXACT_ROOM_MASK_V1"
RESOURCE="/local/viomi/viomi-room-map.js"
VERSION=RESOURCE+"?v=13-exact-rooms1"
TARGET=Path("/config/www/viomi/viomi-room-map.js")
PATCH="\n// VIOMI_EXACT_ROOM_MASK_V1\n(() => {\nfunction roomSignature(rooms){\n  if(!rooms||typeof rooms!==\"object\")throw Error(\"No room metadata\");\n  return JSON.stringify(Object.entries(rooms).map(([k,r])=>{\n    const id=Number(k),b=[r.x0,r.y0,r.x1,r.y1];\n    if(!Number.isInteger(id)||id<10||id>59||Number(r.number??k)!==id||!b.every(Number.isFinite))throw Error(\"Invalid room\");\n    return [id,...b.map(x=>Math.round(x*20))];\n  }).sort((a,b)=>a[0]-b[0]));\n}\nfunction parseRoomGrid(bytes,rooms){\n  if(bytes.length<44)throw Error(\"Truncated map\");\n  const v=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);\n  const flags=v.getUint32(0,true),off=4+((flags&1)?44:0);\n  if(!(flags&2)||off+40>bytes.length||v.getUint32(off,true)!==v.getUint32(4,true))throw Error(\"Invalid image header\");\n  const h=v.getUint32(off+12,true),w=v.getUint32(off+16,true);\n  if(!w||!h||w*h>2000000||off+40+w*h>bytes.length)throw Error(\"Invalid image size\");\n  const ids=new Uint8Array(w*h),bounds=new Map();\n  for(let y=0;y<h;y++)for(let x=0;x<w;x++){\n    const p=bytes[off+40+y*w+x],id=p>=60&&p<=109?p-50:p>=10&&p<=59?p:0;\n    ids[(h-1-y)*w+x]=id;\n    if(id){const b=bounds.get(id)||[x,y,x,y];b[0]=Math.min(b[0],x);b[1]=Math.min(b[1],y);b[2]=Math.max(b[2],x);b[3]=Math.max(b[3],y);bounds.set(id,b);}\n  }\n  const signature=JSON.stringify([...bounds].sort((a,b)=>a[0]-b[0]).map(([id,b])=>[id,...b.map(x=>x-400)]));\n  if(!bounds.size||signature!==roomSignature(rooms))throw Error(\"Room geometry mismatch\");\n  return {w,h,ids};\n}\nfunction interiorPoints(grid){\n  const {w,h,ids}=grid,d=new Uint16Array(ids.length),best=new Map();\n  for(let y=0;y<h;y++)for(let x=0;x<w;x++){\n    const i=y*w+x,id=ids[i];if(!id)continue;\n    d[i]=1+Math.min(x&&ids[i-1]===id?d[i-1]:0,y&&ids[i-w]===id?d[i-w]:0,65534);\n  }\n  for(let y=h-1;y>=0;y--)for(let x=w-1;x>=0;x--){\n    const i=y*w+x,id=ids[i];if(!id)continue;\n    d[i]=Math.min(d[i],1+Math.min(x+1<w&&ids[i+1]===id?d[i+1]:0,y+1<h&&ids[i+w]===id?d[i+w]:0,65534));\n    if(!best.has(id)||d[i]>best.get(id)[2])best.set(id,[x,y,d[i]]);\n  }\n  return best;\n}\nfunction exactGridScale(grid,project,width,height){\n  const y=(grid.h-1-400)/20;\n  const a=project(-20,y),b=project(-19.95,y),c=project(-20,y-.05);\n  if(![a,b,c].every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)))throw Error(\"Missing calibration\");\n  const s=b[0]-a[0],tol=.02;\n  if(s<=0||Math.abs(a[0])>tol||Math.abs(a[1])>tol||Math.abs(b[1]-a[1])>tol||Math.abs(c[0]-a[0])>tol||Math.abs(c[1]-a[1]-s)>tol||Math.abs(grid.w*s-width)>tol||Math.abs(grid.h*s-height)>tol)throw Error(\"Unsupported rotation, trim or scale\");\n  return s;\n}\nfunction roomAt(grid,x,y){\n  const col=Math.floor(x),row=Math.floor(y);\n  return col>=0&&col<grid.w&&row>=0&&row<grid.h?grid.ids[row*grid.w+col]:0;\n}\nconst limit=32*1024*1024;\nfunction fromBase64(s){\n  if(typeof s!==\"string\"||!s.length||s.length>limit*4/3+8)throw Error(\"Missing/oversized map\");\n  const raw=atob(s),a=new Uint8Array(raw.length);\n  for(let i=0;i<raw.length;i++)a[i]=raw.charCodeAt(i);\n  return a;\n}\nasync function inflateBounded(bytes){\n  if(typeof DecompressionStream!==\"function\")throw Error(\"Browser decompression unavailable\");\n  const reader=new Blob([bytes]).stream().pipeThrough(new DecompressionStream(\"deflate\")).getReader();\n  const chunks=[];let total=0;\n  try{\n    for(;;){const {done,value}=await reader.read();if(done)break;total+=value.length;if(total>limit){await reader.cancel();throw Error(\"Oversized raw map\");}chunks.push(value);}\n  }finally{reader.releaseLock();}\n  const out=new Uint8Array(total);let off=0;for(const c of chunks){out.set(c,off);off+=c.length;}return out;\n}\nfunction sameBytes(a,b){if(a.length!==b.length)return false;for(let i=0;i<a.length;i++)if(a[i]!==b[i])return false;return true;}\nfunction calSignature(c){return JSON.stringify((c||[]).map(p=>[p?.vacuum?.x,p?.vacuum?.y,p?.map?.x,p?.map?.y]));}\nfunction titleFor(room,index){const name=room.name||\"\";return /^Pomieszczenie\\s*\\d+$/i.test(name)?\"Pokój \"+(index+1):name||\"Pokój \"+(index+1);}\nconst proto=ViomiRoomMap.prototype,originalSet=proto.setConfig,originalRender=proto.renderRooms;\nproto.setConfig=function(config){\n  this._maskGeneration=(this._maskGeneration||0)+1;this._maskKey=\"\";this._mask=null;this._maskPending=null;this._maskAttempt=0;this._maskFailure=\"\";\n  originalSet.call(this,config);\n  const box=this.img.parentElement;\n  const style=document.createElement(\"style\");\n  style.textContent=\".viomi-mask{position:absolute;pointer-events:none;image-rendering:pixelated;z-index:1}.viomi-mask-labels{position:absolute;inset:0;pointer-events:none;z-index:2}.viomi-mask-label{position:absolute;transform:translate(-50%,-50%);color:white;background:#193447e8;border:1px solid #ffffff99;border-radius:6px;padding:4px 7px;font:600 12px/1.2 sans-serif;max-width:45%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;box-shadow:0 1px 3px #0005}.viomi-mask-label.selected{background:#087c87;border-color:white}.viomi-mask-info{font-size:12px;color:var(--secondary-text-color);margin:7px 0}\";\n  this.shadowRoot.append(style);\n  this._maskCanvas=document.createElement(\"canvas\");this._maskCanvas.className=\"viomi-mask\";this._maskCanvas.hidden=true;\n  this._maskLabels=document.createElement(\"div\");this._maskLabels.className=\"viomi-mask-labels\";this._maskLabels.hidden=true;\n  this._maskInfo=document.createElement(\"div\");this._maskInfo.className=\"viomi-mask-info\";this._maskInfo.setAttribute(\"role\",\"status\");\n  box.insertBefore(this._maskCanvas,this.markers);box.insertBefore(this._maskLabels,this.markers);box.after(this._maskInfo);\n  box.addEventListener(\"click\",e=>{\n    if(!this._mask||this.zoneMode||this.moveId!==null||this.busy||this.mapReview||this.mapSwitchBusy||e.target.closest?.(\"button\"))return;\n    if(!this.loaded||!this.url||!this.crop?.cw||!this.crop?.ch||this._maskKey!==this._currentMaskKey())return;\n    const rect=box.getBoundingClientRect();if(!rect.width||!rect.height)return;\n    const x=(this.crop.left+(e.clientX-rect.left)*this.crop.cw/rect.width)/this._mask.scale;\n    const y=(this.crop.top+(e.clientY-rect.top)*this.crop.ch/rect.height)/this._mask.scale;\n    const id=roomAt(this._mask,x,y);if(!id||!this.rooms.some(r=>r.id===id))return;\n    this.error=\"\";if(this.selected.has(id))this.selected.delete(id);else this.selected.add(id);this.renderRooms();\n  });\n};\nproto._currentMaskKey=function(){\n  try{return this.url&&this.map?.attributes?.rooms?JSON.stringify([this.url,roomSignature(this.map.attributes.rooms),calSignature(this.cal)]):\"\";}catch(_){return \"\";}\n};\nproto._fetchExactMask=async function(key){\n  const generation=this._maskGeneration,source=this.url,entity=this.cfg.map_entity,cal=calSignature(this.cal),signature=roomSignature(this.map.attributes.rooms);\n  this._maskPending=key;this._maskAttempt=Date.now();this._maskFailure=\"\";\n  try{\n    if(!entity.startsWith(\"image.\")||!this._hass?.callApi)throw Error(\"Unsupported map entity\");\n    const entry=await this._hass.callWS({type:\"config/entity_registry/get\",entity_id:entity});\n    if(entry.platform!==\"robot_vacuum_map\"||!entry.config_entry_id||!(/^[a-zA-Z0-9_-]+$/).test(entry.config_entry_id))throw Error(\"Wrong map integration\");\n    const report=await this._hass.callApi(\"GET\",\"diagnostics/config_entry/\"+entry.config_entry_id);\n    const data=report?.data?.device_data,md=data?.map_data;\n    if(!md||roomSignature(md.rooms)!==signature||calSignature(md.calibration)!==cal)throw Error(\"Map metadata changed\");\n    const url=new URL(source,window.location.origin);\n    if(url.origin!==window.location.origin)throw Error(\"Foreign image URL\");\n    const response=await fetch(url.href,{cache:\"no-store\",credentials:\"same-origin\"});\n    if(!response.ok)throw Error(\"Image unavailable\");\n    const imageBytes=new Uint8Array(await response.arrayBuffer());\n    if(!sameBytes(imageBytes,fromBase64(data.map_image)))throw Error(\"Rendered image changed\");\n    const grid=parseRoomGrid(await inflateBounded(fromBase64(data.map_data_raw)),md.rooms);\n    if(generation!==this._maskGeneration||key!==this._currentMaskKey()||!this.isConnected||!this.img.complete)return;\n    grid.scale=exactGridScale(grid,(x,y)=>this.project(x,y),this.img.naturalWidth,this.img.naturalHeight);\n    grid.labels=interiorPoints(grid);grid.paintKey=\"\";\n    this._mask=grid;this._maskFailure=\"\";\n  }catch(_){if(generation===this._maskGeneration&&key===this._currentMaskKey())this._maskFailure=\"Dokładny obrys niedostępny – użyj listy pokoi. Nie wyznaczamy granic z kolorów.\";}\n  finally{\n    if(generation===this._maskGeneration&&this._maskPending===key){this._maskPending=null;if(this.isConnected)this.renderRooms();}\n  }\n};\nproto._paintMask=function(){\n  if(!this._maskCanvas||!this._maskLabels)return;\n  const g=this._mask,c=this.crop,good=!!(g&&c?.cw&&c?.ch&&this.loaded&&this.url);\n  this._maskCanvas.hidden=!good;this._maskLabels.hidden=!good||this.zoneMode||this.moveId!==null;\n  this.markers.style.visibility=good?\"hidden\":\"\";\n  this.img.parentElement.style.cursor=good&&!this.zoneMode&&this.moveId===null?\"pointer\":\"\";\n  this._maskInfo.textContent=good?\"Dotknij pokoju na mapie. Numer oznacza kolejność sprzątania.\":this._maskFailure||(this._maskPending?\"Sprawdzanie dokładnych granic pomieszczeń…\":\"Wybierz pokój z listy.\");\n  for(const [i,el] of [...this.roomsEl.children].entries()){\n    const room=this.rooms[i];if(!room)continue;const n=[...this.selected].indexOf(room.id)+1;\n    el.textContent=(n?n+\". \":\"\")+(room.icon&&room.icon!==\"○\"?room.icon+\" \":\"\")+titleFor(room,i);\n  }\n  if(!good){\n    for(const el of this.markers.children){\n      const match=el.title?.match(/ · ID (\\d+)/),i=match?this.rooms.findIndex(r=>r.id===Number(match[1])):-1;\n      if(i>=0){const room=this.rooms[i],n=[...this.selected].indexOf(room.id)+1;el.textContent=n?String(n):String(i+1);el.title=titleFor(room,i)+\" · ID \"+room.id;}\n    }\n    return;\n  }\n  Object.assign(this._maskCanvas.style,{width:100*g.w*g.scale/c.cw+\"%\",height:100*g.h*g.scale/c.ch+\"%\",left:-100*c.left/c.cw+\"%\",top:-100*c.top/c.ch+\"%\"});\n  const paintKey=JSON.stringify([...this.selected]);\n  if(g.paintKey!==paintKey){\n    this._maskCanvas.width=g.w;this._maskCanvas.height=g.h;\n    const ctx=this._maskCanvas.getContext(\"2d\"),im=ctx.createImageData(g.w,g.h);\n    for(let y=0;y<g.h;y++)for(let x=0;x<g.w;x++){\n      const i=y*g.w+x,id=g.ids[i];if(!id)continue;\n      const edge=!x||!y||x+1===g.w||y+1===g.h||g.ids[i-1]!==id||g.ids[i+1]!==id||g.ids[i-g.w]!==id||g.ids[i+g.w]!==id;\n      if(this.selected.has(id)){im.data.set(edge?[255,255,255,225]:[0,205,170,115],i*4);}\n      else if(edge)im.data.set([255,255,255,135],i*4);\n    }\n    ctx.putImageData(im,0,0);g.paintKey=paintKey;\n  }\n  this._maskLabels.replaceChildren();\n  for(const [i,room] of this.rooms.entries()){\n    let p=g.labels.get(room.id);if(!p)continue;\n    let x=(p[0]+.5)*g.scale,y=(p[1]+.5)*g.scale;\n    if(room.position){const custom=this.project(...room.position);if(custom&&roomAt(g,custom[0]/g.scale,custom[1]/g.scale)===room.id){[x,y]=custom;}}\n    if(x<c.left||x>=c.left+c.cw||y<c.top||y>=c.top+c.ch)continue;\n    const n=[...this.selected].indexOf(room.id)+1,label=document.createElement(\"span\");\n    label.className=\"viomi-mask-label\"+(n?\" selected\":\"\");label.textContent=(n?n+\". \":\"\")+titleFor(room,i);\n    label.style.left=100*(x-c.left)/c.cw+\"%\";label.style.top=100*(y-c.top)/c.ch+\"%\";\n    this._maskLabels.append(label);\n  }\n};\nproto.renderRooms=function(){\n  originalRender.call(this);\n  if(!this._maskCanvas)return;\n  const key=this._currentMaskKey();\n  if(key!==this._maskKey){this._maskKey=key;this._mask=null;this._maskFailure=\"\";this._maskAttempt=0;}\n  if(key&&!this._mask&&this.isConnected&&this.loaded&&this.img.complete&&this._maskPending!==key&&Date.now()-this._maskAttempt>60000){\n    this._fetchExactMask(key);\n  }\n  this._paintMask();\n};\n})();\n"
def transform(old):
    if MARK in old:
        if old.endswith(PATCH):
            return old
        raise RuntimeError("Unknown existing room mask patch; refusing overwrite")
    for anchor in ("class ViomiRoomMap extends HTMLElement", "renderRooms(){", "this.markers=", "this.crop={left,top,cw,ch}", "viomi_clean_rooms_profile_checked", 'customElements.define("viomi-room-map",ViomiRoomMap)'):
        if anchor not in old:
            raise RuntimeError("Unsupported interactive card: "+anchor)
    return old+PATCH

def atomic(path,content):
    fd,tmp=tempfile.mkstemp(prefix=".viomi-mask-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            f.write(content);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,path.stat().st_mode & 0o777)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def selftest():
    mock="\n".join(("class ViomiRoomMap extends HTMLElement","renderRooms(){","this.markers=","this.crop={left,top,cw,ch}","viomi_clean_rooms_profile_checked",'customElements.define("viomi-room-map",ViomiRoomMap)'))
    assert transform(mock)==mock+PATCH
    assert transform(transform(mock))==transform(mock)
    try:transform("unrelated card")
    except RuntimeError:pass
    else:raise AssertionError("Wrong card accepted")
    print("PASS: narrow, idempotent JS patch")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    selftest()
    if args.self_test:return
    if not TARGET.is_file() or TARGET.is_symlink():raise RuntimeError("Existing Viomi interactive card not found")
    old=TARGET.read_text(encoding="utf-8")
    new=transform(old)
    if not args.apply:
        print("DRY RUN: compatible installed JS; no changes");return
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    if not token:raise RuntimeError("Run in Home Assistant Terminal with Supervisor API permission")
    with urllib.request.urlopen(HELPER,timeout=25) as f:source=f.read(200000)
    scope={"__name__":"helper"};exec(compile(source,HELPER,"exec"),scope)
    if os.environ.get("SUPERVISOR_TOKEN"):host,port,path="supervisor",80,"/core/websocket"
    else:host,port,path=os.environ.get("HA_WS_HOST","homeassistant"),int(os.environ.get("HA_WS_PORT","8123")),"/api/websocket"
    ws=scope["WS"](host,port,path)
    try:
        if ws.recv().get("type")!="auth_required":raise RuntimeError("Unexpected handshake")
        ws.send({"type":"auth","access_token":token})
        if ws.recv().get("type")!="auth_ok":raise RuntimeError("Authentication failed")
        matches=[r for r in ws.call("lovelace/resources") if r.get("url","").split("?")[0]==RESOURCE]
        if len(matches)!=1:raise RuntimeError("Expected one installed Viomi JS resource")
        res=matches[0]
        if TARGET.read_text(encoding="utf-8")!=old:raise RuntimeError("JS changed concurrently")
        if new!=old:
            root=Path("/config/viomi-ui-backups")
            root.mkdir(mode=0o700,exist_ok=True)
            backup=root/("viomi-room-map-"+datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")+".js")
            fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"w",encoding="utf-8") as f:f.write(old)
            print("Backup:",backup)
            atomic(TARGET,new)
        try:
            if res.get("url")!=VERSION:
                ws.call("lovelace/resources/update",resource_id=res["id"],res_type="module",url=VERSION)
            if not any(r.get("id")==res["id"] and r.get("url")==VERSION for r in ws.call("lovelace/resources")):
                raise RuntimeError("Resource verification failed")
            if TARGET.read_text(encoding="utf-8")!=new:raise RuntimeError("JS verification failed")
        except Exception:
            if new!=old and TARGET.read_text(encoding="utf-8")==new:atomic(TARGET,old)
            raise
        print("SUCCESS: exact room selection installed; refresh HA frontend. No robot commands or Core restart.")
    finally:ws.close()
if __name__=="__main__":main()

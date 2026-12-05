#!/usr/bin/env python3
"""Crop saved Viomi PNG previews in the browser, without modifying original images."""
import argparse, copy, json, os, tempfile, urllib.request
from datetime import datetime, timezone
from pathlib import Path

HELPER="https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py"
URL="/local/viomi/viomi-floor-preview.js?v=1"
TYPE="custom:viomi-floor-preview"
IMAGES={"media-source://media_source/local/viomi/"+f+".png" for f in ("parter","pietro")}
JS="/* Viomi stored floor previews only. No robot calls or source image writes. */\nfunction findCrop(data,w,h){\n  const full=[0,0,w,h];\n  if(w<3||h<3||data.length!==4*w*h)return full;\n  const counts=new Map();\n  const key=i=>data[i+3]<16?0:((data[i]<<24)|(data[i+1]<<16)|(data[i+2]<<8)|255)>>>0;\n  let total=0,bg=0,best=0;\n  function sample(x,y){const k=key(4*(y*w+x)),n=(counts.get(k)||0)+1;counts.set(k,n);total++;if(n>best){best=n;bg=k;}}\n  for(let x=0;x<w;x++){sample(x,0);sample(x,h-1);}\n  for(let y=1;y<h-1;y++){sample(0,y);sample(w-1,y);}\n  if(best<total*.70)return full;\n  const br=(bg>>>24)&255,bg2=(bg>>>16)&255,bb=(bg>>>8)&255;\n  let x0=w,y0=h,x1=-1,y1=-1;\n  for(let y=0;y<h;y++)for(let x=0;x<w;x++){\n    const i=4*(y*w+x);\n    const same=bg===0?data[i+3]<16:data[i+3]>=16&&Math.max(Math.abs(data[i]-br),Math.abs(data[i+1]-bg2),Math.abs(data[i+2]-bb))<=8;\n    if(!same){x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y);}\n  }\n  if(x1<x0||y1<y0)return full;\n  const pad=Math.max(2,Math.ceil(Math.max(x1-x0+1,y1-y0+1)*.05));\n  return [Math.max(0,x0-pad),Math.max(0,y0-pad),Math.min(w,x1+1+pad),Math.min(h,y1+1+pad)];\n}\nclass ViomiFloorPreview extends HTMLElement {\n  setConfig(config) {\n    if (!/^media-source:\\/\\/media_source\\/local\\/viomi\\/(parter|pietro)\\.png$/.test(config.image||\"\")) throw Error(\"Nieprawidłowy plik mapy\");\n    this.cfg=config;this.full=false;this.picture=null;this.busy=false;this.generation=(this.generation||0)+1;this.started=false;\n    if(!this.shadowRoot)this.attachShadow({mode:\"open\"});\n    this.shadowRoot.innerHTML='<style>:host{display:block}ha-card{overflow:hidden}canvas{display:block;width:100%;height:auto;image-rendering:auto}canvas[hidden]{display:none}footer{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 12px;flex-wrap:wrap}button{font:inherit;color:var(--primary-color);background:none;border:0;padding:6px;cursor:pointer}small{color:var(--secondary-text-color);flex:1;min-width:100px}</style><ha-card><canvas hidden role=\"img\"></canvas><footer><small role=\"status\">Oczekiwanie na mapę…</small><button class=\"toggle\" hidden>Pełny obraz</button><button class=\"refresh\">Odśwież</button></footer></ha-card>';\n    this.canvas=this.shadowRoot.querySelector(\"canvas\");\n    this.canvas.setAttribute(\"aria-label\",config.image.endsWith(\"parter.png\")?\"Mapa parteru\":\"Mapa piętra\");\n    this.status=this.shadowRoot.querySelector(\"small\");\n    this.toggle=this.shadowRoot.querySelector(\".toggle\");\n    this.toggle.onclick=()=>{this.full=!this.full;this.draw();};\n    this.shadowRoot.querySelector(\".refresh\").onclick=()=>this.refresh();\n    this.start();\n  }\n  set hass(value){this._hass=value;this.start();}\n  connectedCallback(){this.start();if(!this.timer)this.timer=setInterval(()=>{if(this.isConnected&&this._hass&&!document.hidden)this.refresh();},90000);}\n  disconnectedCallback(){clearInterval(this.timer);this.timer=null;this.generation=(this.generation||0)+1;this.started=false;this.busy=false;}\n  start(){if(this.isConnected&&this.cfg&&this._hass&&!this.started){this.started=true;this.refresh();}}\n  async refresh(){\n    if(!this._hass||!this.cfg||this.busy)return;\n    const generation=this.generation;this.busy=true;\n    try{\n      const resolved=await this._hass.callWS({type:\"media_source/resolve_media\",media_content_id:this.cfg.image});\n      const url=new URL(resolved.url,window.location.origin);\n      if(url.origin!==window.location.origin||!url.pathname.startsWith(\"/media/local/viomi/\"))throw Error(\"Nieprawidłowy adres obrazu\");\n      const response=await fetch(url.href,{cache:\"no-store\",credentials:\"same-origin\"});\n      if(!response.ok)throw Error(\"Brak obrazu\");\n      const blob=await response.blob();\n      if(blob.size>20*1024*1024)throw Error(\"Obraz jest za duży\");\n      const local=URL.createObjectURL(blob);\n      const img=new Image();\n      try{await new Promise((ok,fail)=>{img.onload=ok;img.onerror=fail;img.src=local;});}finally{URL.revokeObjectURL(local);}\n      if(generation!==this.generation||!this.isConnected)return;\n      if(!img.naturalWidth||!img.naturalHeight)throw Error(\"Pusty obraz\");\n      this.picture=img;this.bounds=[0,0,img.naturalWidth,img.naturalHeight];\n      try{\n        const scale=Math.min(1,1024/Math.max(img.naturalWidth,img.naturalHeight));\n        const w=Math.max(1,Math.round(img.naturalWidth*scale)),h=Math.max(1,Math.round(img.naturalHeight*scale));\n        const scratch=document.createElement(\"canvas\");scratch.width=w;scratch.height=h;\n        const ctx=scratch.getContext(\"2d\",{willReadFrequently:true});ctx.imageSmoothingEnabled=false;\n        ctx.drawImage(img,0,0,w,h);\n        const b=findCrop(ctx.getImageData(0,0,w,h).data,w,h);\n        this.bounds=[Math.floor(b[0]*img.naturalWidth/w),Math.floor(b[1]*img.naturalHeight/h),Math.ceil(b[2]*img.naturalWidth/w),Math.ceil(b[3]*img.naturalHeight/h)];\n      }catch(_){/* Safe fallback: full original image. */}\n      this.draw();\n    }catch(_){if(generation===this.generation&&this.status)this.status.textContent=this.picture?\"Nie odświeżono – ostatni podgląd\":\"Brak dostępnego PNG – zapisz mapę lub odśwież.\";}\n    finally{if(generation===this.generation)this.busy=false;}\n  }\n  draw(){\n    const img=this.picture;if(!img)return;\n    const original=[0,0,img.naturalWidth,img.naturalHeight];\n    const b=this.full?original:this.bounds;\n    const w=b[2]-b[0],h=b[3]-b[1];\n    if(w<=0||h<=0)return;\n    const scale=Math.min(1,1600/Math.max(w,h));\n    this.canvas.width=Math.max(1,Math.round(w*scale));this.canvas.height=Math.max(1,Math.round(h*scale));\n    const ctx=this.canvas.getContext(\"2d\");ctx.imageSmoothingEnabled=false;\n    ctx.drawImage(img,b[0],b[1],w,h,0,0,this.canvas.width,this.canvas.height);\n    this.canvas.hidden=false;\n    const cropped=this.bounds.some((v,i)=>v!==original[i]);\n    this.toggle.hidden=!cropped;this.toggle.textContent=this.full?\"Przybliż\":\"Pełny obraz\";\n    this.status.textContent=this.full||!cropped?\"Podgląd zapisanej mapy\":\"Dopasowano do mapy\";\n  }\n  getCardSize(){return 4;}\n}\nif(!customElements.get(\"viomi-floor-preview\"))customElements.define(\"viomi-floor-preview\",ViomiFloorPreview);\n"

def transform(original):
    out=copy.deepcopy(original)
    views=[v for v in out.get("views",[]) if v.get("path")=="odkurzacz"]
    if len(views)!=1 or "VIOMI_DASHBOARD_V1" not in json.dumps(views[0]):
        raise RuntimeError("Cannot identify the existing Viomi view; no changes made")
    counts={k:0 for k in IMAGES}
    def walk(v):
        if isinstance(v,dict):
            image=v.get("image")
            if isinstance(image,str) and image in IMAGES and v.get("type") in ("picture",TYPE):
                counts[image]+=1
                v["type"]=TYPE
            for value in v.values():
                walk(value)
        elif isinstance(v,list):
            for value in v:
                walk(value)
    walk(views[0])
    if set(counts.values())!={1}:
        raise RuntimeError("Expected exactly one saved image per floor: "+str(counts))
    return out

def selftest():
    paths=sorted(IMAGES)
    cards=[{"type":"markdown","content":"VIOMI_DASHBOARD_V1"},{"type":"custom:viomi-room-map","map_entity":"image.test"},{"type":"vertical-stack","cards":[{"type":"picture","image":p,"tap_action":{"action":"none"}} for p in paths]}]
    original={"views":[{"path":"odkurzacz","cards":cards},{"path":"other","cards":[{"type":"picture","image":paths[0]}]}]}
    result=transform(original)
    assert result["views"][1]==original["views"][1]
    assert result["views"][0]["cards"][:2]==original["views"][0]["cards"][:2]
    assert all(c["type"]==TYPE for c in result["views"][0]["cards"][2]["cards"])
    assert all(c["type"]=="picture" for c in original["views"][0]["cards"][2]["cards"])
    assert transform(result)==result
    for bad in ({"views":[]},{"views":[{"path":"odkurzacz","cards":cards[:2]}]}):
        try: transform(bad)
        except RuntimeError: pass
        else: raise AssertionError("Unexpected dashboard accepted")
    print("PASS: preview-only dashboard transformation")

def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".viomi-preview-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f: f.write(data);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,0o644)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dashboard");p.add_argument("--apply",action="store_true");p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    selftest()
    if args.self_test:return
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    if not token: raise RuntimeError("Run in Home Assistant Terminal with Supervisor API permission")
    with urllib.request.urlopen(HELPER,timeout=25) as f: source=f.read(200000)
    scope={"__name__":"helper"};exec(compile(source,HELPER,"exec"),scope)
    if os.environ.get("SUPERVISOR_TOKEN"):host,port,path="supervisor",80,"/core/websocket"
    else:host,port,path=os.environ.get("HA_WS_HOST","homeassistant"),int(os.environ.get("HA_WS_PORT","8123")),"/api/websocket"
    ws=scope["WS"](host,port,path)
    kw={"url_path":args.dashboard} if args.dashboard else {}
    try:
        if ws.recv().get("type")!="auth_required":raise RuntimeError("Unexpected handshake")
        ws.send({"type":"auth","access_token":token})
        if ws.recv().get("type")!="auth_ok":raise RuntimeError("Authentication failed")
        original=ws.call("lovelace/config",force=True,**kw)
        new=transform(original)
        resources=ws.call("lovelace/resources")
        matching=[r for r in resources if r.get("url","").split("?")[0]==URL.split("?")[0]]
        if len(matching)>1:raise RuntimeError("Duplicate preview resources")
        if not args.apply:print("DRY RUN: two floor previews identified");return
        if ws.call("lovelace/config",force=True,**kw)!=original:raise RuntimeError("Dashboard changed concurrently")
        if new!=original:
            backup=Path("/config/lovelace-backups")/("before-viomi-preview-"+datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")+".json")
            backup.parent.mkdir(exist_ok=True)
            with backup.open("x",encoding="utf-8") as f:json.dump(original,f,ensure_ascii=False,indent=2)
            backup.chmod(0o600)
            print("Backup:",backup)
        atomic(Path("/config/www/viomi/viomi-floor-preview.js"),JS)
        if not matching:ws.call("lovelace/resources/create",res_type="module",url=URL)
        elif matching[0].get("url")!=URL:ws.call("lovelace/resources/update",resource_id=matching[0]["id"],res_type="module",url=URL)
        if new!=original:
            if ws.call("lovelace/config",force=True,**kw)!=original:raise RuntimeError("Dashboard changed concurrently; resource installed, view untouched")
            ws.call("lovelace/config/save",config=new,**kw)
        if ws.call("lovelace/config",force=True,**kw)!=new:raise RuntimeError("Dashboard verification failed")
        print("SUCCESS: Parter and Pietro preview cards updated. Refresh HA frontend; no restart. Original PNG files untouched.")
    finally:ws.close()
if __name__=="__main__":main()

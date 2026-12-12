"""Exact, fail-closed Viomi live-map V1 -> V2 retrofit.

V2 refuses asynchronously joined X/Y samples, separates implausible jumps
instead of drawing misleading straight connections, hides the extra HA route
by default and adds an explicitly labelled parter charger marker.
No floor navigation gates are modified or overridden.
"""
from __future__ import annotations

import hashlib
import patch_live_tracking_card as prior

INSTALLED_V1_SHA="9015f36b09b952469ba81edaf863a35844e425235872897a1145d8644ab9896c"
V1_MARKER="// VIOMI_LIVE_CLEANING_VIEW_V1"
V2_MARKER="// VIOMI_LIVE_CLEANING_VIEW_V2"


def require(condition,message):
    if not condition:raise ValueError(message)


def one(text,old,new):
    require(text.count(old)==1,"Unexpected live viewer source at "+old[:100])
    return text.replace(old,new,1)


def upgraded_suffix():
    s=prior.SUFFIX
    s=one(s,V1_MARKER,V2_MARKER)
    s=one(s,'''  function disconnect(card){''',r'''
  // The recorder stores X and Y as independent state_changed series. Join
  // ONLY one-to-one observations sampled within 2.5 seconds of each other.
  // Never reuse a stale value from one axis when the other changes.
  function pairedHistory(xHistory,yHistory,from,to){
    const xs=xHistory.map(readState).filter(Boolean).sort((a,b)=>a.t-b.t);
    const ys=yHistory.map(readState).filter(Boolean).sort((a,b)=>a.t-b.t);
    let i=0,j=0;
    const points=[];
    while(i<xs.length&&j<ys.length){
      const x=xs[i],y=ys[j],delta=x.t-y.t;
      if(Math.abs(delta)<=2500){
        const t=Math.max(x.t,y.t);
        if(t>=from&&t<=to&&validPos(x.v)&&validPos(y.v))
          points.push({x:x.v,y:y.v,t});
        ++i;++j;
      }else if(delta<0)++i;
      else ++j;
    }
    return normalise(points);
  }
  // Coordinates are meters. Segment gaps or impossible jumps are NEVER drawn
  // as direct paths across rooms, regardless of image resolution/refresh rate.
  function plausibleStep(previous,current){
    if(!previous)return false;
    const dt=(current.t-previous.t)/1000;
    if(!validNumber(dt)||dt<=0||dt>25)return false;
    const metres=Math.hypot(current.x-previous.x,current.y-previous.y);
    return metres<=Math.min(3.5,0.60*dt+0.30);
  }
  const DOCK_KEY="viomi-v8-private-parter-charger-v1";
  function mapKey(map){
    const cal=map?.attributes?.calibration_points,rooms=map?.attributes?.rooms;
    if(!mapping(map)||!rooms||typeof rooms!=="object")return "";
    const keys=Object.values(rooms).filter(r=>r&&
      [r.number,r.x0,r.y0,r.x1,r.y1].every(validNumber))
      .map(r=>[r.number,r.x0,r.y0,r.x1,r.y1])
      .sort((a,b)=>a[0]-b[0]);
    return keys.length>=2?JSON.stringify([cal,keys]):"";
  }
  function loadDock(card){
    const map=card._hass?.states?.[IMAGE],key=mapKey(map);
    if(!key)return null;
    // Do not display a parter anchor if Floor Control positively identifies
    // pietro; unknown is permitted only as a read-only visual label.
    try{
      const raw=window.localStorage.getItem(DOCK_KEY);
      const item=JSON.parse(raw||"null");
      const status=card._hass?.states?.["input_text.viomi_floor_status"]?.state;
      const decoded=JSON.parse(status||"{}");
      if(decoded?.a==="pietro"||item?.floor!=="parter"||item.key!==key||
         !validPos(item.x)||!validPos(item.y))return null;
      return item;
    }catch(_){return null;}
  }
  function storeDock(card,x,y){
    const key=mapKey(card._hass?.states?.[IMAGE]);
    if(!key||!validPos(x)||!validPos(y))return false;
    const data={floor:"parter",key,x,y,recorded_at:new Date().toISOString()};
    try{
      window.localStorage.setItem(DOCK_KEY,JSON.stringify(data));
      return true;
    }catch(_){return false;}
  }
  function imageToWorld(map,px,py){
    const pts=map?.attributes?.calibration_points;
    if(!Array.isArray(pts)||pts.length<3||![px,py].every(validNumber))return null;
    const [p,q,r]=pts;
    if(![p,q,r].every(a=>a?.vacuum&&a?.map&&
      [a.vacuum.x,a.vacuum.y,a.map.x,a.map.y].every(validNumber)))return null;
    const ax=q.map.x-p.map.x,ay=q.map.y-p.map.y,
          bx=r.map.x-p.map.x,by=r.map.y-p.map.y,
          det=ax*by-ay*bx;
    if(!Number.isFinite(det)||Math.abs(det)<1e-10)return null;
    const dx=px-p.map.x,dy=py-p.map.y,
          u=(dx*by-dy*bx)/det,v=(ax*dy-ay*dx)/det;
    const x=p.vacuum.x+u*(q.vacuum.x-p.vacuum.x)+v*(r.vacuum.x-p.vacuum.x);
    const y=p.vacuum.y+u*(q.vacuum.y-p.vacuum.y)+v*(r.vacuum.y-p.vacuum.y);
    return validPos(x)&&validPos(y)?[x,y]:null;
  }
  function disconnect(card){''')
    s=one(s,'''    let path="",previous=null;
    for(const pt of ui.points){''','''    let path="",previous=null;
    for(const pt of ui.points){''')
    s=one(s,'''      const gap=!previous||pt.t-previous.t>120000||
        Math.hypot(xy[0]-previous.xy[0],xy[1]-previous.xy[1])>
          Math.max(180,(pt.t-previous.t)*0.18);
      path+=(gap?"M":"L")+xy[0].toFixed(1)+" "+xy[1].toFixed(1)+" ";
      previous={t:pt.t,xy};''', '''      const gap=!plausibleStep(previous,pt);
      path+=(gap?"M":"L")+xy[0].toFixed(1)+" "+xy[1].toFixed(1)+" ";
      previous=pt;''')
    s=one(s,'''    ui.path.setAttribute("d",path.trim());
    const live=position(card)''','''    ui.path.setAttribute("d",path.trim());
    ui.path.style.display=ui.showTrace?"":"none";
    const saved=loadDock(card),station=saved&&convert(saved.x,saved.y);
    if(station&&station[0]>=0&&station[1]>=0&&station[0]<w&&station[1]<h){
      ui.dock.setAttribute("cx",station[0]);
      ui.dock.setAttribute("cy",station[1]);
      ui.dockLabel.setAttribute("x",station[0]+32);
      ui.dockLabel.setAttribute("y",station[1]-26);
      ui.dock.setAttribute("visibility","visible");
      ui.dockLabel.setAttribute("visibility","visible");
    }else{
      ui.dock.setAttribute("visibility","hidden");
      ui.dockLabel.setAttribute("visibility","hidden");
    }
    const live=position(card)''')
    s=one(s,'''      ui.path.setAttribute("d","");
      ui.dot.setAttribute("visibility","hidden");
      return;''','''      ui.path.setAttribute("d","");
      ui.dot.setAttribute("visibility","hidden");
      ui.dock?.setAttribute("visibility","hidden");
      ui.dockLabel?.setAttribute("visibility","hidden");
      return;''')
    s=one(s,'''      const timeline=[
        ...rows(all,X).map(readState).filter(Boolean).map(a=>({...a,k:"x"})),
        ...rows(all,Y).map(readState).filter(Boolean).map(a=>({...a,k:"y"}))
      ].sort((a,b)=>a.t-b.t);
      const minT=now-Math.min(3*3600000,Math.max(60000,(Number.isFinite(mins)?mins+0.5:2)*60000));
      let x=null,y=null,xt=0,yt=0,last=0;
      const trace=[];
      for(const entry of timeline){
        if(entry.k==="x"){x=entry.v;xt=entry.t;}else{y=entry.v;yt=entry.t;}
        const t=Math.max(xt,yt);
        if(t<minT||t-last<1500||!validPos(x)||!validPos(y)||
           Math.abs(xt-yt)>30000)continue;
        trace.push({x,y,t});last=t;
      }''','''      const minT=now-Math.min(3*3600000,Math.max(60000,(Number.isFinite(mins)?mins+0.5:2)*60000));
      const trace=pairedHistory(rows(all,X),rows(all,Y),minT,now);''')
    s=one(s,'''      ui.historyNote=trace.length>=2?"Ślad z historii HA i pomiarów live":"Ślad od otwarcia panelu";''','''      ui.historyNote=trace.length>=2?"Ślad orientacyjny z jednoczesnych próbek X/Y":"Ślad od otwarcia panelu";''')
    s=one(s,'''              ready:false,historyRequested:false,historyNote:"Ślad od otwarcia panelu"};''','''              ready:false,historyRequested:false,historyNote:"Ślad od otwarcia panelu",
              showTrace:false,placingDock:false};''')
    s=one(s,'''    ui.svg.append(ui.path,ui.dot);''','''    ui.dock=d.createElementNS("http://www.w3.org/2000/svg","circle");
    ui.dock.setAttribute("r","20");
    ui.dock.setAttribute("fill","#9c51ff");
    ui.dock.setAttribute("stroke","white");
    ui.dock.setAttribute("stroke-width","7");
    ui.dock.setAttribute("visibility","hidden");
    ui.dockLabel=d.createElementNS("http://www.w3.org/2000/svg","text");
    ui.dockLabel.textContent="Ładowarka · parter";
    ui.dockLabel.setAttribute("font-size","35");
    ui.dockLabel.setAttribute("font-weight","bold");
    ui.dockLabel.setAttribute("paint-order","stroke");
    ui.dockLabel.setAttribute("stroke","#20202c");
    ui.dockLabel.setAttribute("stroke-width","7");
    ui.dockLabel.setAttribute("fill","white");
    ui.dockLabel.setAttribute("visibility","hidden");
    ui.svg.append(ui.path,ui.dock,ui.dockLabel,ui.dot);''')
    s=one(s,'''    const style=d.createElement("style");''',r'''    const traceToggle=d.createElement("button");
    traceToggle.type="button";
    traceToggle.textContent="Pokaż dodatkowy ślad HA";
    traceToggle.onclick=()=>{
      ui.showTrace=!ui.showTrace;
      traceToggle.textContent=ui.showTrace?"Ukryj ślad HA":"Pokaż dodatkowy ślad HA";
      paint(card);
    };
    const stationButton=d.createElement("button");
    stationButton.type="button";
    stationButton.textContent="Zaznacz ładowarkę (kliknij mapę)";
    stationButton.onclick=()=>{
      ui.placingDock=!ui.placingDock;
      stationButton.textContent=ui.placingDock?
        "Anuluj wskazywanie ładowarki":"Zaznacz ładowarkę (kliknij mapę)";
      ui.box.style.cursor=ui.placingDock?"crosshair":"default";
      ui.note.textContent=ui.placingDock?
        "Kliknij dokładne położenie stacji na mapie. Zapis dotyczy tylko tej przeglądarki.":"";
    };
    ui.box.onclick=event=>{
      if(!ui.placingDock||!ui.ready)return;
      const element=ui.image.getBoundingClientRect();
      if(element.width<=0||element.height<=0)return;
      const px=(event.clientX-element.left)*ui.image.naturalWidth/element.width;
      const py=(event.clientY-element.top)*ui.image.naturalHeight/element.height;
      const pos=imageToWorld(card._hass?.states?.[IMAGE],px,py);
      if(!pos||!storeDock(card,pos[0],pos[1])){
        ui.note.textContent="Nie udało się potwierdzić ani zapisać położenia stacji.";
        return;
      }
      ui.placingDock=false;
      ui.box.style.cursor="default";
      stationButton.textContent="Zaznacz ładowarkę (kliknij mapę)";
      ui.note.textContent="Ładowarka zaznaczona w tej przeglądarce (parter).";
      paint(card);
    };
    const dockFromRobot=d.createElement("button");
    dockFromRobot.type="button";
    dockFromRobot.textContent="Stacja z pozycji robota po dokowaniu";
    dockFromRobot.onclick=()=>{
      const pose=position(card);
      if(card.vac?.state!=="docked"||card.vac?.attributes?.charging!=="on"||!pose||
         !storeDock(card,pose.x,pose.y)){
        ui.note.textContent="Robot musi być zadokowany i podać świeżą pozycję.";
        return;
      }
      ui.note.textContent="Zapisano punkt stacji z aktualnego dokowania na parterze.";
      paint(card);
    };
    ui.dockFromRobot=dockFromRobot;
    const style=d.createElement("style");''')
    s=one(s,'''    ui.root.append(title,warning,ui.stats,box,ui.note,reset,zoom,style);''','''    ui.root.append(title,warning,ui.stats,box,ui.note,reset,zoom,traceToggle,stationButton,dockFromRobot,style);''')
    s=one(s,'''    const area=number(a.cleaned_area),mins=number(a.cleaning_time),battery=number(a.battery_level);''','''    if(ui.dockFromRobot)ui.dockFromRobot.disabled=!(
      card.vac?.state==="docked"&&a.charging==="on"&&position(card));
    const area=number(a.cleaned_area),mins=number(a.cleaning_time),battery=number(a.battery_level);''')
    s=one(s,'''    ui.root.className="viomiLiveCleaningView";''','''    ui.root.className="viomiLiveCleaningView";''')
    s=one(s,'''    warning.textContent="Obraz z Home Assistant jest wyłącznie diagnostyczny. Nie potwierdza aktualnie używanej mapy ani nie odblokowuje sprzątania pokoi.";''','''    warning.textContent="Obraz z Home Assistant jest wyłącznie diagnostyczny. Nie potwierdza aktualnie używanej mapy ani nie odblokowuje sprzątania pokoi. Ślad HA jest przybliżony i domyślnie ukryty.";''')
    s=one(s,'''    ui.path.setAttribute("stroke","#00a6ff");''','''    ui.path.style.display="none";
    ui.path.setAttribute("stroke","#00a6ff");''')
    return s


def patch(source:bytes):
    new=upgraded_suffix().encode("utf-8")
    if V2_MARKER.encode() in source:
        require(source.count(V2_MARKER.encode())==1 and source.endswith(new),
                "Existing V2 live-viewer differs from reviewed source")
        return source
    require(hashlib.sha256(source).hexdigest()==INSTALLED_V1_SHA,
            "The live-map card does not match the reviewed installed V1")
    original=prior.SUFFIX.encode("utf-8")
    require(source.endswith(original) and source.count(V1_MARKER.encode())==1,
            "Unable to identify previous live viewer exactly")
    prefix=source[:-len(original)]
    require(hashlib.sha256(prefix).hexdigest()==prior.BASELINE,
            "Previous guarded native/gallery card was modified")
    return prefix+new

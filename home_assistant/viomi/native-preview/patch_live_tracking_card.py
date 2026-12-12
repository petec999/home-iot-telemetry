"""Read-only Viomi cloud-image map viewer added to the existing native HA card.

Does not relax native map proof, navigation interlocks or cloud-geometry gates.
"""
import hashlib

BASELINE="3b4778c61ee4861e7ceac9561e60003a044aa10f60739951eeea636831a9c307"
MARKER="// VIOMI_LIVE_CLEANING_VIEW_V1"
RESOURCE="/local/viomi/viomi-room-map.js"

SUFFIX=r"""
// VIOMI_LIVE_CLEANING_VIEW_V1
(() => {
  "use strict";
  const P=ViomiRoomMap.prototype, render=P.renderRooms,
        setConfig=P.setConfig, disconnected=P.disconnectedCallback;
  const IMAGE="image.salon_mi_robot_vacuum_mop_p_live_map";
  const X="sensor.viomi_v8_local_map_position_x";
  const Y="sensor.viomi_v8_local_map_position_y";
  const validNumber=x=>typeof x==="number"&&Number.isFinite(x);
  const number=x=>x==null||x===""?NaN:Number(x);
  const validPos=x=>validNumber(x)&&Math.abs(x)<=55;
  function stamp(x){
    if(validNumber(x))return x>1e12?x:x*1000;
    const t=Date.parse(x||"");
    return Number.isFinite(t)?t:NaN;
  }
  const time=x=>validNumber(x)?new Date(x).toLocaleTimeString("pl-PL"):"—";
  function mapping(map){
    const points=map?.attributes?.calibration_points;
    if(!Array.isArray(points)||points.length<3)return null;
    const [p,q,r]=points;
    if(![p,q,r].every(v=>v?.vacuum&&v?.map&&
      [v.vacuum.x,v.vacuum.y,v.map.x,v.map.y].every(validNumber)))return null;
    const ax=q.vacuum.x-p.vacuum.x,ay=q.vacuum.y-p.vacuum.y,
          bx=r.vacuum.x-p.vacuum.x,by=r.vacuum.y-p.vacuum.y,det=ax*by-ay*bx;
    if(!Number.isFinite(det)||Math.abs(det)<1e-10)return null;
    return (x,y)=>{
      if(!validPos(x)||!validPos(y))return null;
      const dx=x-p.vacuum.x,dy=y-p.vacuum.y;
      const u=(dx*by-dy*bx)/det,v=(ax*dy-ay*dx)/det;
      const xx=p.map.x+u*(q.map.x-p.map.x)+v*(r.map.x-p.map.x);
      const yy=p.map.y+u*(q.map.y-p.map.y)+v*(r.map.y-p.map.y);
      return validNumber(xx)&&validNumber(yy)?[xx,yy]:null;
    };
  }
  function position(card){
    const a=card.vac?.attributes||{},x=number(a.position_x),y=number(a.position_y),
          t=stamp(a.position_sampled_at);
    if(!validPos(x)||!validPos(y)||!validNumber(t)||t>Date.now()+10000||
       Date.now()-t>70000)return null;
    return {x,y,t};
  }
  function normalise(items){
    const byTime=new Map();
    for(const a of items){
      if(validPos(a?.x)&&validPos(a?.y)&&validNumber(a?.t))
        byTime.set(Math.round(a.t/1000),a);
    }
    return [...byTime.values()].sort((a,b)=>a.t-b.t).slice(-2000);
  }
  function disconnect(card){
    const ui=card._liveCleaningView;
    if(!ui)return;
    ++ui.generation;
    ui.root.remove();
    card._liveCleaningView=null;
  }
  function fitMap(card,ui){
    const map=card._hass?.states?.[IMAGE],convert=mapping(map);
    const w=ui.image.naturalWidth,h=ui.image.naturalHeight;
    if(!w||!h||w>8192||h>8192)return;
    const points=[];
    const rooms=map?.attributes?.rooms;
    if(convert&&rooms&&typeof rooms==="object"){
      for(const room of Object.values(rooms).slice(0,40)){
        if(!room||![room.x0,room.x1,room.y0,room.y1].every(validNumber))continue;
        for(const x of [room.x0,room.x1])
          for(const y of [room.y0,room.y1]){
            const p=convert(x,y);
            if(p&&p[0]>=0&&p[1]>=0&&p[0]<=w&&p[1]<=h)points.push(p);
          }
      }
    }
    const current=position(card);
    const visible=current&&convert&&convert(current.x,current.y);
    if(visible&&visible[0]>=0&&visible[1]>=0&&visible[0]<=w&&visible[1]<=h)
      points.push(visible);
    let left=0,top=0,right=w,bottom=h;
    if(!ui.full&&points.length>=4){
      const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
      const xmin=Math.min(...xs),xmax=Math.max(...xs),
            ymin=Math.min(...ys),ymax=Math.max(...ys);
      const pad=Math.max(80,(xmax-xmin)*0.18,(ymax-ymin)*0.18);
      if(xmax>xmin+100&&ymax>ymin+100){
        left=Math.max(0,xmin-pad);
        top=Math.max(0,ymin-pad);
        right=Math.min(w,xmax+pad);
        bottom=Math.min(h,ymax+pad);
      }
    }
    const cw=right-left,ch=bottom-top;
    ui.box.style.aspectRatio=cw+"/"+ch;
    for(const element of [ui.image,ui.svg]){
      element.style.position="absolute";
      element.style.width=(100*w/cw)+"%";
      element.style.height=(100*h/ch)+"%";
      element.style.left=(-100*left/cw)+"%";
      element.style.top=(-100*top/ch)+"%";
      element.style.maxWidth="none";
      element.style.maxHeight="none";
    }
  }
  function paint(card){
    const ui=card._liveCleaningView;
    if(!ui)return;
    const map=card._hass?.states?.[IMAGE],convert=mapping(map);
    const w=ui.image.naturalWidth,h=ui.image.naturalHeight;
    if(!ui.ready||!w||!h||w>8192||h>8192||!convert){
      ui.path.setAttribute("d","");
      ui.dot.setAttribute("visibility","hidden");
      return;
    }
    ui.svg.setAttribute("viewBox","0 0 "+w+" "+h);
    let path="",previous=null;
    for(const pt of ui.points){
      const xy=convert(pt.x,pt.y);
      if(!xy||xy[0]<0||xy[1]<0||xy[0]>=w||xy[1]>=h)continue;
      const gap=!previous||pt.t-previous.t>120000||
        Math.hypot(xy[0]-previous.xy[0],xy[1]-previous.xy[1])>
          Math.max(180,(pt.t-previous.t)*0.18);
      path+=(gap?"M":"L")+xy[0].toFixed(1)+" "+xy[1].toFixed(1)+" ";
      previous={t:pt.t,xy};
    }
    ui.path.setAttribute("d",path.trim());
    const live=position(card),xy=live&&convert(live.x,live.y);
    const age=Date.now()-stamp(map?.last_updated);
    const fresh=validNumber(age)&&age>=-10000&&age<90000;
    if(xy&&xy[0]>=0&&xy[1]>=0&&xy[0]<w&&xy[1]<h&&fresh){
      ui.dot.setAttribute("cx",xy[0]);
      ui.dot.setAttribute("cy",xy[1]);
      ui.dot.setAttribute("visibility","visible");
    }else{
      ui.dot.setAttribute("visibility","hidden");
    }
  }
  function readState(entry){
    const v=number(entry?.state??entry?.s),
          t=stamp(entry?.last_updated??entry?.last_changed??entry?.lu??entry?.lc);
    return validPos(v)&&validNumber(t)?{v,t}:null;
  }
  function rows(all,id){
    if(all&&typeof all==="object"&&!Array.isArray(all))
      return Array.isArray(all[id])?all[id]:[];
    if(Array.isArray(all)){
      const match=all.find(x=>Array.isArray(x)&&x.some(s=>s?.entity_id===id));
      return match||[];
    }
    return [];
  }
  async function restore(card,ui){
    const generation=ui.generation;
    try{
      const mins=number(card.vac?.attributes?.cleaning_time);
      const now=Date.now();
      const duration=Math.min(3*3600000,Math.max(8*60000,(Number.isFinite(mins)?mins+3:8)*60000));
      const all=await card._hass.callWS({
        type:"history/history_during_period",
        start_time:new Date(now-duration).toISOString(),
        end_time:new Date(now).toISOString(),
        entity_ids:[X,Y],
        minimal_response:false,no_attributes:true,significant_changes_only:false
      });
      if(card._liveCleaningView!==ui||ui.generation!==generation)return;
      const timeline=[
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
      }
      ui.points=normalise([...trace,...ui.points]);
      ui.historyNote=trace.length>=2?"Ślad z historii HA i pomiarów live":"Ślad od otwarcia panelu";
      update(card);
    }catch(_){
      if(card._liveCleaningView===ui&&ui.generation===generation){
        ui.historyNote="Ślad od otwarcia panelu (brak historii HA)";
        update(card);
      }
    }
  }
  function update(card){
    const ui=card._liveCleaningView;
    if(!ui)return;
    const a=card.vac?.attributes||{},map=card._hass?.states?.[IMAGE],
          live=position(card),age=Date.now()-stamp(map?.last_updated),
          mapFresh=map&&map.entity_id===IMAGE&&
            !["unknown","unavailable"].includes(map.state)&&
            validNumber(age)&&age>=-10000&&age<90000;
    const active=["cleaning","returning"].includes(card.vac?.state);
    if(active&&live&&mapFresh&&live.t!==ui.lastSample){
      ui.points=normalise([...ui.points,live]);
      ui.lastSample=live.t;
    }
    if(active&&!ui.historyRequested&&card._hass?.callWS){
      ui.historyRequested=true;
      void restore(card,ui);
    }
    const picture=map?.attributes?.entity_picture;
    const good=typeof picture==="string"&&
      picture.startsWith("/api/image_proxy/"+IMAGE+"?")&&!picture.includes("#");
    if(mapFresh&&good&&ui.loadedState!==map.state){
      ui.loadedState=map.state;
      ui.ready=false;
      ui.image.src=picture+"&v="+encodeURIComponent(map.state);
    }
    if(!mapFresh){
      ui.note.textContent="Obraz live nieświeży lub niedostępny — pozycja nie jest wyświetlana.";
    }else if(!mapping(map)){
      ui.note.textContent="Brak kalibracji obraz–pozycja. Pokazuję tylko mapę, bez śladu.";
    }else{
      ui.note.textContent=ui.historyNote+
        (live?" · pozycja "+time(live.t):" · brak świeżej pozycji")+
        " · obraz "+time(stamp(map.last_updated));
    }
    const area=number(a.cleaned_area),mins=number(a.cleaning_time),battery=number(a.battery_level);
    ui.stats.textContent=[
      "Stan: "+(card.vac?.state||"—"),
      "Powierzchnia: "+(validNumber(area)?area.toFixed(1)+" m²":"—"),
      "Czas: "+(validNumber(mins)?mins+" min":"—"),
      "Bateria: "+(validNumber(battery)?battery+"%":"—")
    ].join(" · ");
    paint(card);
  }
  function install(card){
    if(card.cfg?.entity!=="vacuum.viomi_v8_local"||!card.isConnected||
       !card._hass||!card.shadowRoot||!card._nativePreview?.box?.isConnected)return;
    if(card._liveCleaningView?.root?.isConnected)return;
    disconnect(card);
    const d=card.ownerDocument;
    const ui={root:d.createElement("section"),image:d.createElement("img"),
              svg:d.createElementNS("http://www.w3.org/2000/svg","svg"),
              path:d.createElementNS("http://www.w3.org/2000/svg","path"),
              dot:d.createElementNS("http://www.w3.org/2000/svg","circle"),
              note:d.createElement("p"),stats:d.createElement("p"),
              points:[],generation:0,loadedState:"",lastSample:0,
              ready:false,historyRequested:false,historyNote:"Ślad od otwarcia panelu"};
    ui.root.className="viomiLiveCleaningView";
    const title=d.createElement("strong");
    title.textContent="Sprzątanie na żywo · podgląd";
    const warning=d.createElement("p");
    warning.className="viomiLiveWarning";
    warning.textContent="Obraz z Home Assistant jest wyłącznie diagnostyczny. Nie potwierdza aktualnie używanej mapy ani nie odblokowuje sprzątania pokoi.";
    ui.stats.className="viomiLiveStats";
    ui.note.className="viomiLiveNote";
    ui.note.setAttribute("role","status");
    const box=d.createElement("div");
    box.className="viomiLiveBox";
    ui.box=box;
    ui.full=false;
    ui.image.alt="Bieżąca mapa sprzątania Viomi z Home Assistant";
    ui.image.draggable=false;
    ui.image.onload=()=>{
      if(card._liveCleaningView!==ui)return;
      ui.ready=ui.image.naturalWidth>0&&ui.image.naturalHeight>0;
      if(ui.ready)fitMap(card,ui);
      paint(card);
    };
    ui.image.onerror=()=>{
      if(card._liveCleaningView!==ui)return;
      ui.ready=false;
      ui.note.textContent="Nie udało się odczytać obrazu mapy live.";
      paint(card);
    };
    ui.path.setAttribute("stroke","#00a6ff");
    ui.path.setAttribute("stroke-width","8");
    ui.path.setAttribute("stroke-linejoin","round");
    ui.path.setAttribute("stroke-linecap","round");
    ui.path.setAttribute("fill","none");
    ui.dot.setAttribute("r","23");
    ui.dot.setAttribute("stroke","white");
    ui.dot.setAttribute("stroke-width","8");
    ui.dot.setAttribute("fill","#fa6500");
    ui.dot.setAttribute("visibility","hidden");
    ui.svg.append(ui.path,ui.dot);
    box.append(ui.image,ui.svg);
    const reset=d.createElement("button");
    reset.type="button";
    reset.textContent="Wyczyść lokalny ślad";
    reset.onclick=()=>{
      ui.points=[];
      ui.lastSample=0;
      ui.historyNote="Ślad od wyczyszczenia (lokalny)";
      ui.historyRequested=true;
      paint(card);
      update(card);
    };
    const zoom=d.createElement("button");
    zoom.type="button";
    zoom.textContent="Pełna mapa";
    zoom.onclick=()=>{
      ui.full=!ui.full;
      zoom.textContent=ui.full?"Przybliż pomieszczenia":"Pełna mapa";
      if(ui.ready)fitMap(card,ui);
      paint(card);
    };
    const style=d.createElement("style");
    style.textContent=".viomiLiveCleaningView{margin:12px 0;padding:12px;border:1px solid var(--divider-color);border-radius:10px}"
      +".viomiLiveWarning,.viomiLiveStats,.viomiLiveNote{font-size:13px;line-height:1.45;color:var(--secondary-text-color);margin:7px 0}"
      +".viomiLiveBox{position:relative;width:100%;margin:8px 0;line-height:0;overflow:hidden}"
      +".viomiLiveBox img{display:block;width:100%;height:auto;max-width:100%}"
      +".viomiLiveBox svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}"
      +".viomiLiveCleaningView button{font:inherit;padding:5px 9px;border:1px solid var(--divider-color);border-radius:7px;background:transparent}";
    ui.root.append(title,warning,ui.stats,box,ui.note,reset,zoom,style);
    const anchor=card._savedFloorGallery?.root?.isConnected?
      card._savedFloorGallery.root:card._nativePreview.box;
    anchor.after(ui.root);
    card._liveCleaningView=ui;
    update(card);
  }
  if(typeof render!=="function"||typeof setConfig!=="function")
    throw Error("Incompatible Viomi card for live display");
  P.setConfig=function(...args){
    disconnect(this);
    return setConfig.apply(this,args);
  };
  P.disconnectedCallback=function(...args){
    disconnect(this);
    return disconnected?.apply(this,args);
  };
  P.renderRooms=function(...args){
    const value=render.apply(this,args);
    install(this);
    update(this);
    return value;
  };
})();
"""

def patch(source:bytes):
    if MARKER.encode() in source:
        if source.count(MARKER.encode())!=1 or not source.endswith(SUFFIX.encode()):
            raise ValueError("Unexpected altered live-tracking patch")
        return source
    if hashlib.sha256(source).hexdigest()!=BASELINE:
        raise ValueError("Installed Viomi card differs from reviewed gallery version")
    for marker in (b"VIOMI_NATIVE_PREVIEW_ACTIONS_V2",
                   b"VIOMI_SAVED_FLOOR_GALLERY_V1",
                   b"class ViomiRoomMap extends HTMLElement"):
        if marker not in source:
            raise ValueError("Required private/native safety patches absent")
    return source+SUFFIX.encode()

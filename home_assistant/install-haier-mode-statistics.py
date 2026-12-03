#!/usr/bin/env python3
"""Install one read-only statistics card in existing HA heat-pump view."""
import argparse
import base64
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import tempfile

class WS:
    """Small RFC 6455 text-frame client; requires NO third-party Python modules."""
    def __init__(self, host, port, path):
        self.socket = socket.create_connection((host, port), timeout=18)
        self.socket.settimeout(25)
        self.buf = b""
        self.seq = 0
        key = base64.b64encode(os.urandom(16)).decode()
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Connection: Upgrade\r\nUpgrade: websocket\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.socket.sendall(request.encode("ascii"))
        response = b""
        while b"\r\n\r\n" not in response:
            data = self.socket.recv(4096)
            if not data:
                raise RuntimeError("WebSocket refused connection")
            response += data
            if len(response) > 16384:
                raise RuntimeError("WebSocket response headers too large")
        header, self.buf = response.split(b"\r\n\r\n", 1)
        status = header.split(b"\r\n", 1)[0]
        if b" 101 " not in status:
            raise RuntimeError("HA WebSocket upgrade refused: " + status.decode(errors="replace"))
        accept = base64.b64encode(hashlib.sha1((
            key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        if b"sec-websocket-accept: " + accept.lower() not in header.lower():
            raise RuntimeError("HA WebSocket handshake validation failed")

    def close(self):
        self.socket.close()

    def exact(self, n):
        while len(self.buf) < n:
            part = self.socket.recv(max(4096, n - len(self.buf)))
            if not part:
                raise RuntimeError("WebSocket connection closed unexpectedly")
            self.buf += part
        item, self.buf = self.buf[:n], self.buf[n:]
        return item

    def frame(self, op, data):
        mask = os.urandom(4)
        n = len(data)
        header = bytes([0x80 | op])
        if n < 126:
            header += bytes([0x80 | n])
        elif n < 65536:
            header += bytes([0x80 | 126]) + struct.pack("!H", n)
        else:
            header += bytes([0x80 | 127]) + struct.pack("!Q", n)
        masked = bytes(b ^ mask[i % 4] for i,b in enumerate(data))
        self.socket.sendall(header + mask + masked)

    def send(self, obj):
        self.frame(1, json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode("utf-8"))

    def recv(self):
        chunks=[]
        while True:
            a,b=self.exact(2)
            op=a & 0x0F
            is_final=bool(a & 0x80)
            masked=bool(b & 0x80)
            size=b & 0x7F
            if size==126: size=struct.unpack("!H",self.exact(2))[0]
            if size==127: size=struct.unpack("!Q",self.exact(8))[0]
            if size>4_000_000:
                raise RuntimeError("WebSocket message too large")
            mask=self.exact(4) if masked else None
            data=self.exact(size)
            if mask is not None:
                data=bytes(ch ^ mask[i%4] for i,ch in enumerate(data))
            if op==8:
                raise RuntimeError("Home Assistant closed WebSocket")
            if op==9:
                self.frame(10,data)
                continue
            if op==10:
                continue
            if op not in (0,1):
                continue
            chunks.append(data)
            if is_final:
                try:
                    return json.loads(b"".join(chunks).decode("utf-8"))
                except (ValueError,UnicodeDecodeError) as exc:
                    raise RuntimeError("Invalid HA WebSocket JSON") from exc

    def call(self, name, **kwargs):
        self.seq+=1
        id=self.seq
        self.send(dict(type=name,id=id,**kwargs))
        while True:
            answer=self.recv()
            if answer.get("type")=="result" and answer.get("id")==id:
                if not answer.get("success"):
                    raise RuntimeError(
                        f"{name} rejected: " + str(answer.get("error",{})))
                return answer["result"]

SOURCE = "// Local HA read-only dashboard. No network except authenticated HA WebSocket.\nconst IDS={\"mode\":\"select.haierpi_preset\",\"fl\":\"binary_sensor.haierpi_flimiton\",\"connected\":\"binary_sensor.haierpi_connected\",\"ch\":\"binary_sensor.haierpi_ch_heating_active\",\"dhw\":\"binary_sensor.haierpi_dhw_heating_active\",\"defrost\":\"binary_sensor.haierpi_defrost\",\"electric\":\"sensor.haier_bilans_prad_suma\",\"heat\":\"sensor.haier_bilans_cieplo_netto_suma\",\"hz\":\"sensor.haierpi_compressor_fact\",\"two\":\"sensor.haierpi_two\",\"curve\":\"sensor.haierpi_heating_curve_value\",\"out\":\"sensor.haierpi_tao\",\"ac\":\"sensor.zamel_lew_01_electricity_meter_power_active_phase_1\"};\nconst MODES=[\"Eco bez FLimit\",\"Eco z FLimit\",\"Quiet bez FLimit\",\"Quiet z FLimit\",\"Turbo bez FLimit\",\"Turbo z FLimit\"];\nconst UNKNOWN=\"Brak danych\";\nconst PHASES=[\"CO bez Airwella\",\"CO z Airwellem\",\"CO – Airwell mieszany/nieznany\",\"CWU\",\"Defrost\",\"Pozostałe\",\"Brak danych\"];\nconst STEP=300000, AC_W=200;\nfunction validNumber(x){return typeof x===\"number\"&&Number.isFinite(x)}\n\nfunction timeMs(x,seconds=false){return validNumber(x)?(seconds?x*1000:x):(typeof x===\"string\"?Date.parse(x):NaN)}\n\nfunction events(history,id){return (history[id]||[]).map(r=>({t:r.lu!==undefined?timeMs(r.lu,true):timeMs(r.last_updated??r.last_changed),v:r.s??r.state})).filter(r=>Number.isFinite(r.t)&&typeof r.v===\"string\").sort((a,b)=>a.t-b.t)}\n\nfunction statsIndex(stats,id){return new Map((stats[id]||[]).map(r=>[timeMs(r.start),r]).filter(([t])=>Number.isFinite(t)))}\n\nfunction stateIntervals(history,start,end){\n  const keys=[\"mode\",\"fl\",\"connected\",\"ch\",\"dhw\",\"defrost\"];\n  const ev=keys.flatMap(k=>events(history,IDS[k]).map(r=>({...r,k}))).sort((a,b)=>a.t-b.t);\n  const state={},result=[];let i=0,t=start;\n  while(i<ev.length&&ev[i].t<=start){state[ev[i].k]=ev[i].v;i++}\n  function snapshot(a,b){\n    const p=state.mode, f=state.fl;\n    const mode=state.connected===\"on\"&&[\"eco\",\"quiet\",\"turbo\"].includes(p)&&[\"on\",\"off\"].includes(f)\n      ?p[0].toUpperCase()+p.slice(1)+(f===\"on\"?\" z FLimit\":\" bez FLimit\"):UNKNOWN;\n    let phase=UNKNOWN;\n    if(state.connected===\"on\"){\n      if(state.defrost===\"on\")phase=\"Defrost\";\n      else if(state.defrost===\"off\"&&state.dhw===\"on\")phase=\"CWU\";\n      else if(state.defrost===\"off\"&&state.dhw===\"off\"&&state.ch===\"on\")phase=\"CO\";\n      else if(state.defrost===\"off\"&&state.dhw===\"off\"&&state.ch===\"off\")phase=\"Pozostałe\";\n    }\n    const last=result[result.length-1];\n    if(last&&last.mode===mode&&last.phase===phase&&last.end===a)last.end=b;\n    else result.push({start:a,end:b,mode,phase});\n  }\n  while(i<ev.length&&ev[i].t<end){\n    let next=ev[i].t;\n    if(next>t)snapshot(t,next);\n    while(i<ev.length&&ev[i].t===next){state[ev[i].k]=ev[i].v;i++}\n    t=next;\n  }\n  if(t<end)snapshot(t,end);\n  return result;\n}\n\nfunction newRow(){return {ms:0,energy:0,energyMs:0,entries:0,cleanMs:0,copMs:0,copE:0,copQ:0,hzSum:0,hzMs:0,deltaSum:0,deltaMs:0,outSum:0,outMs:0}}\n\nfunction summarize(history,stats,start,end){\n  if(end<=start||start%STEP!==0||end%STEP!==0||end-start>7*86400000)throw Error(\"Invalid aligned range\");\n  const intervals=stateIntervals(history,start,end);\n  const rows=Object.fromEntries([...MODES,UNKNOWN].map(k=>[k,newRow()]));\n  const phases=Object.fromEntries(PHASES.map(k=>[k,newRow()]));\n  const sm=Object.fromEntries([\"electric\",\"heat\",\"hz\",\"two\",\"curve\",\"out\",\"ac\"].map(k=>[k,statsIndex(stats,IDS[k])]));\n  let last=UNKNOWN,knownMs=0,transitions=0,energyMs=0,mixedEnergy=0,totalEnergy=0,knownHeatBins=0;\n  for(const seg of intervals){\n    rows[seg.mode].ms+=seg.end-seg.start;\n    if(seg.mode!==UNKNOWN)knownMs+=seg.end-seg.start;\n    if(last!==UNKNOWN&&seg.mode!==UNKNOWN&&last!==seg.mode){rows[seg.mode].entries++;transitions++}\n    last=seg.mode;\n  }\n  function delta(k,t){const p=sm[k].get(t-STEP)?.sum,c=sm[k].get(t)?.sum;return validNumber(p)&&validNumber(c)?c-p:null}\n  function mean(k,t){const x=sm[k].get(t)?.mean;return validNumber(x)?x:null}\n  let idx=0;\n  for(let t=start;t<end;t+=STEP){\n    let e=delta(\"electric\",t),q=delta(\"heat\",t);\n    if(!validNumber(e)||e<0)e=null;\n    if(validNumber(q))knownHeatBins++;\n    const ac=sm.ac.get(t);\n    const acClass=validNumber(ac?.min)&&validNumber(ac?.max)&&ac.max>=ac.min\n      ?(ac.max<AC_W?\"CO bez Airwella\":ac.min>=AC_W?\"CO z Airwellem\":\"CO – Airwell mieszany/nieznany\")\n      :\"CO – Airwell mieszany/nieznany\";\n    const pieces=[];\n    while(idx<intervals.length&&intervals[idx].end<=t)idx++;\n    for(let j=idx;j<intervals.length&&intervals[j].start<t+STEP;j++){\n      const seg=intervals[j],ms=Math.min(seg.end,t+STEP)-Math.max(seg.start,t);\n      if(ms>0)pieces.push({mode:seg.mode,phase:seg.phase===\"CO\"?acClass:seg.phase,ms});\n    }\n    const modes=new Set(pieces.map(x=>x.mode));\n    if(e!==null){\n      energyMs+=STEP;totalEnergy+=e;\n      if(modes.size>1)mixedEnergy+=e;\n    }\n    for(const p of pieces){\n      const a=rows[p.mode],b=phases[p.phase];\n      b.ms+=p.ms;\n      if(e!==null){const share=e*p.ms/STEP;for(const x of [a,b]){x.energy+=share;x.energyMs+=p.ms}}\n    }\n    // Never mix measurements from two presets, defrost/CWU or AC-assisted CO.\n    const pure=pieces.length>0&&pieces.reduce((s,p)=>s+p.ms,0)===STEP\n      &&pieces.every(p=>p.mode===pieces[0].mode&&p.phase===\"CO bez Airwella\")\n      &&pieces[0].mode!==UNKNOWN;\n    if(!pure)continue;\n    const a=rows[pieces[0].mode];a.cleanMs+=STEP;\n    if(e!==null&&validNumber(q)&&q>=0){a.copE+=e;a.copQ+=q;a.copMs+=STEP}\n    const hz=mean(\"hz\",t),two=mean(\"two\",t),curve=mean(\"curve\",t),out=mean(\"out\",t);\n    if(hz!==null){a.hzSum+=hz*STEP;a.hzMs+=STEP}\n    if(two!==null&&curve!==null){a.deltaSum+=(two-curve)*STEP;a.deltaMs+=STEP}\n    if(out!==null){a.outSum+=out*STEP;a.outMs+=STEP}\n  }\n  return {start,end,rows,phases,knownMs,energyMs,totalEnergy,mixedEnergy,transitions,knownHeatBins};\n}\n\nfunction selfTest(){\n const s=1700000100000, end=s+4*STEP, h={}, st={};\n function eq(a,b){if(Math.abs(a-b)>1e-8)throw Error(\"Test failed \"+a+\" != \"+b)}\n function add(k,values){h[IDS[k]]=values.map(([dt,v])=>({lu:(s+dt)/1000,s:v}))}\n add(\"mode\",[[0,\"turbo\"],[STEP+STEP/2,\"quiet\"]]);\n add(\"fl\",[[0,\"on\"],[STEP*3,\"off\"]]);\n add(\"connected\",[[0,\"on\"]]);add(\"ch\",[[0,\"on\"]]);add(\"dhw\",[[0,\"off\"]]);add(\"defrost\",[[0,\"off\"],[STEP*2,\"on\"],[STEP*3,\"off\"]]);\n for(const k of [\"electric\",\"heat\"])st[IDS[k]]=[-1,0,1,2,3].map((n)=>({start:s+n*STEP,sum:(n+1)*(k===\"electric\"?1:3)}));\n for(const k of [\"hz\",\"two\",\"curve\",\"out\",\"ac\"])st[IDS[k]]=[0,1,2,3].map(n=>({start:s+n*STEP,mean:{hz:45,two:33,curve:31,out:0,ac:5}[k],min:k===\"ac\"?5:0,max:k===\"ac\"?5:0}));\n let r=summarize(h,st,s,end);\n eq(r.rows[\"Turbo z FLimit\"].ms,STEP*1.5);eq(r.rows[\"Turbo z FLimit\"].energy,1.5);\n eq(r.rows[\"Quiet z FLimit\"].energy,1.5);eq(r.rows[\"Quiet bez FLimit\"].energy,1);eq(r.totalEnergy,4);\n eq(r.mixedEnergy,1);eq(r.transitions,2);eq(r.rows[\"Turbo z FLimit\"].copQ,3);eq(r.rows[\"Turbo z FLimit\"].cleanMs,STEP);\n eq(r.phases.Defrost.energy,1);eq(r.phases[\"CO bez Airwella\"].energy,3);\n eq(Object.values(r.rows).reduce((a,b)=>a+b.energy,0),r.totalEnergy);\n eq(Object.values(r.phases).reduce((a,b)=>a+b.ms,0),end-s);\n delete h[IDS.fl];r=summarize(h,st,s,end);eq(r.rows[UNKNOWN].ms,end-s);eq(r.knownMs,0);\n add(\"fl\",[[0,\"on\"]]);st[IDS.electric].splice(2,1);r=summarize(h,st,s,end);eq(r.energyMs,STEP*2);eq(r.totalEnergy,2);\n // AC mixed and missing metadata must not enter the clean comparison.\n st[IDS.ac][0].max=800;r=summarize(h,st,s,end);eq(r.rows[\"Turbo z FLimit\"].cleanMs,0);\n return \"PASS: time split, mode transitions, energy conservation, defrost exclusion, missing mode, missing counter bin, mixed AC\";\n}\n\n\nfunction fmt(x,n=1){return validNumber(x)?x.toLocaleString(\"pl-PL\",{minimumFractionDigits:n,maximumFractionDigits:n}):\"—\"}\nfunction ratio(a,b){return b>0?a/b:null}\nfunction cell(tr,tag,s){const e=document.createElement(tag);e.textContent=String(s);tr.append(e);return e}\nclass HaierModeStatistics extends HTMLElement {\n  constructor(){super();this.attachShadow({mode:\"open\"});this.hours=24;this.cache=new Map();this.generation=0;this.lastStart=0;}\n  setConfig(config){this.config=config||{};if(!this.shadowRoot.firstChild)this.build()}\n  set hass(hass){this._hass=hass;if(this.isConnected&&this.status&&!this.started)this.refresh()}\n  getCardSize(){return 9}\n  connectedCallback(){if(!this.shadowRoot.firstChild)this.build();if(this._hass&&!this.started)this.refresh();this.timer=setInterval(()=>{if(this._hass&&this.isConnected&&Date.now()-this.lastStart>=900000)this.refresh()},900000)}\n  disconnectedCallback(){clearInterval(this.timer);this.generation++;this.started=false;this.busy=false}\n  build(){\n    this.shadowRoot.innerHTML='<style>ha-card{padding:16px;box-sizing:border-box}h2{font-size:20px;margin:0 0 12px}h3{font-size:15px;margin:14px 0 6px}.controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}button{font:inherit;background:var(--card-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color);border-radius:8px;padding:7px 12px;cursor:pointer}button.active{border-color:var(--primary-color);color:var(--primary-color);font-weight:bold}button:disabled{opacity:.5;cursor:default}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}th,td{padding:9px 7px;text-align:right;border-bottom:1px solid var(--divider-color);white-space:nowrap}th:first-child,td:first-child{text-align:left}th{color:var(--secondary-text-color);font-weight:600}small,.note{font-size:12px;color:var(--secondary-text-color);line-height:1.55}.status{margin:8px 0;font-size:13px}.error{color:var(--error-color,#b00020)}</style><ha-card><h2>Haier – skuteczność trybów</h2><div class=\"controls\"><button id=\"day\">24 h</button><button id=\"week\">7 dni</button><button id=\"refresh\">Odśwież</button></div><div class=\"status\"></div><div class=\"body\"></div></ha-card>';\n    this.status=this.shadowRoot.querySelector(\".status\");this.body=this.shadowRoot.querySelector(\".body\");\n    for(const [id,n] of [[\"day\",24],[\"week\",168]])this.shadowRoot.getElementById(id).onclick=()=>{this.hours=n;this.refresh()};\n    this.shadowRoot.getElementById(\"refresh\").onclick=()=>{this.cache.delete(this.hours);this.refresh()};\n    this.highlight();\n  }\n  highlight(){for(const [id,n] of [[\"day\",24],[\"week\",168]]){const b=this.shadowRoot.getElementById(id);b.classList.toggle(\"active\",this.hours===n);b.setAttribute(\"aria-pressed\",String(this.hours===n))}}\n  async refresh(){\n    if(!this._hass||!this.isConnected)return;\n    const gen=++this.generation,hours=this.hours;this.started=true;this.lastStart=Date.now();this.highlight();\n    const cached=this.cache.get(hours);\n    if(cached&&Date.now()-cached.fetched<600000){this.render(cached.result);return}\n    this.status.className=\"status\";this.status.textContent=\"Odczyt historii HA…\";this.body.replaceChildren();\n    // Complete five-minute bins only; allow recorder a minute to finish its aggregation.\n    const end=Math.floor((Date.now()-60000)/STEP)*STEP,start=end-hours*3600000,iso=t=>new Date(t).toISOString();\n    try{\n      const history=await this._hass.callWS({type:\"history/history_during_period\",start_time:iso(start),end_time:iso(end),entity_ids:[\"mode\",\"fl\",\"connected\",\"ch\",\"dhw\",\"defrost\"].map(k=>IDS[k]),include_start_time_state:true,minimal_response:true,no_attributes:true,significant_changes_only:false});\n      if(gen!==this.generation)return;\n      const stats=await this._hass.callWS({type:\"recorder/statistics_during_period\",start_time:iso(start-STEP),end_time:iso(end),period:\"5minute\",statistic_ids:[\"electric\",\"heat\",\"hz\",\"two\",\"curve\",\"out\",\"ac\"].map(k=>IDS[k]),types:[\"sum\",\"mean\",\"min\",\"max\"]});\n      if(gen!==this.generation)return;\n      const result=summarize(history||{},stats||{},start,end);this.cache.set(hours,{result,fetched:Date.now()});this.render(result);\n    }catch(error){if(gen!==this.generation)return;this.status.className=\"status error\";this.status.textContent=\"Nie udało się odczytać historii lub statystyk. Sprawdź Recorder i uprawnienia. Spróbuj Odśwież.\";this.body.replaceChildren()}\n  }\n  render(r){\n    const range=r.end-r.start,h=ms=>ms/3600000,table=(headers,rows)=>{const box=document.createElement(\"div\");box.className=\"scroll\";const t=document.createElement(\"table\"),head=document.createElement(\"thead\"),tr=document.createElement(\"tr\");headers.forEach(x=>cell(tr,\"th\",x));head.append(tr);t.append(head);const tbody=document.createElement(\"tbody\");for(const row of rows){const tr=document.createElement(\"tr\");row.forEach((v,i)=>cell(tr,i===0?\"th\":\"td\",v));tbody.append(tr)}t.append(tbody);box.append(t);return box};\n    const num=(x,ms,n=1)=>ms>0?fmt(x,n):\"—\";\n    const date=new Intl.DateTimeFormat(\"pl-PL\",{dateStyle:\"short\",timeStyle:\"short\",timeZone:this._hass?.config?.time_zone});\n    this.status.className=\"status\";this.status.textContent=date.format(r.start)+\" – \"+date.format(r.end)+\" · tryby \"+fmt(100*r.knownMs/range,0)+\"% pokrycia · energia \"+fmt(100*r.energyMs/range,0)+\"%\";\n    const lines=[...MODES,UNKNOWN].map(m=>{const x=r.rows[m],cop=x.copMs>=3*STEP&&x.copE>=0.05?x.copQ/x.copE:null;return [m,fmt(h(x.ms),2),fmt(100*x.ms/range,1),num(x.energy,x.energyMs,2),x.entries,fmt(h(x.cleanMs),2),fmt(cop,2),fmt(ratio(x.hzSum,x.hzMs),1),fmt(ratio(x.deltaSum,x.deltaMs),1),fmt(ratio(x.outSum,x.outMs),1)]});\n    const p=document.createElement(\"p\");p.className=\"note\";p.textContent=\"Energia Haiera: \"+num(r.totalEnergy,r.energyMs,2)+\" kWh; przełączenia między znanymi trybami: \"+r.transitions+\". Energia w mieszanych przedziałach: \"+num(r.mixedEnergy,r.energyMs,2)+\" kWh (podzielona proporcjonalnie do czasu).\";\n    const h3=document.createElement(\"h3\");h3.textContent=\"Kontekst pracy\";\n    const phases=PHASES.map(m=>{const x=r.phases[m];return [m,fmt(h(x.ms),2),num(x.energy,x.energyMs,2)]});\n    const note=document.createElement(\"p\");note.className=\"note\";note.textContent=\"Czas = zapis nastawy (również postój), nie czas pracy sprężarki. Wartości COP, Hz, ΔT i TAO dotyczą pełnych 5-min okien CO bez defrostu, CWU i istotnego poboru Airwella (max < 200 W). COP = suma ciepła netto / suma prądu w tych samych oknach, min. 15 min i 0,05 kWh. Brak lub luka danych nie jest zerem. ΔT = TWO minus krzywa. Nie ma jeszcze korekty na wiatr, słońce ani kominek; porównanie trybów jest opisowe.\";\n    this.body.replaceChildren(table([\"Tryb\",\"Czas h\",\"% okna\",\"kWh*\",\"Wejścia\",\"CO solo h\",\"COP CO\",\"Hz CO\",\"ΔT °C\",\"TAO °C\"],lines),p,h3,table([\"Stan\",\"Czas h\",\"kWh*\"],phases),note);\n  }\n}\nif(!customElements.get(\"haier-mode-statistics\"))customElements.define(\"haier-mode-statistics\",HaierModeStatistics);\nwindow.customCards=window.customCards||[];\nif(!window.customCards.some(x=>x.type===\"haier-mode-statistics\"))window.customCards.push({type:\"haier-mode-statistics\",name:\"Haier – skuteczność trybów\",description:\"Statystyki 24 h i 7 dni; wyłącznie odczyt.\"});\n"
NAME = "haier-mode-statistics-v1.js"
URL = "/local/" + NAME
TYPE = "custom:haier-mode-statistics"
CARD = {"type": TYPE}
UNITS = {
    "sensor.haier_bilans_prad_suma": "kWh",
    "sensor.haier_bilans_cieplo_netto_suma": "kWh",
    "sensor.haierpi_compressor_fact": "Hz",
    "sensor.haierpi_two": "°C",
    "sensor.haierpi_heating_curve_value": "°C",
    "sensor.haierpi_tao": "°C",
    "sensor.zamel_lew_01_electricity_meter_power_active_phase_1": "W",
}
CATEGORIES = [
    "select.haierpi_preset", "binary_sensor.haierpi_flimiton",
    "binary_sensor.haierpi_connected", "binary_sensor.haierpi_ch_heating_active",
    "binary_sensor.haierpi_dhw_heating_active", "binary_sensor.haierpi_defrost",
]

def contains(obj, kind):
    if isinstance(obj, dict):
        return obj.get("type") == kind or any(contains(v, kind) for k,v in obj.items() if k in ("views","cards","sections","card"))
    if isinstance(obj, list):
        return any(contains(v, kind) for v in obj)
    return False

def transform(config):
    if not isinstance(config, dict) or config.get("strategy") or not isinstance(config.get("views"), list):
        raise ValueError("Pulpit nie jest edytowalnym pulpitem Lovelace")
    out = copy.deepcopy(config)
    views = [v for v in out["views"] if isinstance(v, dict) and v.get("path") == "pompa-ciepla"]
    if len(views) != 1 or views[0].get("strategy"):
        raise ValueError("Nie znaleziono jednej zakładki pompa-ciepla")
    v = views[0]
    if contains(v, TYPE):
        return out
    if v.get("type") == "sections" and isinstance(v.get("sections"), list):
        v["sections"].append({"type":"grid","cards":[copy.deepcopy(CARD)]})
    elif isinstance(v.get("cards"), list) and v.get("type") != "panel" and not v.get("panel"):
        v["cards"].append(copy.deepcopy(CARD))
    else:
        raise ValueError("Nieobsługiwany układ zakładki; bez zmian")
    return out

def selftest():
    before={"views":[{"path":"pompa-ciepla","cards":[{"type":"history-graph","entities":["sensor.haierpi_historia_trybow"]}]},{"path":"inne","cards":[]}]}
    snapshot=copy.deepcopy(before)
    after=transform(before)
    assert before==snapshot and after["views"][1]==before["views"][1]
    assert after["views"][0]["cards"]==before["views"][0]["cards"]+[CARD]
    assert transform(after)==after and contains(after, TYPE)
    assert transform({"views":[{"path":"pompa-ciepla","type":"sections","sections":[]} ]})["views"][0]["sections"][0]["cards"]==[CARD]
    try:
        transform({"views":[]})
    except ValueError:
        pass
    else:
        raise AssertionError("Should refuse unknown view")
    print("SELFTEST OK")

def preflight(client):
    states={s.get("entity_id"):s for s in client.call("get_states")}
    for entity,unit in UNITS.items():
        if states.get(entity,{}).get("attributes",{}).get("unit_of_measurement") != unit:
            raise RuntimeError("Brak encji lub niewłaściwa jednostka: "+entity)
    if any(e not in states for e in CATEGORIES):
        raise RuntimeError("Brak wymaganych encji trybu, CO lub odszraniania")
    end=datetime.now(timezone.utc)
    start=end-timedelta(minutes=40)
    history=client.call("history/history_during_period",start_time=start.isoformat(),end_time=end.isoformat(),entity_ids=CATEGORIES,include_start_time_state=True,minimal_response=True,no_attributes=True,significant_changes_only=False)
    if not isinstance(history,dict) or not history.get(CATEGORIES[0]) or not history.get(CATEGORIES[1]):
        raise RuntimeError("Brak historii presetu lub FLimit w Recorder")
    stats=client.call("recorder/statistics_during_period",start_time=start.isoformat(),end_time=end.isoformat(),period="5minute",statistic_ids=list(UNITS),types=["sum","mean","min","max"])
    for entity in ("sensor.haier_bilans_prad_suma","sensor.haier_bilans_cieplo_netto_suma"):
        rows=stats.get(entity,[]) if isinstance(stats,dict) else []
        if not any(isinstance(r.get("sum"),(float,int)) and isinstance(r.get("start"),(float,int)) for r in rows):
            raise RuntimeError("Brak statystyk energii: "+entity)
    print("HA API, jednostki i historia: OK")

def read_resources(client):
    result=client.call("lovelace/resources/list")
    if not isinstance(result,list):
        raise RuntimeError("Nieobsługiwana lista zasobów Lovelace")
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    selftest()
    if args.self_test:
        return
    root=Path("/config")
    www=root/"www"
    if not (root/"configuration.yaml").is_file() or not www.is_dir() or www.is_symlink():
        raise RuntimeError("Wymagany terminal HA i istniejący katalog /config/www")
    token=os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RuntimeError("Terminal nie ma uprawnień Supervisor API")
    client=WS("supervisor",80,"/core/websocket")
    created=None
    written=False
    save_attempted=False
    destination=www/NAME
    try:
        if client.recv().get("type")!="auth_required":
            raise RuntimeError("Nieoczekiwane uwierzytelnianie HA")
        client.send({"type":"auth","access_token":token})
        if client.recv().get("type")!="auth_ok":
            raise RuntimeError("HA odrzucił uwierzytelnianie")
        preflight(client)
        resources=read_resources(client)
        before=client.call("lovelace/config",force=True)
        after=transform(before)
        same=[r for r in resources if str(r.get("url","")).split("?")[0]==URL]
        if len(same)>1 or (same and (same[0].get("type")!="module" or same[0].get("url")!=URL)):
            raise RuntimeError("Konflikt istniejącego zasobu; nic nie nadpisano")
        if destination.is_symlink() or (destination.exists() and (not destination.is_file() or destination.read_bytes()!=SOURCE.encode("utf-8"))):
            raise RuntimeError("Konflikt lokalnego pliku; nic nie nadpisano")
        if before==after and same and destination.is_file():
            print("Statystyki już zainstalowane. Bez zmian.")
            return
        if not args.apply:
            print("DRY RUN OK. Gotowe do dodania karty.")
            return
        folder=root/"lovelace-backups"
        if folder.is_symlink():
            raise RuntimeError("Nieprawidłowy katalog kopii")
        folder.mkdir(mode=0o700,exist_ok=True)
        fd,backup=tempfile.mkstemp(prefix="haier-statistics-",suffix=".json",dir=folder)
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump({"dashboard":before,"resources":resources},f,ensure_ascii=False,indent=2)
            f.flush()
            os.fsync(f.fileno())
        if client.call("lovelace/config",force=True)!=before or read_resources(client)!=resources:
            raise RuntimeError("Równoległa zmiana pulpitu; przerwano")
        if not destination.exists():
            with destination.open("xb") as f:
                f.write(SOURCE.encode("utf-8"))
            written=True
        if not same:
            created=client.call("lovelace/resources/create",res_type="module",url=URL)
            if not isinstance(created, dict) or not created.get("id"):
                raise RuntimeError("Niepotwierdzony zapis zasobu; sprawdź zasoby i kopię")
        if client.call("lovelace/config",force=True)!=before:
            raise RuntimeError("Równoległa zmiana pulpitu; przerwano")
        if before!=after:
            save_attempted=True
            client.call("lovelace/config/save",config=after)
        if client.call("lovelace/config",force=True)!=after or not any(r.get("url")==URL and r.get("type")=="module" for r in read_resources(client)):
            raise RuntimeError("Weryfikacja zapisu nieudana. Kopia: "+backup)
        print("OK: Pompa ciepła – skuteczność sześciu trybów, 24 h i 7 dni.")
        print("Kopia:",backup)
        print("Odśwież przeglądarkę. Bez restartu HA.")
    except Exception:
        # Never remove an asset if dashboard save may already have succeeded.
        if not save_attempted and "before" in locals() and not contains(before,TYPE):
            removed=not created
            if created and created.get("id"):
                try:
                    client.call("lovelace/resources/delete",resource_id=created["id"])
                    removed=True
                except Exception:
                    removed=False
            if written and removed and not ("same" in locals() and same):
                destination.unlink(missing_ok=True)
        raise
    finally:
        client.close()

if __name__=="__main__":
    main()

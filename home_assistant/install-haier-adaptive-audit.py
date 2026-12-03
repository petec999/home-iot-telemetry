#!/usr/bin/env python3
"""Install read-only Adaptive transition audit in existing HA heat-pump view."""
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

SOURCE = "// Read-only HA Recorder audit, no control actions.\nconst IDS={\"mode\":\"sensor.haierpi_historia_trybow\",\"reason\":\"sensor.haierpi_adaptive_powod_decyzji\",\"connected\":\"binary_sensor.haierpi_connected\",\"ch\":\"binary_sensor.haierpi_ch_heating_active\",\"dhw\":\"binary_sensor.haierpi_dhw_heating_active\",\"defrost\":\"binary_sensor.haierpi_defrost\",\"electric\":\"sensor.haier_bilans_prad_suma\",\"heat\":\"sensor.haier_bilans_cieplo_netto_suma\",\"hz\":\"sensor.haierpi_compressor_fact\",\"two\":\"sensor.haierpi_two\",\"curve\":\"sensor.haierpi_heating_curve_value\",\"out\":\"sensor.haierpi_tao\",\"room\":\"sensor.temperature_and_humidity_sensor_5_temperatura\",\"ac\":\"sensor.zamel_lew_01_electricity_meter_power_active_phase_1\"};\nconst MODES=[\"Eco bez FLimit\",\"Eco z FLimit\",\"Quiet bez FLimit\",\"Quiet z FLimit\",\"Turbo bez FLimit\",\"Turbo z FLimit\"],STEP=300000,MIN=60000,HIST=[\"mode\",\"reason\",\"connected\",\"ch\",\"dhw\",\"defrost\"],STATS=[\"electric\",\"heat\",\"hz\",\"two\",\"curve\",\"out\",\"room\",\"ac\"];\nfunction num(x){return typeof x===\"number\"&&Number.isFinite(x)}\n\nfunction stamp(x,seconds=false){return num(x)?x*(seconds?1000:1):typeof x===\"string\"?Date.parse(x):NaN}\n\nfunction series(history,k){\n const rows=(history[IDS[k]]||[]).map(r=>({t:r.lu!==undefined?stamp(r.lu,true):stamp(r.last_updated??r.last_changed),v:r.s??r.state})).filter(x=>num(x.t)&&typeof x.v===\"string\").sort((a,b)=>a.t-b.t);\n const out=[];for(const x of rows){const p=out.at(-1);if(p?.t===x.t)out[out.length-1]=x;else if(p?.v!==x.v)out.push(x)}return out;\n}\n\nfunction latest(rows,t){let l=0,r=rows.length;while(l<r){let m=(l+r)>>1;if(rows[m].t<=t)l=m+1;else r=m}return l?rows[l-1]:null}\n\nfunction constant(rows,a,b,value){return b<=a||(latest(rows,a)?.v===value&&!rows.some(x=>x.t>a&&x.t<b&&x.v!==value))}\n\nfunction reasonAt(rows,t){const before=latest(rows,t),after=rows.find(x=>x.t>t&&x.t<=t+2*MIN),valid=x=>x&&![\"unknown\",\"unavailable\",\"\"].includes(x.v);return {before:valid(before)?before:null,after:valid(after)?after:null}}\n\nfunction audit(history,stats,start,end){\n if(!num(start)||!num(end)||end<=start||end%STEP||end-start>7*86400000)throw Error(\"Invalid period\");\n const h=Object.fromEntries(HIST.map(k=>[k,series(history,k)]));\n const sm=Object.fromEntries(STATS.map(k=>[k,new Map((stats[IDS[k]]||[]).map(r=>[stamp(r.start),r]).filter(([t])=>num(t)))]));\n const phase=[[\"connected\",\"on\"],[\"ch\",\"on\"],[\"dhw\",\"off\"],[\"defrost\",\"off\"]];\n function clean(a,b){return phase.every(([k,v])=>constant(h[k],a,b,v))}\n function window(a,b,mode){\n  if(a<start-30*MIN||b>end||b<=a)return {error:\"Brak pełnego okna\"};\n  if(!clean(a,b)||!constant(h.mode,a,b,mode))return {error:\"Zmiana trybu, CWU, defrost lub brak telemetrii\"};\n  const n=(b-a)/STEP, sums={electric:0,heat:0,hz:0,two:0,curve:0,out:0,room:0},means=[\"hz\",\"two\",\"curve\",\"out\",\"room\"];let heatOK=true;\n  for(let t=a;t<b;t+=STEP){\n   const ac=sm.ac.get(t);\n   if(!num(ac?.max)||ac.max>=200)return {error:\"Airwell aktywny lub brak pomiaru\"};\n   const e=sm.electric.get(t)?.sum,p=sm.electric.get(t-STEP)?.sum;\n   if(!num(e)||!num(p)||e<p)return {error:\"Luka lub reset licznika prądu\"};\n   sums.electric+=e-p;\n   const q=sm.heat.get(t)?.sum,prev=sm.heat.get(t-STEP)?.sum;\n   if(!num(q)||!num(prev)||q<prev)heatOK=false;else sums.heat+=q-prev;\n   for(const k of means){let v=sm[k].get(t)?.mean;if(!num(v))return {error:\"Niepełne pomiary Hz lub temperatur\"};sums[k]+=v}\n  }\n  for(const k of means)sums[k]/=n;\n  return {energy:sums.electric,power:sums.electric/((b-a)/3600000),cop:heatOK&&sums.electric>=0.05?sums.heat/sums.electric:null,hz:sums.hz,margin:sums.two-sums.curve,target:sums.curve,out:sums.out,room:sums.room};\n }\n const m=h.mode, changes=[];let covered=0;\n for(let i=0;i<m.length;i++){\n  const a=Math.max(start,m[i].t),b=Math.min(end,m[i+1]?.t??end);\n  if(b>a&&MODES.includes(m[i].v))covered+=b-a;\n  const x=m[i],old=m[i-1];\n  if(!old||x.t<start||x.t>=end||!MODES.includes(x.v)||!MODES.includes(old.v)||x.v===old.v)continue;\n  const next=m[i+1],baseEnd=Math.floor(x.t/STEP)*STEP,afterStart=Math.ceil(x.t/STEP)*STEP;\n  const base=window(baseEnd-15*MIN,baseEnd,old.v);\n  const post=[15,30,60].map(minutes=>{\n   let w=window(afterStart,afterStart+minutes*MIN,x.v);\n   if(!w.error&&!base.error){\n    if(!clean(baseEnd,afterStart))w={error:\"Zmiana kontekstu podczas przełączenia\"};\n    else if(afterStart>baseEnd&&(!num(sm.ac.get(baseEnd)?.max)||sm.ac.get(baseEnd).max>=200))w={error:\"Airwell w przedziale przełączenia\"};\n    else if(!constant(h.mode,baseEnd,x.t,old.v)||!constant(h.mode,x.t,afterStart,x.v))w={error:\"Kolejna zmiana w przedziale przełączenia\"};\n    else if(Math.abs(w.target-base.target)>0.5||Math.abs(w.out-base.out)>1||Math.abs(w.room-base.room)>0.5)w={error:\"Inna krzywa, pogoda lub temperatura pokoju\"};\n   }\n   if(base.error&&!w.error)w={error:\"Brak porównywalnego okna przed zmianą\"};\n   return {minutes,...w};\n  });\n  const reverse=next&&next.v===old.v&&next.t-x.t<=30*MIN;\n  changes.push({t:x.t,from:old.v,to:x.v,dwell:Math.min(next?.t??end,end)-x.t,open:!next,reversal:!!reverse,reason:reasonAt(h.reason,x.t),base,post});\n }\n const valid=changes.flatMap(c=>c.post.filter(p=>!p.error).map(p=>({c,p})));\n const candidates=valid.filter(({c,p})=>p.minutes===30&&p.margin>=1.5&&p.power>=c.base.power*0.9&&p.hz>0);\n return {start,end,covered,changes,valid:valid.length,valid30:valid.filter(v=>v.p.minutes===30).length,reversals:changes.filter(c=>c.reversal).length,candidates:candidates.length};\n}\n\nfunction selfTest(){\n const start=1700000100000,end=start+120*MIN,h={},s={};\n function put(k,rows){h[IDS[k]]=rows.map(([t,v])=>({lu:(start+t*MIN)/1000,s:v}))}\n function check(v,msg){if(!v)throw Error(\"Test: \"+msg)}\n put(\"mode\",[[-30,\"Turbo bez FLimit\"],[20,\"Turbo z FLimit\"],[100,\"Turbo bez FLimit\"]]);put(\"reason\",[[-30,\"stary powód\"],[20.5,\"nowy powód\"]]);\n for(const [k,v] of [[\"connected\",\"on\"],[\"ch\",\"on\"],[\"dhw\",\"off\"],[\"defrost\",\"off\"]])put(k,[[-30,v]]);\n for(const k of STATS)s[IDS[k]]=Array.from({length:31},(_,i)=>({start:start+(i-7)*STEP,sum:i*(k===\"heat\"?.3:.1),mean:({hz:45,two:33,curve:31,out:0,room:20,ac:5})[k],max:k===\"ac\"?5:undefined}));\n let r=audit(h,s,start,end);check(r.changes.length===2,\"two transitions\");check(r.valid30===1,\"30 minute eligible\");check(r.changes[0].reason.after.v===\"nowy powód\",\"reason after\");check(r.changes[0].post[0].cop>2.99,\"weighted COP\");check(r.changes[1].post[2].error,\"incomplete future\");\n put(\"defrost\",[[-30,\"off\"],[35,\"on\"],[40,\"off\"]]);r=audit(h,s,start,end);check(r.changes[0].post[1].error,\"defrost exclusion\");\n put(\"defrost\",[[-30,\"off\"]]);put(\"mode\",[[-30,\"Turbo bez FLimit\"],[20,\"Turbo z FLimit\"],[40,\"Turbo bez FLimit\"]]);r=audit(h,s,start,end);check(r.reversals===1,\"rapid reversal\");check(r.changes[0].post[1].error,\"next switch exclusion\");\n put(\"mode\",[[-30,\"Turbo bez FLimit\"],[22,\"Turbo z FLimit\"],[100,\"Turbo bez FLimit\"]]);let bin=s[IDS.ac].find(x=>x.start===start+20*MIN);bin.max=1000;r=audit(h,s,start,end);check(r.changes[0].post[0].error,\"AC in transition bin\");\n bin.max=5;delete h[IDS.connected];r=audit(h,s,start,end);check(r.valid===0,\"missing connection\");\n return \"PASS: exact boundary, transition/reversal, reasons, clean 15/30/60 windows, weighted COP, phase and AC exclusions, missing data\";\n}\n\n\nfunction format(x,n=1){return num(x)?x.toLocaleString(\"pl-PL\",{minimumFractionDigits:n,maximumFractionDigits:n}):\"—\"}\nfunction el(tag,txt,parent){const x=document.createElement(tag);if(txt!==null&&txt!==undefined)x.textContent=String(txt);if(parent)parent.append(x);return x}\nclass HaierAdaptiveAudit extends HTMLElement{\n constructor(){super();this.attachShadow({mode:\"open\"});this.hours=24;this.cache=new Map();this.generation=0;this.last=0;this.started=false}\n setConfig(config){this.config=config||{};if(!this.shadowRoot.firstChild)this.build()}\n set hass(hass){this._hass=hass;if(this.isConnected&&this.status&&!this.started)this.refresh()}\n connectedCallback(){if(!this.shadowRoot.firstChild)this.build();if(this._hass&&!this.started)this.refresh();this.timer=setInterval(()=>{if(this._hass&&Date.now()-this.last>=900000)this.refresh()},900000)}\n disconnectedCallback(){clearInterval(this.timer);this.generation++;this.started=false}\n getCardSize(){return 10}\n build(){\n this.shadowRoot.innerHTML='<style>ha-card{padding:16px;box-sizing:border-box}h2{font-size:20px;margin:0 0 12px}.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}button{font:inherit;background:var(--card-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color);border-radius:8px;padding:7px 12px;cursor:pointer}button.active{border-color:var(--primary-color);color:var(--primary-color);font-weight:bold}.status,.note{font-size:12px;color:var(--secondary-text-color);line-height:1.55}.error{color:var(--error-color,#b00020)}.summary{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:12px 0}.metric{border:1px solid var(--divider-color);padding:10px;border-radius:8px}.metric b{display:block;font-size:21px}.metric small{font-size:12px;color:var(--secondary-text-color)}details{border-top:1px solid var(--divider-color);padding:10px 0}summary{cursor:pointer;font-size:13px;font-weight:600;line-height:1.5}.reason{font-size:12px;margin:8px 0;line-height:1.5}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:12px;font-variant-numeric:tabular-nums}th,td{padding:8px 5px;text-align:right;border-bottom:1px solid var(--divider-color);white-space:nowrap}th:first-child,td:first-child{text-align:left}th{color:var(--secondary-text-color)}.invalid{white-space:normal;text-align:left;color:var(--secondary-text-color)}.flag{color:var(--warning-color,#bf7900)}</style><ha-card><h2>Adaptive – audyt przełączeń</h2><div class=\"controls\"><button id=\"day\">24 h</button><button id=\"week\">7 dni</button><button id=\"refresh\">Odśwież</button></div><div class=\"status\"></div><div class=\"body\"></div></ha-card>';\n this.status=this.shadowRoot.querySelector(\".status\");this.body=this.shadowRoot.querySelector(\".body\");\n for(const [id,n] of [[\"day\",24],[\"week\",168]])this.shadowRoot.getElementById(id).onclick=()=>{this.hours=n;this.refresh()};\n this.shadowRoot.getElementById(\"refresh\").onclick=()=>{this.cache.delete(this.hours);this.refresh()};\n }\n async refresh(){\n if(!this.isConnected||!this._hass)return;\n const gen=++this.generation,hours=this.hours;this.started=true;this.last=Date.now();\n for(const [id,n] of [[\"day\",24],[\"week\",168]]){const b=this.shadowRoot.getElementById(id);b.classList.toggle(\"active\",hours===n);b.setAttribute(\"aria-pressed\",String(this.hours===n))}\n const cached=this.cache.get(hours);if(cached&&Date.now()-cached.fetched<600000){this.render(cached.result);return}\n this.status.className=\"status\";this.status.textContent=\"Analiza historii…\";this.body.replaceChildren();\n const end=Math.floor((Date.now()-60000)/STEP)*STEP,start=end-hours*3600000,iso=t=>new Date(t).toISOString();\n try{\n const history=await this._hass.callWS({type:\"history/history_during_period\",start_time:iso(start-30*MIN),end_time:iso(end),entity_ids:HIST.map(k=>IDS[k]),include_start_time_state:true,minimal_response:true,no_attributes:true,significant_changes_only:false});\n if(gen!==this.generation)return;\n const stats=await this._hass.callWS({type:\"recorder/statistics_during_period\",start_time:iso(start-30*MIN-STEP),end_time:iso(end),period:\"5minute\",statistic_ids:STATS.map(k=>IDS[k]),types:[\"sum\",\"mean\",\"max\"]});\n if(gen!==this.generation)return;\n const result=audit(history||{},stats||{},start,end);this.cache.set(hours,{result,fetched:Date.now()});this.render(result);\n }catch(e){if(gen!==this.generation)return;this.status.className=\"status error\";this.status.textContent=\"Nie udało się odczytać danych Recorder. Odśwież po sprawdzeniu uprawnień i historii.\";this.body.replaceChildren()}\n }\n render(r){\n const date=new Intl.DateTimeFormat(\"pl-PL\",{dateStyle:\"short\",timeStyle:\"short\",timeZone:this._hass?.config?.time_zone});\n this.status.className=\"status\";this.status.textContent=date.format(r.start)+\" – \"+date.format(r.end)+\" · historia trybu: \"+format(100*r.covered/(r.end-r.start),0)+\"% pokrycia\";\n this.body.replaceChildren();const overview=el(\"div\",null,this.body);overview.className=\"summary\";\n for(const [title,value] of [[\"Przełączenia\",r.changes.length],[\"Powroty ≤ 30 min\",r.reversals],[\"Porównania 30 min\",r.valid30],[\"Kandydaci do redukcji*\",r.candidates]]){let b=el(\"div\",null,overview);b.className=\"metric\";el(\"b\",value,b);el(\"small\",title,b)}\n const current=this._hass?.states?.[IDS.reason]?.state;\n el(\"p\",\"Bieżący powód: \"+(current||\"brak danych\"),this.body).className=\"reason\";\n el(\"p\",\"Kliknij przełączenie, aby rozwinąć pomiary przed i po zmianie. Powód pochodzi z historii sensora, nie dowodzi, że zmianę wykonał Adaptive; ręczne zmiany mogą wyglądać identycznie.\",this.body).className=\"note\";\n if(!r.changes.length)el(\"p\",\"Brak zapisanych przełączeń w tym okresie.\",this.body);\n const list=r.changes.slice().reverse(),shown=list.slice(0,60);\n for(const c of shown){\n  const detail=el(\"details\",null,this.body),sm=el(\"summary\",date.format(c.t)+\" · \"+c.from+\" → \"+c.to+(c.reversal?\" · powrót ≤30 min\":\"\"),detail);if(c.reversal)sm.className=\"flag\";\n  const reason=el(\"div\",null,detail);reason.className=\"reason\";\n  el(\"div\",c.reason.before?\"Ostatni zapis powodu przed zmianą (\"+date.format(c.reason.before.t)+\"): \"+c.reason.before.v:\"Brak zapisu powodu przed zmianą\",reason);\n  if(c.reason.after)el(\"div\",\"Powód zapisany do 2 min po zmianie (\"+date.format(c.reason.after.t)+\"): \"+c.reason.after.v,reason);\n  el(\"div\",\"Czas nowego trybu: \"+format(c.dwell/MIN,1)+\" min\"+(c.open?\" (do końca danych)\":\"\"),reason);\n  const box=el(\"div\",null,detail);box.className=\"scroll\";const table=el(\"table\",null,box),head=el(\"thead\",null,table),hr=el(\"tr\",null,head);\n  for(const x of [\"Okno\",\"kWh\",\"kW\",\"COP\",\"Hz\",\"TWO−krzywa °C\",\"TAO °C\",\"Poddasze °C\"])el(\"th\",x,hr);\n  const body=el(\"tbody\",null,table);\n  for(const [name,w] of [[\"Przed 15 min\",c.base],...c.post.map(p=>[\"Po \"+p.minutes+\" min\",p])]){\n   let tr=el(\"tr\",null,body);el(\"th\",name,tr);\n   if(w.error){let td=el(\"td\",w.error,tr);td.colSpan=7;td.className=\"invalid\"}\n   else for(const [x,n] of [[w.energy,2],[w.power,2],[w.cop,2],[w.hz,1],[w.margin,1],[w.out,1],[w.room,1]])el(\"td\",format(x,n),tr)\n  }\n }\n if(list.length>shown.length)el(\"p\",\"Wyświetlono ostatnie 60 z \"+list.length+\" przełączeń; liczniki obejmują cały okres.\",this.body);\n el(\"p\",\"* Kandydat do dalszego sprawdzenia, nie zalecenie redukcji: po 30 min średnie TWO ≥ krzywa +1,5°C, pobór ≥90% poprzedniego, sprężarka pracuje. Porównania: pełne 5-min okna CO bez CWU, odszraniania, kolejnych zmian i Airwella ≥200 W. Krzywa ±0,5°C, TAO ±1°C, poddasze ±0,5°C. COP = ciepło netto / prąd z tych samych okien. Okna po zmianie liczone od najbliższej pełnej piątki minut; brakujące dane nie są zerami. Wiatr, słońce i kominek nie są tu skorygowane. Liczniki uczenia pasywnego nie są dostępne w bieżącej telemetrii.\",this.body).className=\"note\";\n }\n}\nif(!customElements.get(\"haier-adaptive-audit\"))customElements.define(\"haier-adaptive-audit\",HaierAdaptiveAudit);\nwindow.customCards=window.customCards||[];\nif(!window.customCards.some(x=>x.type===\"haier-adaptive-audit\"))window.customCards.push({type:\"haier-adaptive-audit\",name:\"Adaptive – audyt przełączeń\",description:\"Historia powodów oraz ocena po 15, 30 i 60 minutach.\"});\n"
NAME = "haier-adaptive-audit-v1.js"
URL = "/local/" + NAME
TYPE = "custom:haier-adaptive-audit"
CARD = {"type": TYPE}
UNITS = {
    "sensor.haier_bilans_prad_suma": "kWh",
    "sensor.haier_bilans_cieplo_netto_suma": "kWh",
    "sensor.haierpi_compressor_fact": "Hz",
    "sensor.haierpi_two": "°C",
    "sensor.haierpi_heating_curve_value": "°C",
    "sensor.haierpi_tao": "°C",
    "sensor.temperature_and_humidity_sensor_5_temperatura": "°C",
    "sensor.zamel_lew_01_electricity_meter_power_active_phase_1": "W",
}
CATEGORIES = [
    "sensor.haierpi_historia_trybow", "sensor.haierpi_adaptive_powod_decyzji",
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
        raise RuntimeError("Brak historii trybów lub powodów decyzji w Recorder")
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
    create_attempted=False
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
            print("Audyt już zainstalowany. Bez zmian.")
            return
        if not args.apply:
            print("DRY RUN OK. Gotowe do dodania karty.")
            return
        folder=root/"lovelace-backups"
        if folder.is_symlink():
            raise RuntimeError("Nieprawidłowy katalog kopii")
        folder.mkdir(mode=0o700,exist_ok=True)
        fd,backup=tempfile.mkstemp(prefix="haier-adaptive-audit-",suffix=".json",dir=folder)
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
            create_attempted=True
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
        print("OK: Pompa ciepła – audyt przełączeń Adaptive, 15/30/60 min, 24 h i 7 dni.")
        print("Kopia:",backup)
        print("Odśwież przeglądarkę. Bez restartu HA.")
    except Exception:
        # Never remove an asset if dashboard save may already have succeeded.
        if not save_attempted and "before" in locals() and not contains(before,TYPE):
            removed=not create_attempted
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

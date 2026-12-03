// Read-only HA Recorder audit, no control actions.
const IDS={"mode":"sensor.haierpi_historia_trybow","reason":"sensor.haierpi_adaptive_powod_decyzji","connected":"binary_sensor.haierpi_connected","ch":"binary_sensor.haierpi_ch_heating_active","dhw":"binary_sensor.haierpi_dhw_heating_active","defrost":"binary_sensor.haierpi_defrost","electric":"sensor.haier_bilans_prad_suma","heat":"sensor.haier_bilans_cieplo_netto_suma","hz":"sensor.haierpi_compressor_fact","two":"sensor.haierpi_two","curve":"sensor.haierpi_heating_curve_value","out":"sensor.haierpi_tao","room":"sensor.temperature_and_humidity_sensor_5_temperatura","ac":"sensor.zamel_lew_01_electricity_meter_power_active_phase_1"};
const MODES=["Eco bez FLimit","Eco z FLimit","Quiet bez FLimit","Quiet z FLimit","Turbo bez FLimit","Turbo z FLimit"],STEP=300000,MIN=60000,HIST=["mode","reason","connected","ch","dhw","defrost"],STATS=["electric","heat","hz","two","curve","out","room","ac"];
function num(x){return typeof x==="number"&&Number.isFinite(x)}

function stamp(x,seconds=false){return num(x)?x*(seconds?1000:1):typeof x==="string"?Date.parse(x):NaN}

function series(history,k){
 const rows=(history[IDS[k]]||[]).map(r=>({t:r.lu!==undefined?stamp(r.lu,true):stamp(r.last_updated??r.last_changed),v:r.s??r.state})).filter(x=>num(x.t)&&typeof x.v==="string").sort((a,b)=>a.t-b.t);
 const out=[];for(const x of rows){const p=out.at(-1);if(p?.t===x.t)out[out.length-1]=x;else if(p?.v!==x.v)out.push(x)}return out;
}

function latest(rows,t){let l=0,r=rows.length;while(l<r){let m=(l+r)>>1;if(rows[m].t<=t)l=m+1;else r=m}return l?rows[l-1]:null}

function constant(rows,a,b,value){return b<=a||(latest(rows,a)?.v===value&&!rows.some(x=>x.t>a&&x.t<b&&x.v!==value))}

function reasonAt(rows,t){const before=latest(rows,t),after=rows.find(x=>x.t>t&&x.t<=t+2*MIN),valid=x=>x&&!["unknown","unavailable",""].includes(x.v);return {before:valid(before)?before:null,after:valid(after)?after:null}}

function audit(history,stats,start,end){
 if(!num(start)||!num(end)||end<=start||end%STEP||end-start>7*86400000)throw Error("Invalid period");
 const h=Object.fromEntries(HIST.map(k=>[k,series(history,k)]));
 const sm=Object.fromEntries(STATS.map(k=>[k,new Map((stats[IDS[k]]||[]).map(r=>[stamp(r.start),r]).filter(([t])=>num(t)))]));
 const phase=[["connected","on"],["ch","on"],["dhw","off"],["defrost","off"]];
 function clean(a,b){return phase.every(([k,v])=>constant(h[k],a,b,v))}
 function window(a,b,mode){
  if(a<start-30*MIN||b>end||b<=a)return {error:"Brak pełnego okna"};
  if(!clean(a,b)||!constant(h.mode,a,b,mode))return {error:"Zmiana trybu, CWU, defrost lub brak telemetrii"};
  const n=(b-a)/STEP, sums={electric:0,heat:0,hz:0,two:0,curve:0,out:0,room:0},means=["hz","two","curve","out","room"];let heatOK=true;
  for(let t=a;t<b;t+=STEP){
   const ac=sm.ac.get(t);
   if(!num(ac?.max)||ac.max>=200)return {error:"Airwell aktywny lub brak pomiaru"};
   const e=sm.electric.get(t)?.sum,p=sm.electric.get(t-STEP)?.sum;
   if(!num(e)||!num(p)||e<p)return {error:"Luka lub reset licznika prądu"};
   sums.electric+=e-p;
   const q=sm.heat.get(t)?.sum,prev=sm.heat.get(t-STEP)?.sum;
   if(!num(q)||!num(prev)||q<prev)heatOK=false;else sums.heat+=q-prev;
   for(const k of means){let v=sm[k].get(t)?.mean;if(!num(v))return {error:"Niepełne pomiary Hz lub temperatur"};sums[k]+=v}
  }
  for(const k of means)sums[k]/=n;
  return {energy:sums.electric,power:sums.electric/((b-a)/3600000),cop:heatOK&&sums.electric>=0.05?sums.heat/sums.electric:null,hz:sums.hz,margin:sums.two-sums.curve,target:sums.curve,out:sums.out,room:sums.room};
 }
 const m=h.mode, changes=[];let covered=0;
 for(let i=0;i<m.length;i++){
  const a=Math.max(start,m[i].t),b=Math.min(end,m[i+1]?.t??end);
  if(b>a&&MODES.includes(m[i].v))covered+=b-a;
  const x=m[i],old=m[i-1];
  if(!old||x.t<start||x.t>=end||!MODES.includes(x.v)||!MODES.includes(old.v)||x.v===old.v)continue;
  const next=m[i+1],baseEnd=Math.floor(x.t/STEP)*STEP,afterStart=Math.ceil(x.t/STEP)*STEP;
  const base=window(baseEnd-15*MIN,baseEnd,old.v);
  const post=[15,30,60].map(minutes=>{
   let w=window(afterStart,afterStart+minutes*MIN,x.v);
   if(!w.error&&!base.error){
    if(!clean(baseEnd,afterStart))w={error:"Zmiana kontekstu podczas przełączenia"};
    else if(afterStart>baseEnd&&(!num(sm.ac.get(baseEnd)?.max)||sm.ac.get(baseEnd).max>=200))w={error:"Airwell w przedziale przełączenia"};
    else if(!constant(h.mode,baseEnd,x.t,old.v)||!constant(h.mode,x.t,afterStart,x.v))w={error:"Kolejna zmiana w przedziale przełączenia"};
    else if(Math.abs(w.target-base.target)>0.5||Math.abs(w.out-base.out)>1||Math.abs(w.room-base.room)>0.5)w={error:"Inna krzywa, pogoda lub temperatura pokoju"};
   }
   if(base.error&&!w.error)w={error:"Brak porównywalnego okna przed zmianą"};
   return {minutes,...w};
  });
  const reverse=next&&next.v===old.v&&next.t-x.t<=30*MIN;
  changes.push({t:x.t,from:old.v,to:x.v,dwell:Math.min(next?.t??end,end)-x.t,open:!next,reversal:!!reverse,reason:reasonAt(h.reason,x.t),base,post});
 }
 const valid=changes.flatMap(c=>c.post.filter(p=>!p.error).map(p=>({c,p})));
 const candidates=valid.filter(({c,p})=>p.minutes===30&&p.margin>=1.5&&p.power>=c.base.power*0.9&&p.hz>0);
 return {start,end,covered,changes,valid:valid.length,valid30:valid.filter(v=>v.p.minutes===30).length,reversals:changes.filter(c=>c.reversal).length,candidates:candidates.length};
}

function selfTest(){
 const start=1700000100000,end=start+120*MIN,h={},s={};
 function put(k,rows){h[IDS[k]]=rows.map(([t,v])=>({lu:(start+t*MIN)/1000,s:v}))}
 function check(v,msg){if(!v)throw Error("Test: "+msg)}
 put("mode",[[-30,"Turbo bez FLimit"],[20,"Turbo z FLimit"],[100,"Turbo bez FLimit"]]);put("reason",[[-30,"stary powód"],[20.5,"nowy powód"]]);
 for(const [k,v] of [["connected","on"],["ch","on"],["dhw","off"],["defrost","off"]])put(k,[[-30,v]]);
 for(const k of STATS)s[IDS[k]]=Array.from({length:31},(_,i)=>({start:start+(i-7)*STEP,sum:i*(k==="heat"?.3:.1),mean:({hz:45,two:33,curve:31,out:0,room:20,ac:5})[k],max:k==="ac"?5:undefined}));
 let r=audit(h,s,start,end);check(r.changes.length===2,"two transitions");check(r.valid30===1,"30 minute eligible");check(r.changes[0].reason.after.v==="nowy powód","reason after");check(r.changes[0].post[0].cop>2.99,"weighted COP");check(r.changes[1].post[2].error,"incomplete future");
 put("defrost",[[-30,"off"],[35,"on"],[40,"off"]]);r=audit(h,s,start,end);check(r.changes[0].post[1].error,"defrost exclusion");
 put("defrost",[[-30,"off"]]);put("mode",[[-30,"Turbo bez FLimit"],[20,"Turbo z FLimit"],[40,"Turbo bez FLimit"]]);r=audit(h,s,start,end);check(r.reversals===1,"rapid reversal");check(r.changes[0].post[1].error,"next switch exclusion");
 put("mode",[[-30,"Turbo bez FLimit"],[22,"Turbo z FLimit"],[100,"Turbo bez FLimit"]]);let bin=s[IDS.ac].find(x=>x.start===start+20*MIN);bin.max=1000;r=audit(h,s,start,end);check(r.changes[0].post[0].error,"AC in transition bin");
 bin.max=5;delete h[IDS.connected];r=audit(h,s,start,end);check(r.valid===0,"missing connection");
 return "PASS: exact boundary, transition/reversal, reasons, clean 15/30/60 windows, weighted COP, phase and AC exclusions, missing data";
}


function format(x,n=1){return num(x)?x.toLocaleString("pl-PL",{minimumFractionDigits:n,maximumFractionDigits:n}):"—"}
function el(tag,txt,parent){const x=document.createElement(tag);if(txt!==null&&txt!==undefined)x.textContent=String(txt);if(parent)parent.append(x);return x}
class HaierAdaptiveAudit extends HTMLElement{
 constructor(){super();this.attachShadow({mode:"open"});this.hours=24;this.cache=new Map();this.generation=0;this.last=0;this.started=false}
 setConfig(config){this.config=config||{};if(!this.shadowRoot.firstChild)this.build()}
 set hass(hass){this._hass=hass;if(this.isConnected&&this.status&&!this.started)this.refresh()}
 connectedCallback(){if(!this.shadowRoot.firstChild)this.build();if(this._hass&&!this.started)this.refresh();this.timer=setInterval(()=>{if(this._hass&&Date.now()-this.last>=900000)this.refresh()},900000)}
 disconnectedCallback(){clearInterval(this.timer);this.generation++;this.started=false}
 getCardSize(){return 10}
 build(){
 this.shadowRoot.innerHTML='<style>ha-card{padding:16px;box-sizing:border-box}h2{font-size:20px;margin:0 0 12px}.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}button{font:inherit;background:var(--card-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color);border-radius:8px;padding:7px 12px;cursor:pointer}button.active{border-color:var(--primary-color);color:var(--primary-color);font-weight:bold}.status,.note{font-size:12px;color:var(--secondary-text-color);line-height:1.55}.error{color:var(--error-color,#b00020)}.summary{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:12px 0}.metric{border:1px solid var(--divider-color);padding:10px;border-radius:8px}.metric b{display:block;font-size:21px}.metric small{font-size:12px;color:var(--secondary-text-color)}details{border-top:1px solid var(--divider-color);padding:10px 0}summary{cursor:pointer;font-size:13px;font-weight:600;line-height:1.5}.reason{font-size:12px;margin:8px 0;line-height:1.5}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:12px;font-variant-numeric:tabular-nums}th,td{padding:8px 5px;text-align:right;border-bottom:1px solid var(--divider-color);white-space:nowrap}th:first-child,td:first-child{text-align:left}th{color:var(--secondary-text-color)}.invalid{white-space:normal;text-align:left;color:var(--secondary-text-color)}.flag{color:var(--warning-color,#bf7900)}</style><ha-card><h2>Adaptive – audyt przełączeń</h2><div class="controls"><button id="day">24 h</button><button id="week">7 dni</button><button id="refresh">Odśwież</button></div><div class="status"></div><div class="body"></div></ha-card>';
 this.status=this.shadowRoot.querySelector(".status");this.body=this.shadowRoot.querySelector(".body");
 for(const [id,n] of [["day",24],["week",168]])this.shadowRoot.getElementById(id).onclick=()=>{this.hours=n;this.refresh()};
 this.shadowRoot.getElementById("refresh").onclick=()=>{this.cache.delete(this.hours);this.refresh()};
 }
 async refresh(){
 if(!this.isConnected||!this._hass)return;
 const gen=++this.generation,hours=this.hours;this.started=true;this.last=Date.now();
 for(const [id,n] of [["day",24],["week",168]]){const b=this.shadowRoot.getElementById(id);b.classList.toggle("active",hours===n);b.setAttribute("aria-pressed",String(this.hours===n))}
 const cached=this.cache.get(hours);if(cached&&Date.now()-cached.fetched<600000){this.render(cached.result);return}
 this.status.className="status";this.status.textContent="Analiza historii…";this.body.replaceChildren();
 const end=Math.floor((Date.now()-60000)/STEP)*STEP,start=end-hours*3600000,iso=t=>new Date(t).toISOString();
 try{
 const history=await this._hass.callWS({type:"history/history_during_period",start_time:iso(start-30*MIN),end_time:iso(end),entity_ids:HIST.map(k=>IDS[k]),include_start_time_state:true,minimal_response:true,no_attributes:true,significant_changes_only:false});
 if(gen!==this.generation)return;
 const stats=await this._hass.callWS({type:"recorder/statistics_during_period",start_time:iso(start-30*MIN-STEP),end_time:iso(end),period:"5minute",statistic_ids:STATS.map(k=>IDS[k]),types:["sum","mean","max"]});
 if(gen!==this.generation)return;
 const result=audit(history||{},stats||{},start,end);this.cache.set(hours,{result,fetched:Date.now()});this.render(result);
 }catch(e){if(gen!==this.generation)return;this.status.className="status error";this.status.textContent="Nie udało się odczytać danych Recorder. Odśwież po sprawdzeniu uprawnień i historii.";this.body.replaceChildren()}
 }
 render(r){
 const date=new Intl.DateTimeFormat("pl-PL",{dateStyle:"short",timeStyle:"short",timeZone:this._hass?.config?.time_zone});
 this.status.className="status";this.status.textContent=date.format(r.start)+" – "+date.format(r.end)+" · historia trybu: "+format(100*r.covered/(r.end-r.start),0)+"% pokrycia";
 this.body.replaceChildren();const overview=el("div",null,this.body);overview.className="summary";
 for(const [title,value] of [["Przełączenia",r.changes.length],["Powroty ≤ 30 min",r.reversals],["Porównania 30 min",r.valid30],["Kandydaci do redukcji*",r.candidates]]){let b=el("div",null,overview);b.className="metric";el("b",value,b);el("small",title,b)}
 const current=this._hass?.states?.[IDS.reason]?.state;
 el("p","Bieżący powód: "+(current||"brak danych"),this.body).className="reason";
 el("p","Kliknij przełączenie, aby rozwinąć pomiary przed i po zmianie. Powód pochodzi z historii sensora, nie dowodzi, że zmianę wykonał Adaptive; ręczne zmiany mogą wyglądać identycznie.",this.body).className="note";
 if(!r.changes.length)el("p","Brak zapisanych przełączeń w tym okresie.",this.body);
 const list=r.changes.slice().reverse(),shown=list.slice(0,60);
 for(const c of shown){
  const detail=el("details",null,this.body),sm=el("summary",date.format(c.t)+" · "+c.from+" → "+c.to+(c.reversal?" · powrót ≤30 min":""),detail);if(c.reversal)sm.className="flag";
  const reason=el("div",null,detail);reason.className="reason";
  el("div",c.reason.before?"Ostatni zapis powodu przed zmianą ("+date.format(c.reason.before.t)+"): "+c.reason.before.v:"Brak zapisu powodu przed zmianą",reason);
  if(c.reason.after)el("div","Powód zapisany do 2 min po zmianie ("+date.format(c.reason.after.t)+"): "+c.reason.after.v,reason);
  el("div","Czas nowego trybu: "+format(c.dwell/MIN,1)+" min"+(c.open?" (do końca danych)":""),reason);
  const box=el("div",null,detail);box.className="scroll";const table=el("table",null,box),head=el("thead",null,table),hr=el("tr",null,head);
  for(const x of ["Okno","kWh","kW","COP","Hz","TWO−krzywa °C","TAO °C","Poddasze °C"])el("th",x,hr);
  const body=el("tbody",null,table);
  for(const [name,w] of [["Przed 15 min",c.base],...c.post.map(p=>["Po "+p.minutes+" min",p])]){
   let tr=el("tr",null,body);el("th",name,tr);
   if(w.error){let td=el("td",w.error,tr);td.colSpan=7;td.className="invalid"}
   else for(const [x,n] of [[w.energy,2],[w.power,2],[w.cop,2],[w.hz,1],[w.margin,1],[w.out,1],[w.room,1]])el("td",format(x,n),tr)
  }
 }
 if(list.length>shown.length)el("p","Wyświetlono ostatnie 60 z "+list.length+" przełączeń; liczniki obejmują cały okres.",this.body);
 el("p","* Kandydat do dalszego sprawdzenia, nie zalecenie redukcji: po 30 min średnie TWO ≥ krzywa +1,5°C, pobór ≥90% poprzedniego, sprężarka pracuje. Porównania: pełne 5-min okna CO bez CWU, odszraniania, kolejnych zmian i Airwella ≥200 W. Krzywa ±0,5°C, TAO ±1°C, poddasze ±0,5°C. COP = ciepło netto / prąd z tych samych okien. Okna po zmianie liczone od najbliższej pełnej piątki minut; brakujące dane nie są zerami. Wiatr, słońce i kominek nie są tu skorygowane. Liczniki uczenia pasywnego nie są dostępne w bieżącej telemetrii.",this.body).className="note";
 }
}
if(!customElements.get("haier-adaptive-audit"))customElements.define("haier-adaptive-audit",HaierAdaptiveAudit);
window.customCards=window.customCards||[];
if(!window.customCards.some(x=>x.type==="haier-adaptive-audit"))window.customCards.push({type:"haier-adaptive-audit",name:"Adaptive – audyt przełączeń",description:"Historia powodów oraz ocena po 15, 30 i 60 minutach."});

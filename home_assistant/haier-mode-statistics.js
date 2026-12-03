// Local HA read-only dashboard. No network except authenticated HA WebSocket.
const IDS={"mode":"select.haierpi_preset","fl":"binary_sensor.haierpi_flimiton","connected":"binary_sensor.haierpi_connected","ch":"binary_sensor.haierpi_ch_heating_active","dhw":"binary_sensor.haierpi_dhw_heating_active","defrost":"binary_sensor.haierpi_defrost","electric":"sensor.haier_bilans_prad_suma","heat":"sensor.haier_bilans_cieplo_netto_suma","hz":"sensor.haierpi_compressor_fact","two":"sensor.haierpi_two","curve":"sensor.haierpi_heating_curve_value","out":"sensor.haierpi_tao","ac":"sensor.zamel_lew_01_electricity_meter_power_active_phase_1"};
const MODES=["Eco bez FLimit","Eco z FLimit","Quiet bez FLimit","Quiet z FLimit","Turbo bez FLimit","Turbo z FLimit"];
const UNKNOWN="Brak danych";
const PHASES=["CO bez Airwella","CO z Airwellem","CO – Airwell mieszany/nieznany","CWU","Defrost","Pozostałe","Brak danych"];
const STEP=300000, AC_W=200;
function validNumber(x){return typeof x==="number"&&Number.isFinite(x)}

function timeMs(x,seconds=false){return validNumber(x)?(seconds?x*1000:x):(typeof x==="string"?Date.parse(x):NaN)}

function events(history,id){return (history[id]||[]).map(r=>({t:r.lu!==undefined?timeMs(r.lu,true):timeMs(r.last_updated??r.last_changed),v:r.s??r.state})).filter(r=>Number.isFinite(r.t)&&typeof r.v==="string").sort((a,b)=>a.t-b.t)}

function statsIndex(stats,id){return new Map((stats[id]||[]).map(r=>[timeMs(r.start),r]).filter(([t])=>Number.isFinite(t)))}

function stateIntervals(history,start,end){
  const keys=["mode","fl","connected","ch","dhw","defrost"];
  const ev=keys.flatMap(k=>events(history,IDS[k]).map(r=>({...r,k}))).sort((a,b)=>a.t-b.t);
  const state={},result=[];let i=0,t=start;
  while(i<ev.length&&ev[i].t<=start){state[ev[i].k]=ev[i].v;i++}
  function snapshot(a,b){
    const p=state.mode, f=state.fl;
    const mode=state.connected==="on"&&["eco","quiet","turbo"].includes(p)&&["on","off"].includes(f)
      ?p[0].toUpperCase()+p.slice(1)+(f==="on"?" z FLimit":" bez FLimit"):UNKNOWN;
    let phase=UNKNOWN;
    if(state.connected==="on"){
      if(state.defrost==="on")phase="Defrost";
      else if(state.defrost==="off"&&state.dhw==="on")phase="CWU";
      else if(state.defrost==="off"&&state.dhw==="off"&&state.ch==="on")phase="CO";
      else if(state.defrost==="off"&&state.dhw==="off"&&state.ch==="off")phase="Pozostałe";
    }
    const last=result[result.length-1];
    if(last&&last.mode===mode&&last.phase===phase&&last.end===a)last.end=b;
    else result.push({start:a,end:b,mode,phase});
  }
  while(i<ev.length&&ev[i].t<end){
    let next=ev[i].t;
    if(next>t)snapshot(t,next);
    while(i<ev.length&&ev[i].t===next){state[ev[i].k]=ev[i].v;i++}
    t=next;
  }
  if(t<end)snapshot(t,end);
  return result;
}

function newRow(){return {ms:0,energy:0,energyMs:0,entries:0,cleanMs:0,copMs:0,copE:0,copQ:0,hzSum:0,hzMs:0,deltaSum:0,deltaMs:0,outSum:0,outMs:0}}

function summarize(history,stats,start,end){
  if(end<=start||start%STEP!==0||end%STEP!==0||end-start>7*86400000)throw Error("Invalid aligned range");
  const intervals=stateIntervals(history,start,end);
  const rows=Object.fromEntries([...MODES,UNKNOWN].map(k=>[k,newRow()]));
  const phases=Object.fromEntries(PHASES.map(k=>[k,newRow()]));
  const sm=Object.fromEntries(["electric","heat","hz","two","curve","out","ac"].map(k=>[k,statsIndex(stats,IDS[k])]));
  let last=UNKNOWN,knownMs=0,transitions=0,energyMs=0,mixedEnergy=0,totalEnergy=0,knownHeatBins=0;
  for(const seg of intervals){
    rows[seg.mode].ms+=seg.end-seg.start;
    if(seg.mode!==UNKNOWN)knownMs+=seg.end-seg.start;
    if(last!==UNKNOWN&&seg.mode!==UNKNOWN&&last!==seg.mode){rows[seg.mode].entries++;transitions++}
    last=seg.mode;
  }
  function delta(k,t){const p=sm[k].get(t-STEP)?.sum,c=sm[k].get(t)?.sum;return validNumber(p)&&validNumber(c)?c-p:null}
  function mean(k,t){const x=sm[k].get(t)?.mean;return validNumber(x)?x:null}
  let idx=0;
  for(let t=start;t<end;t+=STEP){
    let e=delta("electric",t),q=delta("heat",t);
    if(!validNumber(e)||e<0)e=null;
    if(validNumber(q))knownHeatBins++;
    const ac=sm.ac.get(t);
    const acClass=validNumber(ac?.min)&&validNumber(ac?.max)&&ac.max>=ac.min
      ?(ac.max<AC_W?"CO bez Airwella":ac.min>=AC_W?"CO z Airwellem":"CO – Airwell mieszany/nieznany")
      :"CO – Airwell mieszany/nieznany";
    const pieces=[];
    while(idx<intervals.length&&intervals[idx].end<=t)idx++;
    for(let j=idx;j<intervals.length&&intervals[j].start<t+STEP;j++){
      const seg=intervals[j],ms=Math.min(seg.end,t+STEP)-Math.max(seg.start,t);
      if(ms>0)pieces.push({mode:seg.mode,phase:seg.phase==="CO"?acClass:seg.phase,ms});
    }
    const modes=new Set(pieces.map(x=>x.mode));
    if(e!==null){
      energyMs+=STEP;totalEnergy+=e;
      if(modes.size>1)mixedEnergy+=e;
    }
    for(const p of pieces){
      const a=rows[p.mode],b=phases[p.phase];
      b.ms+=p.ms;
      if(e!==null){const share=e*p.ms/STEP;for(const x of [a,b]){x.energy+=share;x.energyMs+=p.ms}}
    }
    // Never mix measurements from two presets, defrost/CWU or AC-assisted CO.
    const pure=pieces.length>0&&pieces.reduce((s,p)=>s+p.ms,0)===STEP
      &&pieces.every(p=>p.mode===pieces[0].mode&&p.phase==="CO bez Airwella")
      &&pieces[0].mode!==UNKNOWN;
    if(!pure)continue;
    const a=rows[pieces[0].mode];a.cleanMs+=STEP;
    if(e!==null&&validNumber(q)&&q>=0){a.copE+=e;a.copQ+=q;a.copMs+=STEP}
    const hz=mean("hz",t),two=mean("two",t),curve=mean("curve",t),out=mean("out",t);
    if(hz!==null){a.hzSum+=hz*STEP;a.hzMs+=STEP}
    if(two!==null&&curve!==null){a.deltaSum+=(two-curve)*STEP;a.deltaMs+=STEP}
    if(out!==null){a.outSum+=out*STEP;a.outMs+=STEP}
  }
  return {start,end,rows,phases,knownMs,energyMs,totalEnergy,mixedEnergy,transitions,knownHeatBins};
}

function selfTest(){
 const s=1700000100000, end=s+4*STEP, h={}, st={};
 function eq(a,b){if(Math.abs(a-b)>1e-8)throw Error("Test failed "+a+" != "+b)}
 function add(k,values){h[IDS[k]]=values.map(([dt,v])=>({lu:(s+dt)/1000,s:v}))}
 add("mode",[[0,"turbo"],[STEP+STEP/2,"quiet"]]);
 add("fl",[[0,"on"],[STEP*3,"off"]]);
 add("connected",[[0,"on"]]);add("ch",[[0,"on"]]);add("dhw",[[0,"off"]]);add("defrost",[[0,"off"],[STEP*2,"on"],[STEP*3,"off"]]);
 for(const k of ["electric","heat"])st[IDS[k]]=[-1,0,1,2,3].map((n)=>({start:s+n*STEP,sum:(n+1)*(k==="electric"?1:3)}));
 for(const k of ["hz","two","curve","out","ac"])st[IDS[k]]=[0,1,2,3].map(n=>({start:s+n*STEP,mean:{hz:45,two:33,curve:31,out:0,ac:5}[k],min:k==="ac"?5:0,max:k==="ac"?5:0}));
 let r=summarize(h,st,s,end);
 eq(r.rows["Turbo z FLimit"].ms,STEP*1.5);eq(r.rows["Turbo z FLimit"].energy,1.5);
 eq(r.rows["Quiet z FLimit"].energy,1.5);eq(r.rows["Quiet bez FLimit"].energy,1);eq(r.totalEnergy,4);
 eq(r.mixedEnergy,1);eq(r.transitions,2);eq(r.rows["Turbo z FLimit"].copQ,3);eq(r.rows["Turbo z FLimit"].cleanMs,STEP);
 eq(r.phases.Defrost.energy,1);eq(r.phases["CO bez Airwella"].energy,3);
 eq(Object.values(r.rows).reduce((a,b)=>a+b.energy,0),r.totalEnergy);
 eq(Object.values(r.phases).reduce((a,b)=>a+b.ms,0),end-s);
 delete h[IDS.fl];r=summarize(h,st,s,end);eq(r.rows[UNKNOWN].ms,end-s);eq(r.knownMs,0);
 add("fl",[[0,"on"]]);st[IDS.electric].splice(2,1);r=summarize(h,st,s,end);eq(r.energyMs,STEP*2);eq(r.totalEnergy,2);
 // AC mixed and missing metadata must not enter the clean comparison.
 st[IDS.ac][0].max=800;r=summarize(h,st,s,end);eq(r.rows["Turbo z FLimit"].cleanMs,0);
 return "PASS: time split, mode transitions, energy conservation, defrost exclusion, missing mode, missing counter bin, mixed AC";
}


function fmt(x,n=1){return validNumber(x)?x.toLocaleString("pl-PL",{minimumFractionDigits:n,maximumFractionDigits:n}):"—"}
function ratio(a,b){return b>0?a/b:null}
function cell(tr,tag,s){const e=document.createElement(tag);e.textContent=String(s);tr.append(e);return e}
class HaierModeStatistics extends HTMLElement {
  constructor(){super();this.attachShadow({mode:"open"});this.hours=24;this.cache=new Map();this.generation=0;this.lastStart=0;}
  setConfig(config){this.config=config||{};if(!this.shadowRoot.firstChild)this.build()}
  set hass(hass){this._hass=hass;if(this.isConnected&&this.status&&!this.started)this.refresh()}
  getCardSize(){return 9}
  connectedCallback(){if(!this.shadowRoot.firstChild)this.build();if(this._hass&&!this.started)this.refresh();this.timer=setInterval(()=>{if(this._hass&&this.isConnected&&Date.now()-this.lastStart>=900000)this.refresh()},900000)}
  disconnectedCallback(){clearInterval(this.timer);this.generation++;this.started=false;this.busy=false}
  build(){
    this.shadowRoot.innerHTML='<style>ha-card{padding:16px;box-sizing:border-box}h2{font-size:20px;margin:0 0 12px}h3{font-size:15px;margin:14px 0 6px}.controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}button{font:inherit;background:var(--card-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color);border-radius:8px;padding:7px 12px;cursor:pointer}button.active{border-color:var(--primary-color);color:var(--primary-color);font-weight:bold}button:disabled{opacity:.5;cursor:default}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}th,td{padding:9px 7px;text-align:right;border-bottom:1px solid var(--divider-color);white-space:nowrap}th:first-child,td:first-child{text-align:left}th{color:var(--secondary-text-color);font-weight:600}small,.note{font-size:12px;color:var(--secondary-text-color);line-height:1.55}.status{margin:8px 0;font-size:13px}.error{color:var(--error-color,#b00020)}</style><ha-card><h2>Haier – skuteczność trybów</h2><div class="controls"><button id="day">24 h</button><button id="week">7 dni</button><button id="refresh">Odśwież</button></div><div class="status"></div><div class="body"></div></ha-card>';
    this.status=this.shadowRoot.querySelector(".status");this.body=this.shadowRoot.querySelector(".body");
    for(const [id,n] of [["day",24],["week",168]])this.shadowRoot.getElementById(id).onclick=()=>{this.hours=n;this.refresh()};
    this.shadowRoot.getElementById("refresh").onclick=()=>{this.cache.delete(this.hours);this.refresh()};
    this.highlight();
  }
  highlight(){for(const [id,n] of [["day",24],["week",168]]){const b=this.shadowRoot.getElementById(id);b.classList.toggle("active",this.hours===n);b.setAttribute("aria-pressed",String(this.hours===n))}}
  async refresh(){
    if(!this._hass||!this.isConnected)return;
    const gen=++this.generation,hours=this.hours;this.started=true;this.lastStart=Date.now();this.highlight();
    const cached=this.cache.get(hours);
    if(cached&&Date.now()-cached.fetched<600000){this.render(cached.result);return}
    this.status.className="status";this.status.textContent="Odczyt historii HA…";this.body.replaceChildren();
    // Complete five-minute bins only; allow recorder a minute to finish its aggregation.
    const end=Math.floor((Date.now()-60000)/STEP)*STEP,start=end-hours*3600000,iso=t=>new Date(t).toISOString();
    try{
      const history=await this._hass.callWS({type:"history/history_during_period",start_time:iso(start),end_time:iso(end),entity_ids:["mode","fl","connected","ch","dhw","defrost"].map(k=>IDS[k]),include_start_time_state:true,minimal_response:true,no_attributes:true,significant_changes_only:false});
      if(gen!==this.generation)return;
      const stats=await this._hass.callWS({type:"recorder/statistics_during_period",start_time:iso(start-STEP),end_time:iso(end),period:"5minute",statistic_ids:["electric","heat","hz","two","curve","out","ac"].map(k=>IDS[k]),types:["sum","mean","min","max"]});
      if(gen!==this.generation)return;
      const result=summarize(history||{},stats||{},start,end);this.cache.set(hours,{result,fetched:Date.now()});this.render(result);
    }catch(error){if(gen!==this.generation)return;this.status.className="status error";this.status.textContent="Nie udało się odczytać historii lub statystyk. Sprawdź Recorder i uprawnienia. Spróbuj Odśwież.";this.body.replaceChildren()}
  }
  render(r){
    const range=r.end-r.start,h=ms=>ms/3600000,table=(headers,rows)=>{const box=document.createElement("div");box.className="scroll";const t=document.createElement("table"),head=document.createElement("thead"),tr=document.createElement("tr");headers.forEach(x=>cell(tr,"th",x));head.append(tr);t.append(head);const tbody=document.createElement("tbody");for(const row of rows){const tr=document.createElement("tr");row.forEach((v,i)=>cell(tr,i===0?"th":"td",v));tbody.append(tr)}t.append(tbody);box.append(t);return box};
    const num=(x,ms,n=1)=>ms>0?fmt(x,n):"—";
    const date=new Intl.DateTimeFormat("pl-PL",{dateStyle:"short",timeStyle:"short",timeZone:this._hass?.config?.time_zone});
    this.status.className="status";this.status.textContent=date.format(r.start)+" – "+date.format(r.end)+" · tryby "+fmt(100*r.knownMs/range,0)+"% pokrycia · energia "+fmt(100*r.energyMs/range,0)+"%";
    const lines=[...MODES,UNKNOWN].map(m=>{const x=r.rows[m],cop=x.copMs>=3*STEP&&x.copE>=0.05?x.copQ/x.copE:null;return [m,fmt(h(x.ms),2),fmt(100*x.ms/range,1),num(x.energy,x.energyMs,2),x.entries,fmt(h(x.cleanMs),2),fmt(cop,2),fmt(ratio(x.hzSum,x.hzMs),1),fmt(ratio(x.deltaSum,x.deltaMs),1),fmt(ratio(x.outSum,x.outMs),1)]});
    const p=document.createElement("p");p.className="note";p.textContent="Energia Haiera: "+num(r.totalEnergy,r.energyMs,2)+" kWh; przełączenia między znanymi trybami: "+r.transitions+". Energia w mieszanych przedziałach: "+num(r.mixedEnergy,r.energyMs,2)+" kWh (podzielona proporcjonalnie do czasu).";
    const h3=document.createElement("h3");h3.textContent="Kontekst pracy";
    const phases=PHASES.map(m=>{const x=r.phases[m];return [m,fmt(h(x.ms),2),num(x.energy,x.energyMs,2)]});
    const note=document.createElement("p");note.className="note";note.textContent="Czas = zapis nastawy (również postój), nie czas pracy sprężarki. Wartości COP, Hz, ΔT i TAO dotyczą pełnych 5-min okien CO bez defrostu, CWU i istotnego poboru Airwella (max < 200 W). COP = suma ciepła netto / suma prądu w tych samych oknach, min. 15 min i 0,05 kWh. Brak lub luka danych nie jest zerem. ΔT = TWO minus krzywa. Nie ma jeszcze korekty na wiatr, słońce ani kominek; porównanie trybów jest opisowe.";
    this.body.replaceChildren(table(["Tryb","Czas h","% okna","kWh*","Wejścia","CO solo h","COP CO","Hz CO","ΔT °C","TAO °C"],lines),p,h3,table(["Stan","Czas h","kWh*"],phases),note);
  }
}
if(!customElements.get("haier-mode-statistics"))customElements.define("haier-mode-statistics",HaierModeStatistics);
window.customCards=window.customCards||[];
if(!window.customCards.some(x=>x.type==="haier-mode-statistics"))window.customCards.push({type:"haier-mode-statistics",name:"Haier – skuteczność trybów",description:"Statystyki 24 h i 7 dni; wyłącznie odczyt."});

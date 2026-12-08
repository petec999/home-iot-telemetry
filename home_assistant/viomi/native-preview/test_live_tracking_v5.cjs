/* Test real reviewed V5 JavaScript against deferred HA recorder responses. */
"use strict";
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict");
const source=fs.readFileSync(process.argv[2],"utf8");
const anchor="  function disconnect(card){";
assert.strictEqual(source.split(anchor).length,2,"Unknown generated live viewer");
const instrumented=source.replace(
  anchor,
  "  globalThis.__viomiV5Tests={restore,update,cancelHistory};\n"+anchor);
class ViomiRoomMap{
  setConfig(){}
  renderRooms(){}
  disconnectedCallback(){}
}
globalThis.ViomiRoomMap=ViomiRoomMap;
vm.runInThisContext(instrumented,{filename:"viomi-v5-generated.js"});
const {restore,update,cancelHistory}=globalThis.__viomiV5Tests;
assert.equal(typeof restore,"function");
assert.equal(typeof update,"function");
assert.equal(typeof cancelHistory,"function");
assert.ok(source.includes('if(card._liveCleaningView!==ui||ui.generation!==generation)return;'));
assert.ok(source.includes('if(geometry&&ui.geometry&&geometry!==ui.geometry){\n      cancelHistory(ui);'));
assert.ok(source.includes('reset.onclick=()=>{\n      cancelHistory(ui);'));

function deferred(){
  let resolve,reject;
  const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});
  return {promise,resolve,reject};
}
const X="sensor.viomi_v8_local_map_position_x";
const Y="sensor.viomi_v8_local_map_position_y";
const now=Date.now();
function rows(x,y,ago){
  const at=new Date(now-ago).toISOString();
  return {[X]:[{state:String(x),last_updated:at}],
          [Y]:[{state:String(y),last_updated:new Date(now-ago+200).toISOString()}]};
}
function fakeUI(){
  const blank=()=>({setAttribute(){},style:{}});
  return {
    generation:0,points:[],lastSample:0,geometry:"",
    lastVacuumState:"cleaning",historyRequested:true,runStartAt:now-60000,
    historyNote:"old",image:{naturalWidth:0,naturalHeight:0},
    ready:false,note:{textContent:""},stats:{textContent:""},
    sourceWarning:{hidden:true,textContent:""},
    path:blank(),dot:blank(),dock:blank(),dockLabel:blank(),
  };
}
async function run(){
  const old=deferred(),fresh=deferred();
  let requests=0;
  const ui=fakeUI();
  const card={
    vac:{state:"cleaning",last_changed:new Date(now-60e3).toISOString(),
         attributes:{cleaning_time:2,battery_level:100,charging:"off"}},
    _hass:{states:{},callWS:()=>{requests++;return requests===1?old.promise:fresh.promise;}},
    _liveCleaningView:ui
  };
  const oldJob=restore(card,ui);
  assert.equal(requests,1);
  // A new run starts while the *previous* history request is pending.
  card.vac.state="docked";
  card.vac.state="cleaning";
  card.vac.last_changed=new Date(now-30000).toISOString();
  ui.lastVacuumState="docked";
  update(card);
  assert.equal(ui.generation,1,"New run must invalidate pending history");
  assert.equal(requests,2,"New run must request its own recorder series");
  assert.equal(ui.points.length,0);

  old.resolve(rows(1,1,7000));
  await oldJob;
  assert.equal(ui.points.length,0,
    "The old run's late history may not repopulate the new trace");
  fresh.resolve(rows(8,9,5000));
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(ui.points.length,1,"Fresh run history should still appear");
  assert.equal(ui.points[0].x,8);
  assert.equal(ui.points[0].y,9);
  assert.equal(ui.generation,1);

  // The user clears the trace WHILE history from the same run is in flight.
  const clearing=fakeUI(),late=deferred();
  const other={
    vac:{state:"cleaning",last_changed:new Date(now-30e3).toISOString(),
         attributes:{cleaning_time:2}},
    _hass:{states:{},callWS:()=>late.promise},
    _liveCleaningView:clearing
  };
  const stale=restore(other,clearing);
  cancelHistory(clearing);
  assert.equal(clearing.generation,1);
  late.resolve(rows(2,3,2000));
  await stale;
  assert.equal(clearing.points.length,0,
    "Manually cleared history must never come back from an old request");

  // Source calibration changes are another cancellation boundary.
  const changed=fakeUI(),lateMap=deferred();
  const c={vac:{state:"returning",attributes:{cleaning_time:3}},
    _hass:{states:{},callWS:()=>lateMap.promise},_liveCleaningView:changed};
  const pending=restore(c,changed);
  cancelHistory(changed); // exact helper called by calibrated-map-change branch
  lateMap.resolve(rows(4,5,1000));
  await pending;
  assert.equal(changed.points.length,0);

  for(const bad of ["vacuum.start","vacuum.return_to_base",
                    "map_restore","callService(","input_text.set_value"]){
    assert.ok(!source.includes(bad),"Unexpected device action: "+bad);
  }
  console.log("PASS: real V5 runtime rejects stale async X/Y after a new run, manual clear or calibration change");
}
run().catch(error=>{console.error(error);process.exitCode=1;});

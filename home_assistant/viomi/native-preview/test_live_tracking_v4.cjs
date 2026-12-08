/* Executable Node regression for exact generated Viomi V4 frontend helpers. */
"use strict";
const fs=require("fs"),vm=require("vm"),assert=require("assert");
const source=fs.readFileSync(process.argv[2],"utf8");
const anchor="  function disconnect(card){";
assert.strictEqual(source.split(anchor).length,2,"Must expose one reviewed helper anchor");
const patched=source.replace(anchor,
  "  globalThis.__v4tests={rasterLag,rasterFresh,activePose,dockedPose,calibrationKey,"+
  "pairedHistory,plausibleStep,stamp,position};\n"+anchor);
class ViomiRoomMap{
  setConfig(){}
  renderRooms(){}
  disconnectedCallback(){}
}
globalThis.ViomiRoomMap=ViomiRoomMap;
vm.runInThisContext(patched,{filename:"viomi-live-v4-reviewed.js"});
const {rasterLag,rasterFresh,activePose,dockedPose,calibrationKey,pairedHistory,
       plausibleStep,stamp,position}=globalThis.__v4tests;
assert.strictEqual(typeof rasterFresh,"function");
assert.strictEqual(typeof activePose,"function");

const now=Date.now(),pad=n=>String(n).padStart(2,"0");
const localStamp=ms=>{
  const d=new Date(ms);
  return d.getFullYear()+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate())+
    "T"+pad(d.getHours())+":"+pad(d.getMinutes())+":"+
    pad(d.getSeconds())+"."+String(d.getMilliseconds()).padStart(3,"0");
};
const cal=[
  {vacuum:{x:0,y:0},map:{x:1000,y:1000}},
  {vacuum:{x:5,y:0},map:{x:1500,y:1000}},
  {vacuum:{x:0,y:5},map:{x:1000,y:500}}
];
const IMAGE="image.salon_mi_robot_vacuum_mop_p_live_map";
const img=(raster,poll,updated=now)=>({
  entity_id:IMAGE,state:localStamp(raster),
  last_updated:new Date(updated).toISOString(),
  attributes:{last_successful_update_timestamp:localStamp(poll),
              calibration_points:cal,rooms:{"a":{x0:1,y0:2}}}
});
const fresh=img(now-7000,now-3000,now-2000);
const stale=img(now-20*60*1000,now-3000,now-2000);
assert.strictEqual(rasterFresh(fresh),true,"Fresh image raster must qualify");
assert.strictEqual(rasterFresh(stale),false,
  "A new poll cannot make an old raster current");
assert.ok(rasterLag(stale)>15*60*1000);
assert.strictEqual(rasterFresh(img(now-2000,now-1000,now-3*60*1000)),false,
  "Stale HA entity update is not a fresh image");
assert.strictEqual(rasterFresh(img(now-3*60*1000,now-3*60*1000)),false,
  "A three-minute-old raster must not qualify");
assert.strictEqual(rasterFresh({...fresh,entity_id:"image.another_device"}),false);
assert.strictEqual(rasterFresh({...fresh,attributes:{}}),false);
assert.strictEqual(rasterFresh({...fresh,state:"unavailable"}),false);

const card=(state,secondsAgo)=>({
  vac:{state,attributes:{
    position_x:0.6,position_y:-0.8,
    position_sampled_at:(now-secondsAgo*1000)/1000}},
});
const current=card("cleaning",9);
const real=activePose(current,fresh);
assert.ok(real&&Math.abs(real.x-0.6)<1e-8,"Cleaning pose should qualify");
assert.ok(activePose(card("returning",11),fresh),"Returning pose should qualify");
assert.strictEqual(activePose(card("docked",4),fresh),null,
  "Still-fresh cached X/Y MUST disappear upon docking");
assert.strictEqual(activePose(card("idle",4),fresh),null);
assert.strictEqual(activePose(card("cleaning",55),fresh),null,
  "Position older than 45s is not current");
assert.strictEqual(activePose(card("cleaning",40),fresh),null,
  "Recent pose must match actual raster timestamp within 30 seconds");
assert.strictEqual(activePose(card("cleaning",4),stale),null,
  "Fresh pose must not be drawn over a stale raster");
assert.strictEqual(position(card("docked",4))!==null,true,
  "Legacy manual dock-anchor source remains separate from live dot");
const priorMotion=card("docked",4);
priorMotion.vac.attributes.charging="on";
priorMotion.vac.last_changed=new Date(now-3000).toISOString();
assert.strictEqual(dockedPose(priorMotion),null,
  "A moving-position sample older than docked state is NOT the dock");
const afterDock=card("docked",1);
afterDock.vac.attributes.charging="on";
afterDock.vac.last_changed=new Date(now-3000).toISOString();
assert.ok(dockedPose(afterDock),
  "A proven post-docking XY sample, if ever available, may locate station");
const noTransition=card("docked",1);
noTransition.vac.attributes.charging="on";
assert.strictEqual(dockedPose(noTransition),null,
  "Do not infer dock without explicit transition timestamp");

assert.ok(Number.isFinite(stamp((now-1000)/1000)));

// Room bounds update in SLAM should not lose path when CALIBRATION is unchanged.
const changedRooms=JSON.parse(JSON.stringify(fresh));
changedRooms.attributes.rooms={"b":{x0:6,y0:4}};
assert.strictEqual(calibrationKey(fresh),calibrationKey(changedRooms));
const changedCal=JSON.parse(JSON.stringify(fresh));
changedCal.attributes.calibration_points[1].map.x+=1;
assert.notStrictEqual(calibrationKey(fresh),calibrationKey(changedCal));

// Real data arrives in separate HA sensor history series: enforce ≤2.5s pairing.
const t=Date.parse("2026-12-08T08:09:10Z");
const h=(state,offset)=>({state:String(state),
                           last_updated:new Date(t+offset).toISOString()});
const x=[h(0,0),h(0.7,15000),h(0.8,30000),h(1.3,45000)];
const y=[h(0,200),h(0.6,15100),h(2.0,37000),h(1.2,46200)];
const points=pairedHistory(x,y,t-2000,t+50000);
assert.strictEqual(points.length,3);
assert.strictEqual(points[1].y,0.6);
assert.strictEqual(pairedHistory([h(1,0)],[h(1,3000)],
                                 t-1000,t+10000).length,0);
assert.strictEqual(plausibleStep({x:0,y:0,t},{x:0.4,y:0,t:t+5000}),true);
assert.strictEqual(plausibleStep({x:0,y:0,t},{x:2,y:0,t:t+1000}),false);
assert.strictEqual(plausibleStep({x:0,y:0,t},{x:0.4,y:0,t:t+30000}),false);

for(const forbidden of ["vacuum.start","callService(","map_restore",
                       "shell_command","input_text.set_value"])
  assert.ok(!source.includes(forbidden),"Forbidden action in V4: "+forbidden);
assert.ok(source.includes('ui.path.setAttribute("d",currentRaster?path.trim():"")'));
assert.ok(source.includes('ui.path.style.display=ui.showTrace&&currentRaster'));
assert.ok(source.includes('const live=activePose(card,map),xy=live&&convert'));
assert.ok(source.includes('previous=null;\n        continue;'),
          "Out-of-bounds point must break the path, not connect across it");
assert.ok(source.includes("const pictureAvailable=map?.entity_id===IMAGE"),
          "Stale source image should remain visible but not qualified live");
console.log("PASS: Viomi V4 timestamp, raster, pose, dock, calibration, session, synchronized path tests");

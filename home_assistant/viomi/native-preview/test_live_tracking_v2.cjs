/* Synthetic tests of the exact JavaScript embedded in the Viomi V2 card. */
"use strict";
const fs=require("fs");
const vm=require("vm");
const assert=require("assert");
const source=fs.readFileSync(process.argv[2],"utf8");
const exported=source.replace(
  "  function disconnect(card){",
  "  globalThis.__viomiLiveV2Tests={pairedHistory,plausibleStep,imageToWorld,mapKey};\n  function disconnect(card){"
);
assert.notStrictEqual(exported,source,"Unable to expose reviewed pure helpers");
class ViomiRoomMap {
  setConfig(){}
  renderRooms(){}
  disconnectedCallback(){}
}
globalThis.ViomiRoomMap=ViomiRoomMap;
vm.runInThisContext(exported,{filename:"viomi-live-v2.js"});
const {pairedHistory,plausibleStep,imageToWorld,mapKey}=globalThis.__viomiLiveV2Tests;
assert.strictEqual(typeof pairedHistory,"function");
const t=Date.parse("2026-12-07T14:48:00Z");
const h=(state,offset)=>({state:String(state),last_updated:new Date(t+offset).toISOString()});
const x=[h(0,0),h(0.7,15000),h(0.8,30000),h(1.3,45000)];
const y=[h(0,200),h(0.6,15100),h(2.0,37000),h(1.2,46200)];
const paired=pairedHistory(x,y,t-2000,t+50000);
assert.strictEqual(paired.length,3,"Asynchronous X/Y events must be rejected");
assert.strictEqual(paired[0].x,0);
assert.strictEqual(paired[1].y,0.6);
assert.strictEqual(paired[2].x,1.3);
assert.strictEqual(paired[2].y,1.2);
assert.strictEqual(pairedHistory([h(1,0)],[h(1,3000)],t-1000,t+10000).length,0);
assert.strictEqual(pairedHistory([h(1,0)],[h(1,200)],t+1000,t+10000).length,0);
assert.strictEqual(plausibleStep(null,{x:1,y:1,t}),false);
assert.strictEqual(plausibleStep({x:0,y:0,t},{x:1,y:1,t:t+4000}),true);
assert.strictEqual(plausibleStep({x:0,y:0,t},{x:6,y:6,t:t+4000}),false);
assert.strictEqual(plausibleStep({x:0,y:0,t},{x:1,y:1,t:t+60000}),false);
const map={attributes:{
  calibration_points:[
    {vacuum:{x:0,y:0},map:{x:1600,y:1596}},
    {vacuum:{x:10,y:0},map:{x:2400,y:1596}},
    {vacuum:{x:0,y:10},map:{x:1600,y:796}}
  ],
  rooms:{
    "10":{number:10,x0:-2,y0:-2,x1:4,y1:4},
    "11":{number:11,x0:4,y0:4,x1:8,y1:8}
  }
}};
assert.ok(mapKey(map).length>20);
const world=imageToWorld(map,1600,1596);
assert.ok(Math.abs(world[0])<1e-8 && Math.abs(world[1])<1e-8);
assert.strictEqual(imageToWorld(map,999999,999999),null);
console.log("PASS: strict X/Y pairing, telemetry spikes, time gaps and dock calibration");

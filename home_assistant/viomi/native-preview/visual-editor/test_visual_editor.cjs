/* Offline security and geometry regression for the Viomi visual-only editor. */
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const E=require("./visual_editor_engine.js");
const HEX="a".repeat(64),HEX2="b".repeat(64);
const id={floor:"parter",map_id:1234,grid_sha256:HEX};
const square=[[100,100],[600,100],[600,600],[100,600]];
let count=0;
function test(name,fn){fn();count++;console.log("PASS",name);}
test("snapshot metadata can never authorize navigation",()=>{
  const d=E.fresh(...Object.values(id));
  assert.equal(d.snapshot_only,true);
  assert.equal(d.navigation_actions_allowed,false);
  assert.throws(()=>E.valid({...d,navigation_actions_allowed:true}));
});
test("visual polygons can be named and vertices corrected",()=>{
  let d=E.add(E.fresh("parter",1234,HEX),square,"Pokój");
  assert.equal(d.regions[0].name,"Pokój");
  d=E.moveVertex(d,"R1",0,2,[590,590]);
  d=E.rename(d,"R1","  Mój   pokój  ");
  assert.equal(d.regions[0].name,"Mój pokój");
  assert.equal(d.regions[0].parts[0][2][0],590);
});
test("reject self intersections and illegal private name markup",()=>{
  assert.throws(()=>E.add(E.fresh("parter",1234,HEX),[[100,100],[600,600],[600,100],[100,600]],"room"));
  assert.throws(()=>E.add(E.fresh("parter",1234,HEX),square,"<script>alert(1)</script>"));
  assert.throws(()=>E.add(E.fresh("parter",1234,HEX),square,"A\u202eB"));
});
test("split a convex region into two areas without losing pixels",()=>{
  let d=E.add(E.fresh("parter",1234,HEX),square,"Salon");
  d=E.split(d,"R1",[350,0],[350,950]);
  assert.equal(d.regions.length,2);
  assert.deepEqual(d.regions.map(r=>r.name),["Salon A","Salon B"]);
  assert.ok(Math.abs(d.regions.reduce((n,r)=>n+Math.abs(E.area(r.parts[0])),0)-250000)<1);
});
test("concave split and outside-line split fail closed",()=>{
  const concave=[[100,100],[500,100],[500,500],[300,300],[100,500]];
  let d=E.add(E.fresh("parter",1234,HEX),concave,"Pokój");
  assert.throws(()=>E.split(d,"R1",[300,0],[300,1000]),/wypukłego/);
  d=E.add(E.fresh("parter",1234,HEX),square,"B");
  assert.throws(()=>E.split(d,"R2",[700,0],[700,1000]));
});
test("merge is a grouped multipolygon, not a made-up convex hull",()=>{
  let d=E.add(E.fresh("parter",1234,HEX),square,"A");
  d=E.add(d,[[650,200],[900,200],[900,500],[650,500]],"B");
  const grouped=E.merge(d,"R1","R2");
  assert.equal(grouped.regions.length,1);
  assert.equal(grouped.regions[0].parts.length,2);
  assert.deepEqual(grouped.regions[0].parts[1],d.regions[1].parts[0]);
});
test("pins K/U are private metadata, bounded and editable",()=>{
  let d=E.labelPin(E.fresh("pietro",1234,HEX),"U1","Korytarz",[250,450]);
  assert.equal(d.pins[0].name,"Korytarz");
  d=E.labelPin(d,"U1","Inna nazwa",[300,400]);
  assert.equal(d.pins.length,1);
  assert.throws(()=>E.labelPin(d,"R1","Zła etykieta",[50,50]));
  assert.equal(E.dropPin(d,"U1").pins.length,0);
});
test("cannot import the other floor or changed grid",()=>{
  const a=JSON.stringify(E.add(E.fresh("parter",1234,HEX),square,"A"));
  assert.throws(()=>E.importText(a,{floor:"pietro",map_id:1234,grid_sha256:HEX}),/mapa|kondygnacja/i);
  assert.throws(()=>E.importText(a,{floor:"parter",map_id:1234,grid_sha256:HEX2}));
  assert.equal(E.importText(a,id).regions.length,1);
  assert.throws(()=>E.importText(a.replace('"navigation_actions_allowed":false','"navigation_actions_allowed":true'),id));
});
test("browser-safe SHA-256 validates private snapshot identity",()=>{
  const text=new Uint8Array([97,98,99]);
  assert.equal(E.sha256(text),"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  assert.throws(()=>E.sha256("abc"));
});
test("reject unknown fields, excessive coordinates and import sizes",()=>{
  const d=E.fresh("parter",1234,HEX);
  assert.throws(()=>E.importText(JSON.stringify({...d,run_command:"start"}),id));
  assert.throws(()=>E.add(d,[[0,0],[2000,0],[2000,2000]],"A"));
  assert.throws(()=>E.importText("x".repeat(120001),id));
});
test("editor UI has no command interfaces or external endpoints",()=>{
  const code=fs.readFileSync(path.join(__dirname,"visual_editor_ui.js"),"utf8");
  // SVG requires the standard W3C XML namespace; it is not a network request.
  const checked=code.replace("http://www.w3.org/2000/svg","");
  for(const word of ["vacuum.start","vacuum.return_to_base","callService(","call_action(",
    "input_text.set_value","set_map(","map_restore","mqtt.publish","shell_command",
    "https://github.com","http://"]){
    assert.ok(!checked.includes(word),"No device/backend write or remote host: "+word);
  }
  assert.ok(code.includes('media_source/resolve_media'));
  assert.ok(code.includes('same-origin'));
  assert.ok(code.includes('localStorage'));
});
async function runtime(){
  const registry={};
  class FakeElement{}
  const origin="http://ha.test";
  const context=vm.createContext({
    HTMLElement:FakeElement,
    customElements:{get:k=>registry[k],define:(k,v)=>registry[k]=v},
    document:{},
    location:{origin},
    URL,Blob,console,
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname,"visual_editor_engine.js"),"utf8"),context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,"visual_editor_ui.js"),"utf8"),context);
  const cls=registry["viomi-visual-editor"];
  assert.equal(typeof cls,"function");
  const v=Object.create(cls.prototype),manifest={
    format:"viomi-saved-map-gallery-v1",snapshot_only:true,
    navigation_actions_allowed:false,robot_current_floor_verified:false,
    floors:{
      parter:{map_id:1234,grid_sha256:HEX,label_count:5,image_sha256:HEX},
      pietro:{map_id:5678,grid_sha256:HEX2,label_count:6,image_sha256:HEX2},
    },
  };
  assert.equal(v.validateManifest(manifest),manifest);
  assert.throws(()=>v.validateManifest({...manifest,navigation_actions_allowed:true}));
  let calls=0;
  v._hass={
    callWS:async()=>({url:"/media/local/viomi-native-preview/saved-map-gallery-v1.json?k=1"}),
    fetchWithAuth:async()=>{calls++;return {ok:true,headers:{get:()=>null},
      blob:async()=>new Blob([JSON.stringify(manifest)],{type:"application/json"})};},
  };
  const raw=await v.readMedia("saved-map-gallery-v1.json","json");
  assert.equal(JSON.parse(raw).floors.parter.map_id,1234);
  assert.equal(calls,1);
  const pngBytes=new Uint8Array([137,80,78,71,13,10,26,10,0,0,0,0]);
  const pngHash=E.sha256(pngBytes);
  v._hass.callWS=async()=>({url:"/media/local/viomi-native-preview/saved-parter-named.png"});
  v._hass.fetchWithAuth=async()=>({ok:true,headers:{get:()=>null},
    blob:async()=>new Blob([pngBytes],{type:"image/png"})});
  await assert.rejects(()=>v.readMedia("saved-parter-named.png","png",HEX));
  const imageURL=await v.readMedia("saved-parter-named.png","png",pngHash);
  assert.ok(imageURL.startsWith("blob:"));
  URL.revokeObjectURL(imageURL);
  await assert.rejects(()=>v.readMedia("other-private.json","json"));
  v._hass.callWS=async()=>({url:"https://bad.example/private-map"});
  await assert.rejects(()=>v.readMedia("saved-map-gallery-v1.json","json"));
  assert.equal(calls,1,"External host refused before fetch");
  console.log("PASS browser runtime only reads authenticated local Media");
}
runtime().then(()=>console.log("TOTAL",count+1,"visual-only editor tests passed")).catch(e=>{console.error(e);process.exitCode=1;});

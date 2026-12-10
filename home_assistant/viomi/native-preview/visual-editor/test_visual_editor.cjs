/* Offline security and geometry regression for the Viomi visual-only editor. */
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const zlib=require("node:zlib");
const E=require("./visual_editor_engine.js");
const HEX="a".repeat(64),HEX2="b".repeat(64);
const id={floor:"parter",image_sha256:HEX};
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
  let d=E.add(E.fresh("parter",HEX),square,"Pokój");
  assert.equal(d.regions[0].name,"Pokój");
  d=E.moveVertex(d,"R1",0,2,[590,590]);
  d=E.rename(d,"R1","  Mój   pokój  ");
  assert.equal(d.regions[0].name,"Mój pokój");
  assert.equal(d.regions[0].parts[0][2][0],590);
});
test("reject self intersections and illegal private name markup",()=>{
  assert.throws(()=>E.add(E.fresh("parter",HEX),[[100,100],[600,600],[600,100],[100,600]],"room"));
  assert.throws(()=>E.add(E.fresh("parter",HEX),square,"<script>alert(1)</script>"));
  assert.throws(()=>E.add(E.fresh("parter",HEX),square,"A\u202eB"));
});
test("split a convex region into two areas without losing pixels",()=>{
  let d=E.add(E.fresh("parter",HEX),square,"Salon");
  d=E.split(d,"R1",[350,0],[350,950]);
  assert.equal(d.regions.length,2);
  assert.deepEqual(d.regions.map(r=>r.name),["Salon A","Salon B"]);
  assert.ok(Math.abs(d.regions.reduce((n,r)=>n+Math.abs(E.area(r.parts[0])),0)-250000)<1);
});
test("concave split and outside-line split fail closed",()=>{
  const concave=[[100,100],[500,100],[500,500],[300,300],[100,500]];
  let d=E.add(E.fresh("parter",HEX),concave,"Pokój");
  assert.throws(()=>E.split(d,"R1",[300,0],[300,1000]),/wypukłego/);
  d=E.add(E.fresh("parter",HEX),square,"B");
  assert.throws(()=>E.split(d,"R2",[700,0],[700,1000]));
});
test("merge is a grouped multipolygon, not a made-up convex hull",()=>{
  let d=E.add(E.fresh("parter",HEX),square,"A");
  d=E.add(d,[[650,200],[900,200],[900,500],[650,500]],"B");
  const grouped=E.merge(d,"R1","R2");
  assert.equal(grouped.regions.length,1);
  assert.equal(grouped.regions[0].parts.length,2);
  assert.deepEqual(grouped.regions[0].parts[1],d.regions[1].parts[0]);
});
test("pins K/U are private metadata, bounded and editable",()=>{
  let d=E.labelPin(E.fresh("pietro",HEX),"U1","Korytarz",[250,450]);
  assert.equal(d.pins[0].name,"Korytarz");
  d=E.labelPin(d,"U1","Inna nazwa",[300,400]);
  assert.equal(d.pins.length,1);
  assert.throws(()=>E.labelPin(d,"R1","Zła etykieta",[50,50]));
  assert.equal(E.dropPin(d,"U1").pins.length,0);
});
test("cannot import edits from the other floor or changed PNG",()=>{
  const a=JSON.stringify(E.add(E.fresh("parter",HEX),square,"A"));
  assert.throws(()=>E.importText(a,{floor:"pietro",image_sha256:HEX}),/obraz|kondygnacja/i);
  assert.throws(()=>E.importText(a,{floor:"parter",image_sha256:HEX2}));
  assert.equal(E.importText(a,id).regions.length,1);
  assert.throws(()=>E.importText(a.replace('"navigation_actions_allowed":false','"navigation_actions_allowed":true'),id));
});
test("browser-safe SHA-256 validates private snapshot identity",()=>{
  const text=new Uint8Array([97,98,99]);
  assert.equal(E.sha256(text),"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  assert.throws(()=>E.sha256("abc"));
});
test("reject unknown fields, excessive coordinates and import sizes",()=>{
  const d=E.fresh("parter",HEX);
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
  assert.ok(code.includes('this._attempted=false;this.load();'));
  assert.ok(code.includes("native-load"));
  assert.ok(code.includes("Native.split("));
  assert.ok(code.includes("Native.verifyPlan("));
  assert.ok(code.includes("ViomiSourceSHA256"));
  assert.ok(!code.includes("vacuum.send_command"));
  assert.ok(!code.includes('readMedia("saved-map-gallery-v1.json"'));
  assert.ok(!code.includes('validateManifest'));
});
async function runtime(){
  const registry={};
  class FakeElement{}
  const context=vm.createContext({
    HTMLElement:FakeElement,
    customElements:{get:k=>registry[k],define:(k,v)=>registry[k]=v},
    document:{},
    Option:class{constructor(text,value){this.text=text;this.value=value;}},
    location:{origin:"http://ha.test"},
    URL,Blob,console,atob
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname,"visual_editor_engine.js"),"utf8"),context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,"native_k_split.js"),"utf8"),context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,"native_plan_media.js"),"utf8"),context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,"dual_split_viewer.js"),"utf8"),context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,"native_workspace.js"),"utf8"),context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,"visual_editor_ui.js"),"utf8"),context);
  const cls=registry["viomi-visual-editor"];
  assert.equal(typeof cls,"function");
  const v=Object.create(cls.prototype);
  const pngBytes=new Uint8Array([137,80,78,71,13,10,26,10,0,0,0,0]);
  const pngHash=E.sha256(pngBytes);
  let wsCalls=0,fetches=0;
  v._hass={
    callWS:async ({media_content_id})=>{
      wsCalls++;
      assert.ok(media_content_id.endsWith("saved-parter-named.png"));
      return {url:"/media/local/viomi-native-preview/saved-parter-named.png"};
    },
    fetchWithAuth:async ()=>{
      fetches++;
      return {ok:true,status:200,headers:{get:()=>null},
        blob:async()=>new Blob([pngBytes],{type:"image/png"})};
    }
  };
  const result=await v.readMedia("saved-parter-named.png");
  assert.equal(result.sha256,pngHash);
  assert.ok(result.url.startsWith("blob:"));
  URL.revokeObjectURL(result.url);
  await assert.rejects(()=>v.readMedia("saved-map-gallery-v1.json"));
  await assert.rejects(()=>v.readMedia("other-private.json"));
  assert.equal(wsCalls,1,"Only allowlisted PNG resolves");
  assert.equal(fetches,1,"Only allowlisted PNG fetched");
  v._hass.callWS=async()=>({url:"https://bad.example/private-map"});
  await assert.rejects(()=>v.readMedia("saved-parter-named.png"));
  assert.equal(fetches,1,"External hosts rejected before fetch");
  v._hass.callWS=async()=>({url:"/media/local/viomi-native-preview/saved-parter-named.png"});
  v._hass.fetchWithAuth=async()=>({ok:false,status:404,headers:{get:()=>null}});
  await assert.rejects(()=>v.readMedia("saved-parter-named.png"),/HTTP 404/);
  console.log("PASS browser runtime loads only authenticated PNG, never unsupported JSON");
  // A failed attempt must not flicker on every incoming HA state update.
  v.isConnected=true;v._ready=false;v._pending=false;v._attempted=true;
  let loadCalls=0;v.load=()=>{loadCalls++;};
  v.hass={};
  assert.equal(loadCalls,0);
  v._attempted=false;v.hass={};
  assert.equal(loadCalls,1);
  console.log("PASS failed loads require an explicit retry, not each HA update");
  const elements={"dual-grid":{hidden:true},"dual-file":{value:""},"dual-status":{textContent:""}};
  let draws=0;
  for(const name of ["dual-native","dual-cloud"]){
    elements[name]={width:1,height:1,getContext:()=>({
      createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4)}),
      putImageData:()=>{draws++;}
    })};
  }
  v.$=key=>elements[key];
  const cells=Uint8Array.from([...Array(8).fill(1),...Array(8).fill(2),...Array(5).fill(3),0,0,0]);
  const image={width:6,height:4,sha256:E.sha256(cells),cells_base64:Buffer.from(cells).toString("base64")};
  const doc={format:"viomi-private-dual-mask-display-v1",preview_only:true,navigation_authorized:false,
    firmware_map_write_authorized:false,source_fingerprints:Array(4).fill(HEX),native:image,cloud:image};
  const json=JSON.stringify(doc);
  await v.importDual({size:json.length,text:async()=>json});
  assert.equal(draws,2);
  assert.equal(elements["dual-grid"].hidden,false);
  assert.equal(fetches,1,"Local import must never fetch data");
  v.clearDual();
  assert.equal(elements["dual-grid"].hidden,true);
  assert.equal(elements["dual-native"].width,1);
  const tampered=JSON.stringify({...doc,navigation_authorized:true});
  await v.importDual({size:tampered.length,text:async()=>tampered});
  assert.equal(elements["dual-grid"].hidden,true);
  assert.equal(draws,2);
  let resolve;
  const slow=new Promise(r=>resolve=r);
  const importPending=v.importDual({size:json.length,text:()=>slow});
  v.clearDual();
  resolve(json);
  await importPending;
  assert.equal(elements["dual-grid"].hidden,true);
  assert.equal(draws,2);
  console.log("PASS private dual-mask import, clear, stale async read and no network");
  // Exercise actual click/line state without calling the HA backend.
  const w=20,h=10,mid=new Uint8Array(w*h);
  for(let y=1;y<9;y++)for(let x=2;x<18;x++)mid[y*w+x]=1;
  const rgba=vm.runInContext("new Uint8ClampedArray("+w*h*4+")",context),rgb=new Uint8Array(w*h*3);
  for(let i=0;i<mid.length;i++){
    const b=mid[i]?2:0;
    rgba.set([mid[i],mid[i],b,255],4*i);rgb.set([mid[i],mid[i],b],3*i);
  }
  const meta={format:"viomi-private-native-workspace-v1",archive_label:"parter",
    archive_sha256:HEX,source_fingerprints:Array(3).fill(HEX2),width:w,height:h,
    room_count:1,pixels_sha256:E.sha256(rgb),preview_only:true,navigation_authorized:false,
    firmware_map_write_authorized:false};
  function chunk(tag,data){
    const header=Buffer.alloc(8),tail=Buffer.alloc(4),body=Buffer.concat([Buffer.from(tag),data]);
    header.writeUInt32BE(data.length);header.write(tag,4);
    let crc=0xffffffff;
    for(const b of body){crc^=b;for(let i=0;i<8;i++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);}
    tail.writeUInt32BE((crc^0xffffffff)>>>0);
    return Buffer.concat([header,data,tail]);
  }
  const header=Buffer.alloc(13);header.writeUInt32BE(w);header.writeUInt32BE(h,4);
  header[8]=8;header[9]=2;
  const scan=Buffer.alloc(h*(1+w*3));
  for(let y=0;y<h;y++)scan.set(rgb.slice(y*w*3,(y+1)*w*3),y*(1+w*3)+1);
  const png=Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),
    chunk("IHDR",header),chunk("tEXt",Buffer.from("ViomiWorkspace\0"+JSON.stringify(meta))),
    chunk("IDAT",zlib.deflateSync(scan)),chunk("IEND",Buffer.alloc(0))]);
  const privatePng=vm.runInContext("Uint8Array.from("+JSON.stringify(Array.from(png))+")",context);
  v._workspace=context.ViomiNativeWorkspace.decodePng(privatePng,"parter",rgba,context.ViomiVisualEngine.sha256);
  elements["workspace-status"]={textContent:""};
  elements["workspace-room"]={value:"1",options:[],replaceChildren(){this.options=[];},append(x){this.options.push(x);}};
  elements["workspace-rename-name"]={value:""};
  elements["workspace-rename-status"]={textContent:""};
  elements["workspace-rename-clear"]={disabled:true};
  elements["workspace-rename-export"]={disabled:true};
  elements["workspace-rename-validate"]={disabled:true};
  elements["workspace-rename-validation"]={textContent:""};
  elements["workspace-rename-mirror"]={checked:false};
  elements["workspace-axis"]={value:"vertical"};
  elements["workspace-controls"]={hidden:false};
  elements["workspace-load"]={disabled:false};
  elements["workspace-canvas"]={width:1,height:1,getContext:()=>({
    createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4)}),putImageData:()=>{}
  })};
  v.selectWorkspaceRoom(1);
  elements["workspace-rename-name"].value="Kuchnia";
  v.previewWorkspaceRename();
  assert.equal(v._workspaceRename.name,"Kuchnia");
  assert.equal(v._workspaceRename.nativeDeltaVerified,false);
  assert.equal(elements["workspace-room"].options[0].text,"Pokój 1 · Kuchnia");
  assert.ok(elements["workspace-rename-status"].textContent.includes("brak zapisu"));
  assert.equal(elements["workspace-rename-clear"].disabled,false);
  assert.equal(elements["workspace-rename-export"].disabled,false);
  assert.equal(elements["workspace-rename-validate"].disabled,false);
  let validatorCalls=0;
  const validReply={format:"viomi-native-rename-service-result-v1",
    hypothetical_native_delta_verified:true,all_non_name_room_fields_preserved:true,
    cleaning_plan_parameters_preserved:true,source_files_unchanged:true,
    exact_plan_name_mirrors_previewed:0,update_exact_plan_name_mirrors:false,
    firmware_map_write_authorized:false,navigation_authorized:false,persistence_verified:false};
  v._hass.callWS=async request=>{
    validatorCalls++;
    assert.equal(request.type,"viomi_native_rename/validate");
    assert.deepEqual(Object.keys(request).sort(),["intent","type"]);
    const d=JSON.parse(request.intent);
    assert.equal(d.requested_name,"Kuchnia");
    assert.equal(d.native_delta_verified,false);
    return validReply;
  };
  await v.validateWorkspaceRename();
  assert.ok(elements["workspace-rename-validation"].textContent.includes("hipotetyczna zmiana nazwy sprawdzona"));
  assert.equal(validatorCalls,1);
  assert.equal(elements["workspace-rename-validate"].disabled,false);
  v._hass.callWS=async()=>({...validReply,firmware_map_write_authorized:true});
  await v.validateWorkspaceRename();
  assert.ok(elements["workspace-rename-validation"].textContent.includes("Nie udało"));
  let finishValidation;
  v._hass.callWS=()=>new Promise(resolve=>{finishValidation=resolve;});
  const pendingValidation=v.validateWorkspaceRename();
  v.clearWorkspaceRename();
  finishValidation(validReply);
  await pendingValidation;
  assert.equal(elements["workspace-rename-validation"].textContent,"Nie sprawdzono zmiany katalogu MRPT.");
  assert.equal(elements["workspace-rename-validate"].disabled,true);
  elements["workspace-rename-name"].value="<b>";
  v.previewWorkspaceRename();
  assert.equal(v._workspaceRename,null);
  assert.equal(elements["workspace-rename-export"].disabled,true);
  assert.equal(elements["workspace-room"].options[0].text,"Pokój 1");
  elements["workspace-rename-name"].value="Salon";
  v.previewWorkspaceRename();
  v.clearWorkspaceRename();
  assert.equal(v._workspaceRename,null);
  assert.equal(elements["workspace-rename-name"].value,"");
  assert.equal(elements["workspace-rename-clear"].disabled,true);
  assert.equal(elements["workspace-rename-export"].disabled,true);
  assert.equal(fetches,1,"Visual rename never fetches or writes");
  v._workspaceCut=true;
  v.workspacePoint([9,0]);v.workspacePoint([11,9]);
  assert.ok(v._workspaceResult);
  assert.equal(v._workspaceResult.stability,1);
  assert.equal(v._workspaceResult.firmwareWriteAuthorized,false);
  assert.equal(fetches,1);
  elements["workspace-rename-name"].value="Próba";
  v.previewWorkspaceRename();
  assert.equal(v._workspaceResult,null,"Rename clears geometric split preview");
  v.clearWorkspace();
  assert.equal(v._workspaceRename,null);
  assert.equal(elements["workspace-rename-name"].value,"");
  assert.equal(v._workspace,null);
  assert.equal(elements["workspace-controls"].hidden,true);
  console.log("PASS native-only workspace click, ephemeral rename, snapped line, preview and clear");
}
runtime().then(()=>console.log("TOTAL",count+4,"visual-only editor tests passed")).catch(e=>{console.error(e);process.exitCode=1;});

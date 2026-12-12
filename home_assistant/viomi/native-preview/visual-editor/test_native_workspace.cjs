/* Cross-check workspace PNG contract and native split geometry in Node. */
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),zlib=require("node:zlib");
const W=require("./native_workspace.js"),E=require("./visual_editor_engine.js");
const w=20,h=10;
const mid=new Uint8Array(w*h);
for(let y=1;y<9;y++)for(let x=2;x<18;x++)mid[y*w+x]=1;
const bg=Uint8Array.from(mid,v=>v?2:0),rgb=new Uint8Array(w*h*3);
for(let i=0;i<mid.length;i++)rgb.set([mid[i],mid[i],bg[i]],i*3);
const meta={format:W.FORMAT,archive_label:"parter",archive_sha256:"a".repeat(64),
  source_fingerprints:Array(3).fill("b".repeat(64)),width:w,height:h,
  room_count:1,pixels_sha256:E.sha256(rgb),preview_only:true,
  navigation_authorized:false,firmware_map_write_authorized:false};
const rgba=new Uint8ClampedArray(w*h*4);
for(let i=0;i<mid.length;i++)rgba.set([rgb[3*i],rgb[3*i+1],rgb[3*i+2],255],4*i);
const work=W.decode(meta,rgba,E.sha256);
const proposal=W.renamePreview(work,1,"Pok\u00f3j dzienny");
assert.equal(proposal.name,"Pok\u00f3j dzienny");
assert.equal(proposal.previewOnly,true);
assert.equal(proposal.nativeDeltaVerified,false);
assert.equal(proposal.liveMapIdentityVerified,false);
assert.equal(proposal.firmwareWriteAuthorized,false);
assert.equal(proposal.navigationAuthorized,false);
assert.ok(W.renameMatches(work,proposal));
assert.equal(W.renameMatches(work,{...proposal}),false);
assert.equal(W.renameMatches(W.decode(meta,rgba,E.sha256),proposal),false);
assert.equal(W.renameMatches(W.decode({...meta,archive_label:"pietro"},rgba,E.sha256),proposal),false);
assert.throws(()=>W.renamePreview({...work},1,"Kuchnia"));
for(const name of [""," a","a ","a\u0000b","a\u202eb","a\u200db","\ud800","<x>","{x}","x".repeat(61)]){
  assert.throws(()=>W.renamePreview(work,1,name),/invalid_name/);
}
for(const room of [0,2,"1",NaN])assert.throws(()=>W.renamePreview(work,room,"Kuchnia"),/room_not_eligible/);
assert.equal(W.renamePreview(work,1,"a".repeat(60)).name.length,60);
assert.equal(W.renamePreview(work,1,"\u{1f600}".repeat(60)).name.length,120);
assert.equal(W.renameMatches(null,null),false);
assert.equal(W.renameMatches(work,null),false);
assert.equal(W.renameMatches(work,undefined),false);
assert.ok(!JSON.stringify(proposal).includes(meta.archive_sha256));
assert.equal(W.renamePreview(work,1,"Kuchnia").selected,1);
assert.throws(()=>W.renameIntent(work,proposal),"Metadata-only fixtures cannot export a request");
const reply={format:"viomi-native-rename-service-result-v1",
  hypothetical_native_delta_verified:true,all_non_name_room_fields_preserved:true,
  cleaning_plan_parameters_preserved:true,source_files_unchanged:true,
  exact_plan_name_mirrors_previewed:0,update_exact_plan_name_mirrors:false,
  firmware_map_write_authorized:false,navigation_authorized:false,persistence_verified:false};
assert.deepEqual(W.validateRenameResult(reply,false),reply);
for(const change of [{format:"wrong"},{hypothetical_native_delta_verified:false},
  {firmware_map_write_authorized:true},{navigation_authorized:true},{persistence_verified:true},
  {exact_plan_name_mirrors_previewed:1},{exact_plan_name_mirrors_previewed:"0"},
  {private_name:"secret"},{source_files_unchanged:false}])
  assert.throws(()=>W.validateRenameResult({...reply,...change},false));
assert.throws(()=>W.validateRenameResult(reply,true));
assert.equal(W.validateRenameResult({...reply,update_exact_plan_name_mirrors:true,
  exact_plan_name_mirrors_previewed:1},true).exact_plan_name_mirrors_previewed,1);
const result=W.split(work,1,[9,0],[9,9]);
assert.equal(result.cells.filter(x=>x===1).length,56);
assert.equal(result.cells.filter(x=>x===2).length,64);
assert.equal(result.cells.filter(x=>x===3).length,8);
assert.equal(result.stability,1);
assert.equal(result.firmwareWriteAuthorized,false);
assert.equal(W.pixels(work,1,result,null).length,w*h*4);
for(const [a,b,reason] of [
  [[9,1],[9,9],"native_endpoint_inside"],
  [[9,0],[10,9],"non_axis_aligned"],
  [[0,0],[0,9],"native_cut_size"],
  [[2,0],[2,9],"native_component_count"]
]){
  assert.throws(()=>W.split(work,1,a,b),new RegExp(reason));
}
const other={...work,mid:work.mid.slice()};
other.mid[9]=2;
assert.throws(()=>W.split(other,1,[9,0],[9,9]),/crosses_other_native_room/);
assert.throws(()=>W.decode({...meta,navigation_authorized:true},rgba,E.sha256));
assert.throws(()=>W.decode({...meta,pixels_sha256:"0".repeat(64)},rgba,E.sha256));
if(process.argv[2]){
  // Python produced this fixture with the actual archive workspace serializer.
  const bytes=new Uint8Array(fs.readFileSync(process.argv[2]));
  const m=W.metadata(bytes,"parter");
  const buffer=Buffer.from(bytes);
  let pos=8,payload;
  while(pos+12<=buffer.length){
    const n=buffer.readUInt32BE(pos),tag=buffer.toString("ascii",pos+4,pos+8);
    if(tag==="IDAT")payload=buffer.subarray(pos+8,pos+8+n);
    pos+=12+n;
  }
  const scan=zlib.inflateSync(payload),p=new Uint8ClampedArray(m.width*m.height*4);
  for(let y=0;y<m.height;y++){
    assert.equal(scan[y*(1+3*m.width)],0);
    for(let x=0;x<m.width;x++){
      const i=y*(1+3*m.width)+1+3*x;
      p.set([scan[i],scan[i+1],scan[i+2],255],(y*m.width+x)*4);
    }
  }
  const decoded=W.decodePng(bytes,"parter",p,E.sha256);
  const draft=W.renamePreview(decoded,1,"Pokój testowy");
  const intent=W.renameIntent(decoded,draft,true);
  assert.equal(intent.format,"viomi-private-native-rename-intent-v1");
  assert.equal(intent.workspace_png_sha256,E.sha256(bytes));
  assert.equal(intent.archive_sha256,m.archive_sha256);
  assert.deepEqual(intent.source_fingerprints,m.source_fingerprints);
  assert.equal(intent.pixels_sha256,m.pixels_sha256);
  assert.equal(intent.room_count,m.room_count);
  assert.equal(intent.room_ordinal,1);
  assert.equal(intent.requested_name,"Pokój testowy");
  assert.equal(intent.native_delta_verified,false);
  assert.equal(intent.firmware_map_write_authorized,false);
  assert.equal(intent.navigation_authorized,false);
  assert.equal(intent.update_exact_plan_name_mirrors,true);
  assert.equal(W.renameIntent(decoded,draft).update_exact_plan_name_mirrors,false);
  assert.throws(()=>W.renameIntent(decoded,{...draft}));
  assert.throws(()=>W.renameIntent(decoded,draft,1));
  assert.throws(()=>W.renameIntent(W.decodePng(bytes,"parter",p,E.sha256),draft));
  if(process.argv[4])fs.writeFileSync(process.argv[4],JSON.stringify(intent));
  const a=W.split(decoded,1,[9,0],[9,9]);
  const expected=JSON.parse(fs.readFileSync(process.argv[3],"utf8"));
  assert.equal(E.sha256(a.cells),expected.preview_sha256);
  assert.equal(a.stability,expected.stability);
  assert.throws(()=>W.metadata(bytes,"pietro"));
  const broken=bytes.slice();broken[30]^=1;assert.throws(()=>W.metadata(broken,"parter"));
}
console.log("PASS native workspace PNG and native-only preview, including Python parity when fixture supplied");

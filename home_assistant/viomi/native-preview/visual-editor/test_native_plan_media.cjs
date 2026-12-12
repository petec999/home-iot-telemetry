/* Synthetic authenticated K11 private-plan PNG transport; no real map. */
"use strict";
const assert=require("node:assert/strict");
const crypto=require("node:crypto");
const zlib=require("node:zlib");
const lib=require("./native_plan_media.js");
const E=require("./visual_editor_engine.js");
const Native=require("./native_k_split.js");
const sha=b=>crypto.createHash("sha256").update(b).digest("hex");
function crc32(data){
 let crc=0xffffffff;
 for(const byte of data){
  crc^=byte;
  for(let i=0;i<8;i++)crc=crc&1?(crc>>>1)^0xedb88320:crc>>>1;
 }
 return(crc^0xffffffff)>>>0;
}
function chunk(type,data){
 const b=Buffer.alloc(12+data.length);
 b.writeUInt32BE(data.length,0);b.write(type,4,"ascii");data.copy(b,8);
 b.writeUInt32BE(crc32(b.subarray(4,8+data.length)),8+data.length);
 return b;
}
const floor="parter",imageSha="a".repeat(64),maskSha="b".repeat(64);
const doc={format:Native.FORMAT,snapshot_only:true,navigation_actions_allowed:false,
 floor,image_sha256:imageSha,mask_sha256:maskSha,source_code:"K11",
 left_code:"K11",right_name:"Kuchnia",a:[30,20],b:[30,55],
 left_cells:200,right_cells:100,original_cells:300};
const js=Buffer.from(JSON.stringify(doc),"utf8");
const fields={
 ViomiFloor:floor,ViomiSourceSHA256:imageSha,ViomiMaskSHA256:maskSha,
 ViomiPlanSHA256:sha(js),ViomiPlanBase64:js.toString("base64url"),
};
function build(meta){
 const hdr=Buffer.from([0,0,0,1,0,0,0,1,8,2,0,0,0]);
 const texts=Object.entries(meta).map(([k,v])=>chunk("tEXt",
   Buffer.from(k+"\0"+v,"ascii")));
 return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),
   chunk("IHDR",hdr),...texts,chunk("IDAT",zlib.deflateSync(Buffer.from([0,0,0,0]))),
   chunk("IEND",Buffer.alloc(0))]);
}
let checks=0;
function test(name,fn){fn();checks++;console.log("PASS",name);}
test("decode private 1x1 PNG with strong identity and Unicode JSON",()=>{
 const carrier=build(fields);
 const decoded=lib.read(carrier);
 assert.deepEqual(decoded.doc,doc);
 assert.equal(sha(decoded.raw),fields.ViomiPlanSHA256);
 assert.equal(decoded.metadata.ViomiSourceSHA256,imageSha);
 assert.equal(decoded.metadata.ViomiMaskSHA256,maskSha);
 const checked=lib.verify(carrier,{floor,imageSha,maskSha,
   Engine:E,Native:{verifyPlan(p,details){
     assert.deepEqual(p,doc);
     assert.equal(details.imageSha,imageSha);
     return {left:200,right:100,total:300};
   }},labels:null,w:50,h:60});
 assert.equal(checked.split.total,300);
 assert.equal(checked.doc.right_name,"Kuchnia");
});
test("reject foreign floor, changed mask, and wrong JSON checksum",()=>{
 const carrier=build(fields), fake={verifyPlan(){return 1;}};
 assert.throws(()=>lib.verify(carrier,{floor:"pietro",imageSha,maskSha,
   Engine:E,Native:fake,labels:null,w:30,h:30}));
 assert.throws(()=>lib.verify(carrier,{floor,imageSha,maskSha:"f".repeat(64),
   Engine:E,Native:fake,labels:null,w:30,h:30}));
 assert.throws(()=>lib.verify(build({...fields,ViomiPlanSHA256:"0".repeat(64)}),
   {floor,imageSha,maskSha,Engine:E,Native:fake,labels:null,w:30,h:30}));
});
test("reject changed pixel bytes and PNG CRC",()=>{
 const corrupted=build(fields);
 const next=Buffer.from(corrupted);next[next.length-17]^=0x40;
 assert.throws(()=>lib.read(next));
 const prefix=Buffer.from(corrupted.subarray(0,corrupted.length-1));
 assert.throws(()=>lib.read(prefix));
});
test("reject duplicate keys, invalid base64 and unsafe dimensions",()=>{
 const duplicate=build({...fields});
 const extra=chunk("tEXt",Buffer.from("ViomiFloor\0parter","ascii"));
 const at=duplicate.indexOf(Buffer.from("IDAT","ascii"))-4;
 const bad=Buffer.concat([duplicate.subarray(0,at),extra,duplicate.subarray(at)]);
 assert.throws(()=>lib.read(bad));
 assert.throws(()=>lib.read(build({...fields,ViomiPlanBase64:"abc@"})));
 const wrong=Buffer.from(build(fields));
 wrong.writeUInt32BE(3,16);
 assert.throws(()=>lib.read(wrong));
});
test("module has no remote control or writable Home Assistant action",()=>{
 const src=require("node:fs").readFileSync(require("node:path").join(__dirname,
   "native_plan_media.js"),"utf8");
 for(const word of ["fetch(","callWS(","callService(","localStorage.setItem",
   "vacuum.start","map_restore","shell_command","mqtt.publish"])
   assert.ok(!src.includes(word),word);
});
console.log("PASS",checks,"private HA plan media tests");

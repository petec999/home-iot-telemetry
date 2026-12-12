/* Synthetic, no HA network, image files, robot state or private geometry. */
"use strict";
const assert=require("node:assert/strict");
const E=require("./native_k_split.js");
const W=104,H=90;
function test(name,fn){fn();console.log("PASS",name);}
function fixture(){
  const raw=new Uint8ClampedArray(W*H*4);
  for(let i=0;i<W*H;i++)raw[i*4+3]=255;
  const set=(x,y,r,g,b)=>{const i=(y*W+x)*4;raw[i]=r;raw[i+1]=g;raw[i+2]=b;};
  // Synthetic non-convex original K11: left living region linked to right kitchen
  // by a horizontal passage, plus kitchen branch toward the top.
  for(let y=31;y<=58;y++)for(let x=10;x<=90;x++)set(x,y,11,1,0);
  for(let y=14;y<=58;y++)for(let x=66;x<=90;x++)set(x,y,11,1,0);
  for(let y=60;y<=78;y++)for(let x=10;x<=30;x++)set(x,y,12,1,0); // K12, untouched
  for(let y=2;y<=9;y++)for(let x=12;x<=25;x++)set(x,y,0,2,1); // U1, untouched
  return raw;
}
test("native RGB distinguishes K11, K12, U1 and legend",()=>{
  const labels=E.decodeLabels(fixture(),W,H);
  assert.equal(E.codeAt(labels,W,H,15,40),"K11");
  assert.equal(E.codeAt(labels,W,H,80,20),"K11");
  assert.equal(E.codeAt(labels,W,H,20,65),"K12");
  assert.equal(E.codeAt(labels,W,H,15,5),"U1");
  assert.equal(E.codeAt(labels,W,H,100,80),null);
  const x=E.maskFor(labels,W,H,"K11");
  assert.equal(x[65*W+20],0,"Adjacent K12 must never be split");
});
test("nonconvex K11 splits by near-vertical doorline into exactly two native pixel regions",()=>{
  const labels=E.decodeLabels(fixture(),W,H);
  const mask=E.maskFor(labels,W,H,"K11");
  const a=[62,31],b=[62,58];
  const result=E.split(mask,W,H,a,b);
  assert.ok(result.left>200&&result.right>200);
  assert.equal(result.left+result.right,result.total);
  assert.equal(result.owner[42*W+30],1,"Old left side is K11");
  assert.equal(result.owner[19*W+80],2,"Upper kitchen branch is new right side");
  assert.equal(result.owner[65*W+20],0,"K12 is unchanged");
  assert.equal(result.owner[6*W+15],0,"U1 is unchanged");
  assert.equal(result.cut>10,true);
  const args={floor:"parter",imageSha:"a".repeat(64),maskSha:"b".repeat(64),
              code:"K11",rightName:"Kuchnia",a,b,result,w:W,h:H};
  const plan=E.plan(args);
  assert.equal(plan.right_name,"Kuchnia");
  assert.equal(plan.left_code,"K11");
  assert.equal(plan.navigation_actions_allowed,false);
  assert.equal(E.verifyPlan(plan,{floor:"parter",imageSha:args.imageSha,
    maskSha:args.maskSha,labels,w:W,h:H}).total,result.total);
  assert.throws(()=>E.verifyPlan(plan,{floor:"pietro",imageSha:args.imageSha,
    maskSha:args.maskSha,labels,w:W,h:H}));
  assert.throws(()=>E.verifyPlan({...plan,mask_sha256:"c".repeat(64)},
    {floor:"parter",imageSha:args.imageSha,maskSha:args.maskSha,labels,w:W,h:H}));
  assert.throws(()=>E.verifyPlan({...plan,navigation_actions_allowed:true},
    {floor:"parter",imageSha:args.imageSha,maskSha:args.maskSha,labels,w:W,h:H}));
  assert.throws(()=>E.verifyPlan({...plan,left_cells:42},
    {floor:"parter",imageSha:args.imageSha,maskSha:args.maskSha,labels,w:W,h:H}));
});
test("refuses a short cut, distant segment, and horizontal unqualified cut",()=>{
  const labels=E.decodeLabels(fixture(),W,H),mask=E.maskFor(labels,W,H,"K11");
  for(const [a,b] of [
    [[62,34],[62,47]],  // does not touch boundary
    [[95,25],[95,75]],  // outside source
    [[35,40],[86,42]]   // horizontal, not the approved direction
  ])assert.throws(()=>E.split(mask,W,H,a,b));
});
test("rejects malformed, blended or transparent native label PNG",()=>{
  const raw=fixture();
  raw[0]=5;raw[1]=5;raw[2]=5;
  assert.throws(()=>E.decodeLabels(raw,W,H));
  const clear=fixture();clear[3]=0;
  assert.throws(()=>E.decodeLabels(clear,W,H));
  const labels=E.decodeLabels(fixture(),W,H);
  assert.throws(()=>E.maskFor(labels,W,H,"K256"));
  assert.throws(()=>E.maskFor(labels,W,H,"../K11"));
});
test("rejects unsafe and cross-snapshot metadata",()=>{
  const labels=E.decodeLabels(fixture(),W,H);
  const result=E.split(E.maskFor(labels,W,H,"K11"),W,H,[62,31],[62,58]);
  const args={floor:"parter",imageSha:"a".repeat(64),maskSha:"b".repeat(64),
    code:"K11",rightName:"Kuchnia",a:[62,31],b:[62,58],result,w:W,h:H};
  assert.throws(()=>E.plan({...args,rightName:"<script>alert(1)</script>"}));
  assert.throws(()=>E.plan({...args,imageSha:"bad"}));
  assert.throws(()=>E.plan({...args,floor:"robot"}));
  assert.throws(()=>E.plan({...args,code:"U1"}));
});
test("no command or network API in pure segmentation module",()=>{
  const source=require("node:fs").readFileSync(require("node:path").join(__dirname,
    "native_k_split.js"),"utf8");
  for(const token of ["fetch(","callWS(","callService(","vacuum.start",
    "map_restore","shell_command","mqtt.publish","localStorage.setItem("]){
    assert.ok(!source.includes(token),token);
  }
});
console.log("PASS native K/U cut logic regression suite");

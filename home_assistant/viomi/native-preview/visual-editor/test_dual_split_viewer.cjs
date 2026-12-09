/* The display bundle can only be viewed; all authority flags remain false. */
"use strict";
const assert=require("node:assert/strict");
const D=require("./dual_split_viewer.js");
const E=require("./visual_editor_engine.js");
const cells=Uint8Array.from([...Array(8).fill(1),...Array(8).fill(2),...Array(5).fill(3),0,0,0]);
const image={width:6,height:4,sha256:E.sha256(cells),cells_base64:Buffer.from(cells).toString("base64")};
const fixture={format:D.FORMAT,preview_only:true,navigation_authorized:false,
  firmware_map_write_authorized:false,source_fingerprints:Array(4).fill("a".repeat(64)),
  native:image,cloud:{...image}};
const good=D.parse(JSON.stringify(fixture),E.sha256);
assert.deepEqual(good.native.counts,[3,8,8,5]);
assert.equal(D.pixels(good.native).length,96);
for(const value of [
  {...fixture,navigation_authorized:true},
  {...fixture,firmware_map_write_authorized:true},
  {...fixture,room_id:123},
  {...fixture,native:{...image,width:1000000}},
  {...fixture,native:{...image,sha256:"0".repeat(64)}},
  {...fixture,cloud:{...image,cells_base64:Buffer.alloc(24,7).toString("base64")}},
  {...fixture,source_fingerprints:[]}
]){
  assert.throws(()=>D.parse(JSON.stringify(value),E.sha256));
}
assert.throws(()=>D.parse("x".repeat(D.MAX_FILE+1),E.sha256));
console.log("PASS: bounded private display masks, checksum, corrupt data and authority refusal");

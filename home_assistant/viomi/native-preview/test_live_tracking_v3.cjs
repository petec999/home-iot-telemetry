/* Test exact live Viomi V3 JS time interpretation, without HA or device. */
"use strict";
const fs=require("fs"),vm=require("vm"),assert=require("assert");
const source=fs.readFileSync(process.argv[2],"utf8");
const exported=source.replace(
 "  function disconnect(card){",
 "  globalThis.__v3tests={naiveImageStamp,rasterLag};\n  function disconnect(card){");
assert.notStrictEqual(exported,source,"Could not expose reviewed helper");
class ViomiRoomMap{
 setConfig(){}
 renderRooms(){}
 disconnectedCallback(){}
}
globalThis.ViomiRoomMap=ViomiRoomMap;
vm.runInThisContext(exported,{filename:"viomi-live-v3.js"});
const {naiveImageStamp,rasterLag}=globalThis.__v3tests;
assert.ok(typeof naiveImageStamp==="function");
assert.ok(typeof rasterLag==="function");
const stale={
 state:"2026-12-07T15:40:57.388930",
 attributes:{last_successful_update_timestamp:"2026-12-07 16:02:27.432428"}
};
assert.ok(rasterLag(stale)>20*60000,"Repeated polling does not prove a new raster image");
assert.ok(rasterLag(stale)<23*60000);
const fresh={
 state:"2026-12-07T16:02:21.388930",
 attributes:{last_successful_update_timestamp:"2026-12-07 16:02:27.432428"}
};
assert.ok(rasterLag(fresh)>=0 && rasterLag(fresh)<10000);
assert.ok(Number.isNaN(rasterLag({state:"unavailable",attributes:stale.attributes})));
assert.ok(Number.isNaN(rasterLag({state:stale.state,attributes:{}})));
assert.ok(Number.isNaN(naiveImageStamp("2026-12-07T15:99:57")));
assert.ok(Number.isNaN(naiveImageStamp("../15:00")));
assert.ok(!source.includes("callService("));
assert.ok(source.includes('card.vac?.state==="docked"') &&
          source.includes('card.vac?.attributes?.charging==="on"'));
assert.ok(source.includes("Fioletowy punkt to ręcznie wskazana ładowarka"));
console.log("PASS: Viomi V3 warns on stale raster despite fresh HA polling and docked state");

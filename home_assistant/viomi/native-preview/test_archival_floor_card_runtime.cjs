"use strict";
/* Synthetic DOM tests for appended Viomi archival panel. No real HA or robot. */
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const path=require("node:path");

const src=fs.readFileSync(process.argv[2]||path.join(__dirname,"archival-floor-advisory-ui.js"),"utf8");
const NOW=1796666000;
class FakeElement {
  constructor(tag){
    this.tag=tag;this.textContent="";this.isConnected=false;
    this.children=[];this.attrs={};this.removed=false;
    this.classList={toggle(){}};
  }
  append(...els){this.children.push(...els);}
  setAttribute(k,v){this.attrs[k]=v;}
  after(el){el.isConnected=true;}
  remove(){this.isConnected=false;this.removed=true;}
}
class FakeDocument{
  constructor(){this.created=[];}
  createElement(tag){const e=new FakeElement(tag);this.created.push(e);return e;}
}
class Card {
  constructor(){
    this.ownerDocument=new FakeDocument();
    this.cfg={entity:"vacuum.viomi_v8_local"};
    this.shadowRoot={};
    this.isConnected=true;
    this._nativePreview={box:new FakeElement("map")};
    this._nativePreview.box.isConnected=true;
    this._savedFloorGallery={root:new FakeElement("gallery")};
    this._savedFloorGallery.root.isConnected=true;
    this._hass={states:{},callService(){throw Error("NO_DEVICE_ACTION_ALLOWED")},
                callWS(){throw Error("NO_WEBSOCKET_ACTION_ALLOWED")}};
  }
  renderRooms(){return "old-render-result";}
  disconnectedCallback(){this.isConnected=false;}
  setConfig(config){this.cfg=config;}
}
const fakeDate=class extends Date {
  static now(){return NOW*1000;}
};
const ctx={ViomiRoomMap:Card,Date:fakeDate,console,
          setTimeout(callback,delay){return 9;},
          clearTimeout(x){},
          Intl};
vm.createContext(ctx);
vm.runInContext(src,ctx,{filename:"archival-floor-advisory-suffix.js"});
function message(){
 return {
  format:"viomi-floor-archive-observation-v1",
  type:"ARCHIVE_OBSERVATION_ONLY",outcome:"completed",
  observed_at_epoch:NOW-10,verified_archive_count:2,
  two_consistent_ssh_reads:true,private_raw_data_in_output:false,
  robot_commands:0,robot_file_writes:0,ha_config_writes:0,
  physical_floor_confirmed:false,active_floor_confirmation:false,
  navigation_authorized:false,restore_authorized:false,
  room_cleaning_authorized:false,archive_content_candidate:"parter",
  archived_floor_comparisons:[
   {floor:"parter",same_map_id:true,same_map_catalogue:true,
    same_static_scheme_grid:true,stable_scheme_sections_qualified:true,
    archive_content_candidate:true},
   {floor:"pietro",same_map_id:false,same_map_catalogue:false,
    same_static_scheme_grid:false,stable_scheme_sections_qualified:false,
    archive_content_candidate:false},
  ],
  live_checkpoint:{scheme_vs_finished_changed_cells:9965,
    scheme_vs_finished_same_cells:false,unfinished_pair_state:"complete_pair",
    checkpoint_qualified_for_navigation:false},
 };
}
const card=new Card();
card._hass.states={
 "sensor.viomi_archiwalny_kandydat_mapy":{state:"obserwacja",attributes:message()},
 "input_text.viomi_floor_status":{state:JSON.stringify({a:"",r:1,b:0,p:0,t:NOW})},
 "vacuum.viomi_v8_local":{state:"docked"},
};
assert.equal(card.renderRooms(),"old-render-result");
assert(card._archiveFloorAdvisory);
const ui=card._archiveFloorAdvisory;
assert.equal(ui.title.textContent,"Archiwalny kandydat: parter");
assert.match(ui.note.textContent,/9[^\d]*965/);
assert.match(ui.meta.textContent,/Sprzątanie pokoi i stref pozostaje zablokowane/);
assert(!card.ownerDocument.created.some(e=>e.tag==="button"));
console.log("PASS: verified archive candidate renders as text only");

// A stale or disappeared sensor cannot keep an apparent current floor.
card._hass.states["sensor.viomi_archiwalny_kandydat_mapy"].state="unavailable";
card.renderRooms();
assert.equal(ui.title.textContent,"Mapa niezatwierdzona");
console.log("PASS: unavailable MQTT status is not a floor");

// Even with a valid observation, Floor Control review must stay in place.
card._hass.states["sensor.viomi_archiwalny_kandydat_mapy"].state="obserwacja";
card._hass.states["input_text.viomi_floor_status"].state=JSON.stringify(
  {a:"parter",r:0,b:0,p:0,t:NOW});
card.renderRooms();
assert.equal(ui.title.textContent,"Mapa niezatwierdzona");
console.log("PASS: live floor state cannot be overwritten by observation");

// Losing docked status immediately invalidates candidate view.
card._hass.states["input_text.viomi_floor_status"].state=JSON.stringify(
  {a:"",r:1,b:0,p:0,t:NOW});
card._hass.states["vacuum.viomi_v8_local"].state="idle";
card.renderRooms();
assert.equal(ui.title.textContent,"Mapa niezatwierdzona");
console.log("PASS: idle robot cannot display current docked observation");

// Reconnection/config teardown safely drops advisory panel.
card._hass.states["vacuum.viomi_v8_local"].state="docked";
card.setConfig({entity:"vacuum.another_robot"});
assert.equal(card._archiveFloorAdvisory,null);
assert(ui.root.removed);
console.log("PASS: safe teardown; no device actions or original controls changed");

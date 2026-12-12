"use strict";
const assert = require("node:assert/strict");
const {format, MAX_AGE_SECONDS} = require("./archival-floor-advisory-ui.js");

const NOW = 1796666000;
function fixture() {
  return {
    outcome:"completed",
    format:"viomi-floor-archive-observation-v1",
    type:"ARCHIVE_OBSERVATION_ONLY",
    observed_at_epoch:NOW-10,
    verified_archive_count:2,
    two_consistent_ssh_reads:true,
    private_raw_data_in_output:false,
    robot_commands:0,
    robot_file_writes:0,
    ha_config_writes:0,
    physical_floor_confirmed:false,
    active_floor_confirmation:false,
    navigation_authorized:false,
    restore_authorized:false,
    room_cleaning_authorized:false,
    archive_content_candidate:"parter",
    archived_floor_comparisons:[
      {floor:"parter",same_map_id:true,same_map_catalogue:true,
       same_static_scheme_grid:true,stable_scheme_sections_qualified:true,
       archive_content_candidate:true},
      {floor:"pietro",same_map_id:false,same_map_catalogue:false,
       same_static_scheme_grid:false,stable_scheme_sections_qualified:false,
       archive_content_candidate:false},
    ],
    live_checkpoint:{
      scheme_vs_finished_changed_cells:9965,
      scheme_vs_finished_same_cells:false,
      unfinished_pair_state:"complete_pair",
      checkpoint_qualified_for_navigation:false,
    },
  };
}

function mustBeInert(v) {
  assert.equal(v.canNavigate,false);
  assert.equal(v.canRestore,false);
  assert.equal(v.canCleanRooms,false);
  assert.equal(v.activeFloor,null);
  assert.equal(v.activeFloorConfirmed,false);
  assert.equal(v.physicalFloorConfirmed,false);
  assert(!Object.prototype.hasOwnProperty.call(v,"runCommand"));
}
function refused(item) {
  const view=format(item,NOW);
  assert.equal(view.kind,"unavailable",JSON.stringify(view));
  assert.equal(view.activeFloor,null);
  mustBeInert(view);
  return view;
}
function test(label,fn){fn();process.stdout.write("PASS: "+label+"\n");}

test("unambiguous parter reported only as archival candidate",()=>{
  const result=format(fixture(),NOW);
  assert.equal(result.kind,"candidate");
  assert.equal(result.archivalCandidate,"parter");
  assert.equal(result.title,"Archiwalny kandydat: parter");
  assert.match(result.detail,/9[^\d]*965/);
  mustBeInert(result);
});
test("upper candidate still cannot authorize navigation",()=>{
  const data=fixture();
  data.archive_content_candidate="pietro";
  // A real upper-floor observation must also rule out every static anchor
  // of the other archive, not just flip the final candidate boolean.
  data.archived_floor_comparisons[0]={
    floor:"parter",same_map_id:false,same_map_catalogue:false,
    same_static_scheme_grid:false,stable_scheme_sections_qualified:false,
    archive_content_candidate:false,
  };
  data.archived_floor_comparisons[1]={
    floor:"pietro",same_map_id:true,same_map_catalogue:true,
    same_static_scheme_grid:true,stable_scheme_sections_qualified:true,
    archive_content_candidate:true,
  };
  const report=format(data,NOW);
  assert.equal(report.kind,"candidate");
  assert.equal(report.archivalCandidate,"pietro");
  assert.match(report.title,/piętro/);
  mustBeInert(report);
});
test("stale or future-dated observations are refused",()=>{
  const past=fixture();past.observed_at_epoch=NOW-MAX_AGE_SECONDS-1;
  refused(past);
  const future=fixture();future.observed_at_epoch=NOW+1;
  refused(future);
  const missing=fixture();delete missing.observed_at_epoch;
  refused(missing);
});
test("malformed and unsupported reports refuse",()=>{
  for (const bad of [null,undefined,[],{},'{"foo":"bar"}']) {
    refused(bad);
  }
  const invalid=fixture();invalid.format="viomi-floor-archive-observation-v7";
  refused(invalid);
});
test("action flags cannot be enabled by untrusted report",()=>{
  for (const [field,value] of [
    ["navigation_authorized",true],["restore_authorized",true],
    ["room_cleaning_authorized",true],["active_floor_confirmation",true],
    ["physical_floor_confirmed",true],
    ["robot_commands",1],["robot_file_writes",1],["ha_config_writes",1],
    ["private_raw_data_in_output",true],
  ]) {
    const d=fixture();d[field]=value;
    refused(d);
  }
});
test("missing, duplicate or contradictory comparisons refuse",()=>{
  const absent=fixture();absent.archived_floor_comparisons.pop();refused(absent);
  const duplicated=fixture();duplicated.archived_floor_comparisons[1].floor="parter";refused(duplicated);
  const two=fixture();two.archived_floor_comparisons[1].archive_content_candidate=true;refused(two);
  const missingProof=fixture();missingProof.archived_floor_comparisons[0].same_static_scheme_grid=false;refused(missingProof);
  const missingRoom=fixture();missingRoom.archived_floor_comparisons[0].stable_scheme_sections_qualified=false;refused(missingRoom);
  const covertDual=fixture();
  covertDual.archived_floor_comparisons[1].same_map_id=true;
  covertDual.archived_floor_comparisons[1].same_map_catalogue=true;
  covertDual.archived_floor_comparisons[1].same_static_scheme_grid=true;
  covertDual.archived_floor_comparisons[1].stable_scheme_sections_qualified=true;
  // Even an inconsistent provider flag cannot hide a dual-floor identity.
  refused(covertDual);
});
test("invalid checkpoint data refuse",()=>{
  for(const [key,value] of [
    ["checkpoint_qualified_for_navigation",true],
    ["unfinished_pair_state","partial_pair"],
    ["scheme_vs_finished_changed_cells",-1],
    ["scheme_vs_finished_changed_cells","9665"],
    ["scheme_vs_finished_changed_cells",NaN],
  ]) {
    const d=fixture();d.live_checkpoint[key]=value;refused(d);
  }
});
test("no user-supplied injection appears in text",()=>{
  const d=fixture();d.archive_content_candidate="<script>alert('leak')</script>";
  const out=refused(d);
  assert(!JSON.stringify(out).includes("<script>"));
  const weird=fixture();weird.archived_floor_comparisons[0].floor="<script>";
  const out2=refused(weird);assert(!JSON.stringify(out2).includes("<script>"));
});
test("even perfect grid equality does not authorize actions",()=>{
  const d=fixture();d.live_checkpoint.scheme_vs_finished_changed_cells=0;
  d.live_checkpoint.scheme_vs_finished_same_cells=true;
  const out=format(d,NOW);
  assert.equal(out.kind,"candidate");
  mustBeInert(out);
  assert.match(out.detail,/nie jest zgodą na jazdę/);
});
console.log("PASS: archive UI formatting never grants device actions");

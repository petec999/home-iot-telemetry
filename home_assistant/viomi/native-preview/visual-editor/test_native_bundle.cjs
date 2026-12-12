/* Prevent a stale Lovelace bundle from silently dropping K11 split UI. */
"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const dir=__dirname;
const sources=["visual_editor_engine.js","native_k_split.js","native_plan_media.js","dual_split_viewer.js","native_workspace.js","visual_editor_ui.js"];
const expected=sources.map(n=>fs.readFileSync(path.join(dir,n),"utf8")).join("\n\n");
const actual=fs.readFileSync(path.join(dir,"viomi_visual_editor.js"),"utf8");
assert.equal(actual,expected,"Standalone editor asset must exactly equal the reviewed source components");
assert.equal(actual.includes("ViomiNativeSplit"),true);
assert.equal(actual.includes("Wczytaj oryginalne K/U"),true);
assert.equal(actual.includes("native-mask-"),true);
assert.equal(actual.includes("Native.split("),true);
assert.equal(actual.includes("Native.verifyPlan("),true);
assert.equal(actual.includes("ViomiSourceSHA256"),true);
assert.equal(actual.includes("ViomiPrivatePlanMedia"),true);
assert.equal(actual.includes("loadNativeShared("),true);
assert.equal(actual.includes("ViomiDualMaskDisplay"),true);
assert.equal(actual.includes("Wczytaj podgląd podziału"),true);
assert.equal(actual.includes("ViomiNativeWorkspace"),true);
assert.equal(actual.includes("Wczytaj natywne pokoje"),true);
assert.equal(actual.includes("Workspace.split("),true);
assert.equal(actual.includes("Workspace.renamePreview("),true);
assert.equal(actual.includes("Workspace.renameIntent("),true);
assert.equal(actual.includes("viomi_native_rename/validate"),true);
assert.equal(actual.includes("Workspace.validateRenameResult("),true);
assert.equal(actual.includes("Podgląd nazwy"),true);
for(const str of ["vacuum.start","vacuum.send_command","shell_command","mqtt.publish",
                  "lovelace/config/save","map_restore","input_text.set_value"]){
  assert.equal(actual.includes(str),false,"Unwanted device command or backend mutation: "+str);
}
console.log("PASS: bundle exactness, native split UI, no device/backend write APIs");

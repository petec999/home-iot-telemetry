"""Upgrade the installed domestic Viomi card without rebuilding other UI extensions."""
from hashlib import sha256

V1 = '// VIOMI_NATIVE_FLOOR_BRIDGE_V1'
V2 = '// VIOMI_NATIVE_FLOOR_PREVIEW_V2'
V1_SHA = '8c9c0d67ef54dba0c47162a432287b99eaf63ea7c649c115a87f4d98f321403a'

PREVIEW = r"""
function proof(c) {
  const s = status(c);
  if (!healthy(s) || s.b || s.p || c._nativeSending ||
      Date.now() < (c._nativeAckUntil || 0) ||
      !Number.isInteger(s.i) || s.i < 1 || s.i > 0xffffffff ||
      !Number.isInteger(s.z) || s.z <= 0 || s.z > s.t + 10 ||
      typeof s.h !== "string" || !/^[a-f0-9]{64}$/.test(s.h)) return null;
  const floor = s.a === "parter" || s.a === "pietro" ? s.a :
    (s.c === 1 && s.a === "" ? "candidate" : "");
  if (!floor || ![0,1].includes(s.b) || ![0,1].includes(s.p) || ![0,1].includes(s.r) ||
      ![s.u,s.g].every(id => Number.isInteger(id) && id >= 0 && id <= 0xffffffff)) return null;
  if (floor === "candidate") {
    if (!s.g || s.u || s.i === s.g) return null;
  } else {
    const registered = floor === "parter" ? s.g : s.u;
    const other = floor === "parter" ? s.u : s.g;
    if (registered !== s.i || other === s.i) return null;
  }
  return {floor, id:s.i, hash:s.h, sampled:s.z, file:floor+"-"+s.i+"-"+s.h+".png"};
}
function displayed(c, floor) {
  const current = proof(c), ui = c._nativePreview;
  return current && current.floor === floor && ui?.ready === current.file &&
    ui.image?.complete && ui.image.naturalWidth && !ui.image.hidden ? current : null;
}
function clearPreview(ui) {
  ++ui.generation;
  clearTimeout(ui.loadTimeout);
  ui.controller?.abort();
  ui.controller = null;
  ui.file = ui.ready = "";
  if (ui.blobURL) URL.revokeObjectURL(ui.blobURL);
  ui.blobURL = "";
  ui.image?.remove();
  ui.image = null;
}
async function readPreview(c, identity) {
  const ui = c._nativePreview, generation = ++ui.generation;
  const controller = new AbortController();
  ui.controller = controller;
  ui.file = identity.file;
  ui.lastAttempt = Date.now();
  ui.loadTimeout = setTimeout(() => {
    if (c._nativePreview !== ui || ui.generation !== generation) return;
    ++ui.generation;
    controller.abort();
    ui.controller = null;
    ui.note.textContent = "Upłynął czas wczytywania obrazu z Mediów Home Assistant.";
    if (c.isConnected) c.renderRooms();
  }, 20000);
  ui.note.textContent = "Wczytywanie obrazu mapy z Home Assistant…";
  let objectURL;
  const current = () => c._nativePreview === ui && ui.generation === generation &&
    c.isConnected && proof(c)?.file === identity.file;
  try {
    const path = "/media/local/viomi-native-preview/" + identity.file;
    const source = "media-source://media_source/local/viomi-native-preview/" + identity.file;
    const media = await c._hass.callWS({type:"media_source/resolve_media", media_content_id:source});
    if (!current()) return;
    const url = new URL(media.url, location.origin);
    if (url.origin !== location.origin || url.pathname !== path || url.username || url.password)
      throw Error();
    const options = {cache:"no-store", credentials:"same-origin", redirect:"error", signal:controller.signal};
    const response = typeof c._hass.fetchWithAuth === "function" ?
      await c._hass.fetchWithAuth(url.pathname + url.search, options) : await fetch(url, options);
    if (!response.ok || Number(response.headers.get("content-length")) > 16*1024*1024) throw Error();
    const blob = await response.blob();
    if (!current()) return;
    if (!blob.size || blob.size > 16*1024*1024) throw Error();
    const header = new Uint8Array(await blob.slice(0, 8).arrayBuffer());
    if (header.join(",") !== "137,80,78,71,13,10,26,10") throw Error();
    const img = new Image();
    img.alt = identity.floor === "candidate" ? "Mapa odczytana jako kandydat na piętro" :
      "Aktualnie używana mapa – " + titles[identity.floor];
    objectURL = URL.createObjectURL(blob);
    img.src = objectURL;
    await img.decode();
    if (!current()) return;
    if (!img.naturalWidth || !img.naturalHeight) throw Error();
    ui.image = img;
    ui.box.append(img);
    ui.blobURL = objectURL;
    objectURL = null;
    ui.ready = identity.file;
    ui.note.textContent = "";
  } catch (_) {
    if (current()) ui.note.textContent = "Nie udało się wczytać obrazu z Mediów Home Assistant.";
  } finally {
    if (objectURL) URL.revokeObjectURL(objectURL);
    if (c._nativePreview === ui && ui.generation === generation) {
      clearTimeout(ui.loadTimeout);
      ui.controller = null;
      if (c.isConnected) c.renderRooms();
    }
  }
}
function renderPreview(c) {
  const ui = c._nativePreview;
  if (!ui) return;
  const s = status(c), identity = proof(c);
  clearTimeout(ui.expiry);
  if (healthy(s) && c.isConnected) {
    let deadline = (s.t + 75) * 1000;
    const cloudDeadline = (c._cloudRead?.at || 0) + 30000;
    if (cloudDeadline > Date.now()) deadline = Math.min(deadline, cloudDeadline);
    ui.expiry = setTimeout(() => c.renderRooms(), Math.max(1, deadline - Date.now() + 1));
  }
  if (!identity || ui.file !== identity.file) clearPreview(ui);
  ui.title.textContent = identity?.floor === "candidate" ? "Kandydat na mapę piętra" :
    "Aktualnie używana mapa" + (identity ? " · " + titles[identity.floor] : "");
  ui.subtitle.textContent = identity ? "ID " + identity.id + " · odczyt z robota " +
    new Date(identity.sampled * 1000).toLocaleString("pl-PL") : "";
  if (!identity) {
    ui.note.textContent = !healthy(s) ? "Brak aktualnego statusu mostka map." :
      s.p ? "Odzyskanie transakcji jest wymagane przed odczytem mapy." :
      s.b || c._nativeSending || Date.now() < (c._nativeAckUntil || 0) ? "Trwa operacja na mapie." :
      "Brak zweryfikowanego obrazu. Użyj przycisku „Sprawdź aktualnie używaną mapę”, gdy robot stoi.";
  } else if (!ui.ready && !ui.controller && c.isConnected &&
             (!ui.file || Date.now() - ui.lastAttempt >= 30000)) {
    readPreview(c, identity);
  }
}
function cloudIdentity(c) {
  const native = proof(c), s = status(c), wall = c._wallUI;
  if (!native || native.floor === "candidate" || s.r !== 0 || !c.isConnected ||
      !c.loaded || !c.img?.complete || !c.img.naturalWidth || !c.url ||
      c.img.currentSrc !== new URL(c.url, location.origin).href) return null;
  const live = c.map, checked = wall?.snapshot?.map, id = checked?.identity;
  if (c.cfg.map_entity !== "image.salon_mi_robot_vacuum_mop_p_live_map" ||
      !live || ["unavailable","unknown"].includes(live.state) ||
      live.state !== checked?.image_state || id?.map_id !== native.id ||
      (c.mapId && c.mapId !== String(native.id)) ||
      !/^[a-f0-9]{64}$/.test(id?.geometry || "") ||
      !c._cloudRead || c._cloudRead.snapshot !== wall.snapshot ||
      Date.now() - c._cloudRead.at > 30000 || !c.rawRooms?.length ||
      !c.project(0,0) || !c.unproject(0,0)) return null;
  // WallManager.snapshot independently verifies the cloud binary ID, geometry,
  // pixel room bounds and calibrated layout against the live HA image.
  if (typeof id.layout !== "string" || !id.layout) return null;
  for (const profiles of [wall.snapshot.profiles, wall.snapshot.areas]) {
    if (!profiles) continue;
    for (const [floor, profile] of Object.entries(profiles)) {
      const saved = profile?.identity;
      if (floor === native.floor) {
        if (saved?.map_id !== id.map_id || saved.geometry !== id.geometry || saved.layout !== id.layout) return null;
      } else if (saved?.map_id === id.map_id) return null;
    }
  }
  return [native.floor, native.hash, id.map_id, id.geometry, id.layout].join("|");
}
function renderCloudGate(c) {
  const ui = c._nativePreview;
  if (!ui || !c.msg) return;
  const key = cloudIdentity(c);
  if (key !== ui.cloudKey) {
    c.selected.clear();
    Object.assign(c,{zone:null, drag:null, savedZoneId:null, moveId:null, editMode:false, zoneMode:false});
    const walls = c._wallUI, areas = c._areaUI;
    if (walls) {
      walls.selected.clear(); Object.assign(walls,{drawKind:0, draft:null, drag:null});
      if (key) {walls.floor = status(c).a; walls.floorEl.value = walls.floor;}
    }
    if (areas) Object.assign(areas,{selected:null, draft:null, drag:null, drawing:false});
    c.editorKey = c.renderKey = "";
    ui.cloudKey = key;
  }
  c.msg.classList.add("cloudMapNote");
  ui.info.classList.toggle("verified", !!key);
  ui.info.textContent = key ? "Pokoje i strefy · zgodny obraz z chmury" :
    "Pokoje, strefy i blokady wymagają zgodnego obrazu z chmury z potwierdzonym ID i kalibracją.";
  c.shadowRoot.querySelector(".body").classList.toggle("nativeCloudLocked", !key);
}
function installPreview(c) {
  const ui = c._nativePreview = {file:"", ready:"", blobURL:"", generation:0};
  const doc = c.ownerDocument;
  ui.box = doc.createElement("section");
  ui.box.className = "nativePreview";
  ui.title = doc.createElement("strong");
  ui.subtitle = doc.createElement("div");
  ui.subtitle.className = "msg";
  ui.note = doc.createElement("div");
  ui.note.className = "msg";
  ui.note.setAttribute("role", "status");
  ui.box.append(ui.title, ui.subtitle, ui.note);
  c.confirmMapBtn.parentElement.before(ui.box);
  const info = doc.createElement("div");
  info.className = "msg";
  info.textContent = "Wybór pokoi, stref i blokad wymaga potwierdzenia zgodności ich geometrii z aktualnie używaną mapą.";
  ui.info = info;
  c.shadowRoot.querySelector(".map").before(info);
  c.shadowRoot.querySelector(".body").classList.add("nativeCloudLocked");
  c._cloudGate = () => cloudIdentity(c);
  c._renderCloudGate = () => renderCloudGate(c);
  const css = doc.createElement("style");
  css.textContent = `
    .nativePreview { margin: 12px 0 }
    .nativePreview img { width:100%; height:auto; image-rendering:pixelated }
    .nativeCloudLocked .map, .nativeCloudLocked .cloudMapNote, .nativeCloudLocked .viomi-mask-info,
    .nativeCloudLocked > .rooms, .nativeCloudLocked .controls:has(>.zoneMode),
    .nativeCloudLocked .controls:has(>.zoneMode) + .msg, .nativeCloudLocked .profile:has(.floor),
    .nativeCloudLocked .va-panel, .nativeCloudLocked .vw-panel:not(:has(.vw-recover:not([hidden]))) { display:none!important }
    .nativeCloudLocked .vw-panel:has(.vw-recover:not([hidden])) > :not(strong,.vw-status,.vw-controls:has(.vw-recover)) {display:none!important}
  `;
  c.shadowRoot.append(css);
  c.confirmMapBtn.textContent = "Potwierdź mapę i położenie robota";
  c._dropNativePreview = () => {
    clearTimeout(ui.expiry);
    clearPreview(ui);
  };
}
"""
CONFIRM = r"""  this.confirmMapBtn.onclick=()=>{
    const s=status(this), shown=displayed(this,s?.a);
    if(!shown || s.r!==1 || this.confirmMapBtn.disabled) return;
    if(window.confirm("Czy na obrazie rozpoznajesz kondygnację „"+titles[s.a]+"” i robot fizycznie się na niej znajduje?"))
      request(this,"confirm",s.a,shown);
  };
  b.onclick=()=>{
    const s=status(this), shown=displayed(this,"candidate");
    if(!shown || s.c!==1 || s.u || b.disabled) return;
    if(window.confirm("Czy odczytana mapa przedstawia piętro? Zapisać osobną natywną kopię piętra?"))
      request(this,"save","pietro",shown);
  };
"""

# Guard map-specific handlers even if stale selections or programmatic UI events
# survive a reconfiguration. Temporary wall recovery for an open transaction is
# retained, along with the ordinary full-floor start and its existing guards.
GUARDS = r"""
// VIOMI_NATIVE_PREVIEW_ACTIONS_V2
(() => {
  const p = ViomiRoomMap.prototype;
  const native = card => card.cfg?.entity === "vacuum.viomi_v8_local";
  for (const method of ["run","runZone","selectSavedZone","bindFloor","_vwReady","_vaReady",
                        "_vwBegin","_vwSave","_vwDelete","_vaStart","_vaSave","_vaDelete",
                        "saveRoom","resetRoom","placeMarker","saveNamedZone","deleteNamedZone","persistProfile"]) {
    const prior = p[method];
    if (typeof prior === "function") p[method] = function(...args) {
      if (native(this) && (!this._cloudGate?.() ||
          (method.startsWith("_v") && this._wallUI?.floor !== this.floor))) return false;
      return prior.apply(this, args);
    };
  }
  const render = p.renderRooms;
  p.renderRooms = function(...args) {
    this._renderCloudGate?.();
    const result = render.apply(this,args);
    this._renderCloudGate?.();
    return result;
  };
  const wallRequest = p._vwRequest;
  if (wallRequest) p._vwRequest = async function(action, ...args) {
    const response = await wallRequest.call(this,action,...args);
    if (native(this) && response && typeof response === "object")
      this._cloudRead = {snapshot:response, at:Date.now()};
    return response;
  };
  for (const method of ["runWhole","resumeCleaning"]) {
    const prior = p[method];
    p[method] = function(...args) {
      if (native(this)) {
        this.renderRooms();
        if (this.mapReview || (this._wallUI?.selected?.size && !this._cloudGate?.())) return;
      }
      return prior.apply(this, args);
    };
  }
})();
"""

def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Unrecognized Viomi card near " + old[:75])
    return text.replace(old, new, 1)


def transform_js(text: str) -> str:
    if V2 in text:
        if text.count(V2) == 1 and PREVIEW in text and CONFIRM in text and text.endswith(GUARDS):
            return text
        raise ValueError("Incomplete or altered native preview patch")
    start = text.find('\n' + V1 + '\n')
    end = text.find('\n})();\n', start)
    if start < 0 or end < 0:
        raise ValueError("Installed native floor bridge V1 not found")
    old = text[start:end + len('\n})();\n')]
    if sha256(old.encode()).hexdigest() != V1_SHA:
        raise ValueError("Unexpected native floor bridge source")
    ui = old.replace(V1, V2).replace('x.v===1', 'x.v===2')
    ui = once(ui, 'async function request(c,op,floor){', PREVIEW + """
async function request(c,op,floor,shown){
  if(op==="confirm" || op==="save"){
    const again=displayed(c, op==="save" ? "candidate" : floor);
    if(!shown || !again || again.file!==shown.file) return;
  }
  c._nativeError="";
""")
    ui = once(ui, '{op,f:floor||"",id,t:', '{op,f:floor||"",...(shown ? {i:shown.id,h:shown.hash} : {}),id,t:')
    a, b = ui.index('  this.confirmMapBtn.onclick'), ui.index('\n};\np._nativeChoose')
    ui = ui[:a] + '  installPreview(this);\n' + CONFIRM + ui[b:]
    ui = once(ui, 'this.mapReview=!healthy(s)', 'this.mapReview=!proof(this)||!healthy(s)')
    ui = once(ui, 'const waiting=!!this._nativeSending', 'renderPreview(this);\n  const waiting=!!this._nativeSending')
    ui = once(ui, ' · w robocie', ' · aktualnie używana')
    ui = once(ui, 'Sprawdź i zapisz stan mapy', 'Sprawdź aktualnie używaną mapę')
    ui = once(ui, '"ID mapy w robocie: "', '"ID mapy z ostatniego odczytu: "')
    ui = once(ui, '!this.loaded||!["docked","idle"].includes(v?.state);\n  this.confirmMapBtn.hidden',
              '!displayed(this,"candidate")||!["docked","idle"].includes(v?.state);\n  this.confirmMapBtn.hidden')
    ui = once(ui, '!this.loaded||!["docked","idle"].includes(v?.state);\n  this.recoverMapBtn.hidden',
              '!displayed(this,s?.a)||!["docked","idle"].includes(v?.state);\n  this.recoverMapBtn.hidden')
    out = once(text, old, ui)
    out = once(out, 'class ViomiRoomMap extends HTMLElement {',
        'class ViomiRoomMap extends HTMLElement {\n'
        '  connectedCallback(){if(this._nativePreview&&this._hass)this.renderRooms();}\n'
        '  disconnectedCallback(){this._dropNativePreview?.();}')
    out = once(out, 'this.cfg=config; this.selected=new Set();',
        'this._dropNativePreview?.(); this._nativePreview=null; this._dropNativePreview=null; this._cloudGate=this._renderCloudGate=null; this._cloudRead=null;\n'
        '    this.cfg=config; this.selected=new Set();')
    return out + GUARDS

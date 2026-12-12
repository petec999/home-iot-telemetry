"""Independent, strictly read-only saved-floor gallery in the existing Viomi HA card.

Live map proof, room/zone controls and floor switching are untouched.
Only authenticated Media Source PNG aliases are opened in a separate section.
"""
from __future__ import annotations

import hashlib

BASELINE = "d920bc4349aaf28fd4af24fcd69844dadc9bb40dcacf6d440253a9bc3f51848b"
MARKER = "// VIOMI_SAVED_FLOOR_GALLERY_V1"

SUFFIX = r"""
// VIOMI_SAVED_FLOOR_GALLERY_V1
(() => {
  "use strict";
  const prototype = ViomiRoomMap.prototype;
  const previousRender = prototype.renderRooms;
  const previousDisconnected = prototype.disconnectedCallback;
  const previousSetConfig = prototype.setConfig;
  const isViomi = card => card.cfg?.entity === "vacuum.viomi_v8_local";
  const floorNames = Object.freeze({parter:"Parter", pietro:"Piętro"});

  function release(card) {
    const ui = card._savedFloorGallery;
    if (!ui) return;
    ++ui.generation;
    ui.controller?.abort();
    ui.controller = null;
    if (ui.blobURL) URL.revokeObjectURL(ui.blobURL);
    ui.blobURL = "";
    ui.root?.remove();
    card._savedFloorGallery = null;
  }

  function buttons(ui) {
    for (const [floor, button] of Object.entries(ui.buttons)) {
      button.setAttribute("aria-pressed", String(floor === ui.floor));
      button.disabled = floor === ui.floor && ui.loading;
    }
  }

  async function show(card, floor) {
    const ui = card._savedFloorGallery;
    if (!ui || !Object.hasOwn(floorNames, floor) || !ui.root.isConnected) return;
    ++ui.generation;
    const generation = ui.generation;
    ui.controller?.abort();
    const controller = new AbortController();
    ui.controller = controller;
    ui.floor = floor;
    ui.loading = true;
    buttons(ui);
    ui.note.textContent = "Wczytuję zapisaną kopię " + floorNames[floor].toLowerCase() + "…";
    ui.image.hidden = true;
    const old = ui.blobURL;
    ui.blobURL = "";
    ui.image.removeAttribute("src");
    if (old) URL.revokeObjectURL(old);
    const current = () => card.isConnected && card._savedFloorGallery === ui &&
      ui.root.isConnected && ui.generation === generation && ui.floor === floor;
    let newURL = "";
    try {
      const file = "saved-" + floor + "-named.png";
      const route = "/media/local/viomi-native-preview/" + file;
      const source = "media-source://media_source/local/viomi-native-preview/" + file;
      const resolved = await card._hass.callWS({type:"media_source/resolve_media", media_content_id:source});
      if (!current()) return;
      const url = new URL(resolved.url, location.origin);
      if (url.origin !== location.origin || url.pathname !== route ||
          url.username || url.password) throw Error("Media URL is not the expected local file");
      const opts = {cache:"no-store", credentials:"same-origin", redirect:"error", signal:controller.signal};
      const response = typeof card._hass.fetchWithAuth === "function" ?
        await card._hass.fetchWithAuth(url.pathname + url.search, opts) : await fetch(url, opts);
      if (!response.ok || Number(response.headers.get("content-length")) > 8 * 1024 * 1024)
        throw Error("Unable to read private snapshot");
      const blob = await response.blob();
      if (!current()) return;
      if (!blob.size || blob.size > 8 * 1024 * 1024) throw Error("Invalid snapshot size");
      const header = new Uint8Array(await blob.slice(0,8).arrayBuffer());
      if (header.join(",") !== "137,80,78,71,13,10,26,10") throw Error("Not a PNG");
      newURL = URL.createObjectURL(blob);
      const image = new Image();
      image.alt = "Zapisana kopia " + floorNames[floor] +
        " — nie potwierdza aktualnie używanej mapy ani położenia odkurzacza";
      image.src = newURL;
      await image.decode();
      if (!current()) return;
      if (!image.naturalWidth || !image.naturalHeight) throw Error("Invalid snapshot dimensions");
      ui.image.alt = image.alt;
      ui.image.src = newURL;
      ui.image.hidden = false;
      ui.blobURL = newURL;
      newURL = "";
      ui.note.textContent = "Archiwalny obraz z prywatnej kopii mapy w Home Assistant.";
    } catch (error) {
      if (current()) {
        ui.note.textContent = "Brak udostępnionej kopii " + floorNames[floor].toLowerCase() +
          ". Zapisane mapy robota nie są przez to modyfikowane.";
      }
    } finally {
      if (newURL) URL.revokeObjectURL(newURL);
      if (current()) {
        ui.loading = false;
        ui.controller = null;
        buttons(ui);
      }
    }
  }

  function install(card) {
    if (!isViomi(card) || !card.isConnected || !card.shadowRoot ||
        !card._nativePreview?.box?.isConnected || !card._hass) return;
    if (card._savedFloorGallery?.root?.isConnected) return;
    release(card);
    const doc = card.ownerDocument;
    const ui = {generation:0, root:doc.createElement("section"),
                floor:"parter", loading:false, buttons:{},
                controller:null, blobURL:""};
    ui.root.className = "savedFloorGallery";
    const title = doc.createElement("strong");
    title.textContent = "Zapisane mapy z nazwami";
    const warning = doc.createElement("p");
    warning.className = "savedFloorWarning";
    warning.textContent = "To są kopie archiwalne, NIE aktualnie używana mapa. " +
      "Podgląd nie potwierdza położenia robota i nie pozwala uruchomić sprzątania pokoi.";
    const controls = doc.createElement("div");
    controls.className = "savedFloorButtons";
    for (const floor of ["parter","pietro"]) {
      const button = doc.createElement("button");
      button.type = "button";
      button.textContent = floorNames[floor] + " · kopia";
      button.onclick = () => show(card,floor);
      ui.buttons[floor] = button;
      controls.append(button);
    }
    const refresh = doc.createElement("button");
    refresh.type = "button";
    refresh.textContent = "Odśwież kopię";
    refresh.onclick = () => show(card,ui.floor);
    controls.append(refresh);
    ui.note = doc.createElement("p");
    ui.note.className = "savedFloorNote";
    ui.note.setAttribute("role","status");
    ui.image = doc.createElement("img");
    ui.image.hidden = true;
    ui.image.draggable = false;
    ui.root.append(title,warning,controls,ui.note,ui.image);
    const css = doc.createElement("style");
    css.textContent = ".savedFloorGallery{margin:12px 0;padding:12px;border:1px solid var(--divider-color);border-radius:10px}"
      + ".savedFloorWarning,.savedFloorNote{margin:8px 0;font-size:13px;line-height:1.4;color:var(--secondary-text-color)}"
      + ".savedFloorButtons{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}"
      + ".savedFloorButtons button{font:inherit;padding:5px 9px;border:1px solid var(--divider-color);border-radius:7px;background:transparent}"
      + ".savedFloorButtons button[aria-pressed=true]{border-color:var(--primary-color);font-weight:600}"
      + ".savedFloorGallery img:not([hidden]){display:block;width:100%;height:auto;image-rendering:pixelated}";
    ui.root.append(css);
    card._nativePreview.box.after(ui.root);
    card._savedFloorGallery = ui;
    buttons(ui);
    show(card,"parter");
  }

  if (typeof previousRender !== "function" || typeof previousSetConfig !== "function")
    throw Error("Incompatible Viomi card for saved map gallery");

  prototype.setConfig = function(...args) {
    release(this);
    return previousSetConfig.apply(this,args);
  };
  prototype.disconnectedCallback = function(...args) {
    release(this);
    return previousDisconnected?.apply(this,args);
  };
  prototype.renderRooms = function(...args) {
    const result = previousRender.apply(this,args);
    install(this);
    return result;
  };
})();
"""

def patch(source: bytes):
    if MARKER.encode() in source:
        if source.count(MARKER.encode()) != 1 or not source.endswith(SUFFIX.encode()):
            raise ValueError("Unexpected or altered existing gallery patch")
        return source
    if hashlib.sha256(source).hexdigest() != BASELINE:
        raise ValueError("Installed Viomi card does not match verified original")
    for marker in (b"VIOMI_NATIVE_FLOOR_PREVIEW_V2",b"VIOMI_NATIVE_PREVIEW_ACTIONS_V2",
                   b"class ViomiRoomMap extends HTMLElement"):
        if marker not in source:
            raise ValueError("Required native-map safety guard is missing")
    return source + SUFFIX.encode()

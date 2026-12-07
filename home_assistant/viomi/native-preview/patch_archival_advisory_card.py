#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Strict V2-only additive Viomi archive status panel patch.

Bundled formatter + UI code are appended to a SHA-verified existing V2 card.
Never edits existing room/zone navigation functions or Floor Control proof.
An archival floor observation remains ADVISORY; no action handlers exist.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import archival_floor_formatter_bundle as bundled

OLD_SHA="065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08"
MARKER="// VIOMI_ARCHIVAL_FLOOR_STATUS_V1"
STATUS_ENTITY="sensor.viomi_archiwalny_kandydat_mapy"
FORMATTER=Path(__file__).with_name("archival-floor-advisory-ui.js")

PANEL=r'''
(() => {
  "use strict";
  const P=ViomiRoomMap.prototype;
  const previousRender=P.renderRooms;
  const previousSetConfig=P.setConfig;
  const previousDisconnected=P.disconnectedCallback;
  const ENTITY="sensor.viomi_archiwalny_kandydat_mapy";
  const BRIDGE="input_text.viomi_floor_status";
  const format=globalThis.ViomiArchiveAdvisory?.format;
  if(typeof previousRender!=="function"||typeof previousSetConfig!=="function"||
     typeof format!=="function") throw Error("Incompatible read-only Viomi archival formatter");

  function disconnect(card) {
    const ui=card._archiveFloorAdvisory;
    if(!ui) return;
    clearTimeout(ui.expiry);
    ui.root.remove();
    card._archiveFloorAdvisory=null;
  }

  function gate(card) {
    const sensor=card._hass?.states?.[ENTITY];
    const native=card._hass?.states?.[BRIDGE];
    if(sensor?.state!=="obserwacja"||!native?.state||
       card.cfg?.entity!=="vacuum.viomi_v8_local" ||
       card._hass?.states?.["vacuum.viomi_v8_local"]?.state!=="docked")
      return null;
    let s;
    try{s=JSON.parse(native.state);}catch(_){return null;}
    // An archival candidate never overrides the protected live floor state.
    if(!s||s.a!==""||s.r!==1||s.b!==0||s.p!==0||
       !Number.isInteger(s.t)||s.t<=0)return null;
    return sensor.attributes;
  }

  function update(card) {
    const ui=card._archiveFloorAdvisory;
    if(!ui||!ui.root.isConnected)return;
    clearTimeout(ui.expiry);
    const report=gate(card);
    const now=Math.floor(Date.now()/1000);
    const view=format(report,now);
    ui.title.textContent=view.title;
    ui.note.textContent=view.detail;
    ui.meta.textContent="Wyłącznie odczyt archiwalny · bez potwierdzenia aktualnej mapy. " +
      "Sprzątanie pokoi i stref pozostaje zablokowane.";
    ui.root.classList.toggle("archiveVerified",view.kind==="candidate");
    const when=report?.observed_at_epoch;
    const age=when&&Number.isSafeInteger(when)?now-when:NaN;
    if(view.kind==="candidate"&&Number.isFinite(age)){
      // The HA sensor expires after 180 s; the UI also expires on its own
      // even if Home Assistant doesn't deliver a new state event.
      const until=(when+globalThis.ViomiArchiveAdvisory.MAX_AGE_SECONDS)*1000;
      ui.expiry=setTimeout(()=>update(card),Math.max(1,until-Date.now()+1));
    }
  }

  function install(card) {
    if(card.cfg?.entity!=="vacuum.viomi_v8_local"||!card.isConnected||
       !card._hass||!card.shadowRoot||!card._nativePreview?.box?.isConnected)
      return;
    if(card._archiveFloorAdvisory?.root?.isConnected)return;
    disconnect(card);
    const doc=card.ownerDocument;
    const ui={root:doc.createElement("section"),expiry:null};
    ui.root.className="viomiArchiveFloorAdvisory";
    ui.root.setAttribute("aria-label","Archiwalny kandydat na kondygnację");
    ui.title=doc.createElement("strong");
    ui.note=doc.createElement("p");
    ui.note.setAttribute("role","status");
    ui.meta=doc.createElement("p");
    const style=doc.createElement("style");
    style.textContent=".viomiArchiveFloorAdvisory{margin:12px 0;padding:12px;" +
      "border:1px solid var(--divider-color);border-radius:10px}" +
      ".viomiArchiveFloorAdvisory.archiveVerified{border-style:solid}" +
      ".viomiArchiveFloorAdvisory strong{display:block;font-size:14px}" +
      ".viomiArchiveFloorAdvisory p{margin:7px 0;font-size:13px;" +
      "line-height:1.45;color:var(--secondary-text-color)}";
    ui.root.append(ui.title,ui.note,ui.meta,style);
    const anchor=card._savedFloorGallery?.root?.isConnected?
       card._savedFloorGallery.root:card._nativePreview.box;
    anchor.after(ui.root);
    card._archiveFloorAdvisory=ui;
    update(card);
  }

  P.setConfig=function(...args){
    disconnect(this);
    return previousSetConfig.apply(this,args);
  };
  P.disconnectedCallback=function(...args){
    disconnect(this);
    return previousDisconnected?.apply(this,args);
  };
  P.renderRooms=function(...args){
    const value=previousRender.apply(this,args);
    install(this);
    update(this);
    return value;
  };
})();
'''


def require(ok, message):
    if not ok: raise ValueError(message)


def suffix():
    formatter=bundled.FORMATTER_SOURCE
    encoded=formatter.encode("utf-8")
    require(hashlib.sha256(encoded).hexdigest()==bundled.SOURCE_SHA256,
            "Embedded reviewed formatter SHA mismatch")
    # When the original .js is present (e.g. GitHub CI), verify the generated
    # Python dependency is literally byte-identical to it.
    if FORMATTER.is_file():
        require(FORMATTER.read_bytes()==encoded,
                "Formatter bundle differs from reviewed source")
    require("function format(report, nowSeconds)" in formatter and
            "room_cleaning_authorized" in formatter and
            "activeFloorConfirmed: false" in formatter and
            "return Object.freeze({format, MAX_AGE_SECONDS})" in formatter,
            "Unreviewed archival formatter")
    require(MARKER not in formatter and
            "innerHTML" not in formatter and "eval(" not in formatter,
            "Unsafe archival formatter")
    return ("\n"+MARKER+"\n"+formatter+"\n"+PANEL).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def patch(source:bytes):
    require(type(source) is bytes and 100000<len(source)<260000,
            "Unexpected Viomi card size")
    extra=suffix()
    if MARKER.encode() in source:
        require(source.count(MARKER.encode())==1 and source.endswith(extra) and
                sha(source[:-len(extra)])==OLD_SHA,
                "Existing archival viewer differs from exact reviewed version")
        return source
    require(sha(source)==OLD_SHA,
            "Installed V2 card differs from reviewed version; no write")
    for marker in (b"VIOMI_NATIVE_FLOOR_PREVIEW_V2",
                   b"VIOMI_SAVED_FLOOR_GALLERY_V1",
                   b"VIOMI_LIVE_CLEANING_VIEW_V2",
                   b"class ViomiRoomMap extends HTMLElement"):
        require(marker in source, "Expected Viomi safety feature missing")
    return source+extra

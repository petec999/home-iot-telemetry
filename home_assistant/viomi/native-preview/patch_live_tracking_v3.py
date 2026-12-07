"""Fail-closed live Viomi card V2 -> V3: distinguish old source-map robot icon from actual docked status.

The image integration can continue polling successfully while its actual raster
remains unchanged. HA's "last_updated" timestamp is not sufficient evidence
that the image state/icon is current. V3 presents this distinction explicitly,
and annotates the manually saved charger marker with docked status from HA.
It does NOT edit image pixels, spoof robot pose, or override floor-map proof.
"""
from __future__ import annotations

import hashlib
import patch_live_tracking_v2 as prior

INSTALLED_V2_SHA="065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08"
V2_MARKER=prior.V2_MARKER
V3_MARKER="// VIOMI_LIVE_CLEANING_VIEW_V3"


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def one(source,before,after):
    require(source.count(before)==1, "Unexpected live viewer structure at "+before[:100])
    return source.replace(before,after,1)


def upgraded_suffix():
    s=prior.upgraded_suffix()
    s=one(s,V2_MARKER,V3_MARKER)
    s=one(s,"  function disconnect(card){",r"""
  // The image state is the timestamp of the actual raster. last_updated and
  // last_successful_update_timestamp may advance even with identical pixels.
  // Compare NAIVE local time strings against one another so the browser's
  // timezone does not affect the computed raster age.
  function naiveImageStamp(value) {
    if(typeof value!=="string"||
       !/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?$/.test(value))
      return NaN;
    const iso=value.replace(" ","T").replace(/(\.\d{3})\d+$/,"$1")+"Z";
    const parsed=Date.parse(iso);
    return Number.isFinite(parsed)?parsed:NaN;
  }
  function rasterLag(image){
    const raster=naiveImageStamp(image?.state);
    const polled=naiveImageStamp(image?.attributes?.last_successful_update_timestamp);
    if(!Number.isFinite(raster)||!Number.isFinite(polled)||polled<raster)
      return NaN;
    return polled-raster;
  }
  function disconnect(card){""")
    s=one(s,'''    const saved=loadDock(card),station=saved&&convert(saved.x,saved.y);''','''    const saved=loadDock(card),station=saved&&convert(saved.x,saved.y);
    ui.dockLabel.textContent=(card.vac?.state==="docked"&&
      card.vac?.attributes?.charging==="on")?
      "Ładowarka · robot w bazie (HA)":"Ładowarka · parter";''')
    s=one(s,'''    const active=["cleaning","returning"].includes(card.vac?.state);''','''    const active=["cleaning","returning"].includes(card.vac?.state);
    const isDocked=card.vac?.state==="docked"&&a.charging==="on";
    const lag=rasterLag(map),rasterOld=Number.isFinite(lag)&&lag>120000;
    const staleImageText=rasterOld&&typeof map?.state==="string"?
      "Obraz mapy pokazuje stan z "+map.state.slice(11,19)+
      ", mimo nowszych odczytów HA. ":"";
    if(ui.sourceWarning){
      ui.sourceWarning.hidden=!isDocked&&!rasterOld;
      ui.sourceWarning.textContent=isDocked?
        "Robot jest w ładowarce (potwierdza HA), ale po dokowaniu nie ma świeżych współrzędnych X/Y. "+
        "Ikona robota w źródłowym obrazie mapy może pokazywać jego DAWNĄ pozycję. "+
        "Fioletowy punkt to ręcznie wskazana ładowarka, a nie odczyt lokalizacji. "+
        staleImageText:
        staleImageText+"Widoczna na obrazie ikona robota nie jest potwierdzoną pozycją na żywo.";
    }''')
    s=one(s,'''    const box=d.createElement("div");
    box.className="viomiLiveBox";''','''    ui.sourceWarning=d.createElement("p");
    ui.sourceWarning.className="viomiLiveSourceWarning";
    ui.sourceWarning.setAttribute("role","status");
    ui.sourceWarning.hidden=true;
    const box=d.createElement("div");
    box.className="viomiLiveBox";''')
    s=one(s,'''    ui.root.append(title,warning,ui.stats,box,ui.note,reset,zoom,traceToggle,stationButton,dockFromRobot,style);''','''    ui.root.append(title,warning,ui.stats,ui.sourceWarning,box,ui.note,
                   reset,zoom,traceToggle,stationButton,dockFromRobot,style);''')
    s=one(s,'''      +".viomiLiveBox{position:relative;width:100%;margin:8px 0;line-height:0;overflow:hidden}"''','''      +".viomiLiveBox{position:relative;width:100%;margin:8px 0;line-height:0;overflow:hidden}"
      +".viomiLiveSourceWarning:not([hidden]){display:block;font-size:13px;font-weight:600;line-height:1.45;margin:8px 0;padding:8px;border:1px solid var(--divider-color);border-radius:8px;white-space:normal}"''')
    return s


def patch(source:bytes):
    v3=upgraded_suffix().encode("utf-8")
    if V3_MARKER.encode() in source:
        require(source.count(V3_MARKER.encode())==1 and source.endswith(v3),
                "Existing V3 source differs from exact reviewed code")
        return source
    require(hashlib.sha256(source).hexdigest()==INSTALLED_V2_SHA,
            "Installed Viomi card V2 SHA differs; do not overwrite")
    v2=prior.upgraded_suffix().encode("utf-8")
    require(source.endswith(v2) and source.count(V2_MARKER.encode())==1,
            "Current live viewer not the pinned V2")
    prefix=source[:-len(v2)]
    require(hashlib.sha256(prefix).hexdigest()==prior.prior.BASELINE,
            "Protected native/gallery portion of card changed")
    return prefix+v3

"""Fail-closed Viomi live-cleaning V2 -> V4 candidate: actual raster and pose freshness.

V4 includes the earlier reviewed V3 explanatory warning and additionally
requires a RECENT IMAGE RASTER, not merely a recent poll/HA last_updated, before
drawing a current robot dot or additional XY trace. The dot is hidden for
docked/idle/unavailable states even if its previous XY sample is <70 s old.

All operations are presentational and read-only; no map writes, no navigation
permissions, and no vacuum control. This is CODE ONLY, not an HA installation.
"""
from __future__ import annotations

import hashlib

import patch_live_tracking_v2 as v2
import patch_live_tracking_v3 as v3

INSTALLED_V2_SHA=v3.INSTALLED_V2_SHA
INSTALLED_V2_MARKER=v2.V2_MARKER
V4_MARKER="// VIOMI_LIVE_CLEANING_VIEW_V4"


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def one(source,before,after):
    require(source.count(before)==1,
            "Unexpected live viewer structure at "+before[:100])
    return source.replace(before,after,1)


def upgraded_suffix():
    s=v3.upgraded_suffix()
    s=one(s,v3.V3_MARKER,V4_MARKER)

    s=one(s,"  function disconnect(card){",r"""
  // The actual image raster is timestamped in map.state, while successful
  // polling advances last_successful_update_timestamp and map.last_updated.
  // The first two timestamps are naive HA local-time strings, so their
  // DIFFERENCE is timezone-independent. map.last_updated is an absolute ISO
  // timestamp; its age plus the raster lag yields the raster's real age.
  // HA emits these source-image timestamps as naive local time. If the
  // browser is in a different timezone, strict checks may hide the marker,
  // which is preferable to presenting an unverified "live" robot position.
  function localImageStamp(value){
    if(typeof value!=="string"||
       !/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?$/.test(value))
      return NaN;
    return Date.parse(value.replace(" ","T").replace(/(\.\d{3})\d+$/,"$1"));
  }
  function rasterFresh(map){
    if(!map||map.entity_id!==IMAGE||typeof map.state!=="string"||
       ["unknown","unavailable"].includes(map.state))return false;
    const lag=rasterLag(map),updated=Date.parse(map.last_updated||"");
    const pollAge=Date.now()-updated,rasterAge=pollAge+lag;
    const directRasterAge=Date.now()-localImageStamp(map.state);
    const directPollAge=Date.now()-localImageStamp(
      map.attributes?.last_successful_update_timestamp);
    // Defend against unrelated HA attribute changes refreshing last_updated
    // while the actual source polling and image both remain old.
    return Number.isFinite(lag)&&lag>=0&&
      Number.isFinite(pollAge)&&pollAge>=-10000&&pollAge<=90000&&
      Number.isFinite(rasterAge)&&rasterAge>=-10000&&rasterAge<=120000&&
      Number.isFinite(directPollAge)&&directPollAge>=-10000&&directPollAge<=90000&&
      Number.isFinite(directRasterAge)&&directRasterAge>=-10000&&directRasterAge<=120000;
  }
  // Room bounding boxes can change while SLAM scans; calibrations define
  // the source coordinate basis. Never mix a trace across calibration changes.
  function calibrationKey(map){
    const cal=map?.attributes?.calibration_points;
    if(!Array.isArray(cal)||cal.length!==3||!mapping(map))return "";
    return JSON.stringify(cal.map(p=>[
      p.vacuum.x,p.vacuum.y,p.map.x,p.map.y]));
  }
  // An old X/Y or a briefly cached position after docked must NEVER render
  // as current robot position. The pose belongs only to the source map.
  function activePose(card,map){
    if(!["cleaning","returning"].includes(card.vac?.state)||
       !rasterFresh(map))return null;
    const pose=position(card);
    if(!pose)return null;
    const age=Date.now()-pose.t;
    const rasterTime=localImageStamp(map?.state);
    // A recent pose against a different, earlier raster is still misleading.
    // Observed source-map and XY samples were seconds apart during motion.
    if(!Number.isFinite(rasterTime)||Math.abs(rasterTime-pose.t)>30000)
      return null;
    return Number.isFinite(age)&&age>=-5000&&age<=45000?pose:null;
  }
  // The last MOVING pose is not a dock position. Only a position explicitly
  // sampled AFTER the HA transition to docked may anchor the station.
  function dockedPose(card){
    if(card.vac?.state!=="docked"||
       card.vac?.attributes?.charging!=="on")return null;
    const pose=position(card),stateChanged=Date.parse(
      card.vac?.last_changed||"");
    const age=pose?Date.now()-pose.t:NaN;
    if(!pose||!Number.isFinite(stateChanged)||!Number.isFinite(age)||
       age< -5000||age>10000||pose.t<stateChanged)return null;
    return pose;
  }
  function disconnect(card){""")

    s=one(s,"    const current=position(card);",
          "    const current=activePose(card,map);")

    s=one(s,'''      const xy=convert(pt.x,pt.y);
      if(!xy||xy[0]<0||xy[1]<0||xy[0]>=w||xy[1]>=h)continue;''',
          '''      const xy=convert(pt.x,pt.y);
      if(!xy||xy[0]<0||xy[1]<0||xy[0]>=w||xy[1]>=h){
        previous=null;
        continue;
      }''')

    s=one(s,'''    ui.path.setAttribute("d",path.trim());
    ui.path.style.display=ui.showTrace?"":"none";''',
          '''    // A trace over an old or replaced raster is a misleading route.
    // Keep samples locally but never DRAW the overlay on a stale image.
    const currentRaster=rasterFresh(map);
    ui.path.setAttribute("d",currentRaster?path.trim():"");
    ui.path.style.display=ui.showTrace&&currentRaster?"":"none";''')

    s=one(s,'''    const live=position(card),xy=live&&convert(live.x,live.y);
    const age=Date.now()-stamp(map?.last_updated);
    const fresh=validNumber(age)&&age>=-10000&&age<90000;
    if(xy&&xy[0]>=0&&xy[1]>=0&&xy[0]<w&&xy[1]<h&&fresh){''',
          '''    const live=activePose(card,map),xy=live&&convert(live.x,live.y);
    if(xy&&xy[0]>=0&&xy[1]>=0&&xy[0]<w&&xy[1]<h){''')

    s=one(s,'''    const a=card.vac?.attributes||{},map=card._hass?.states?.[IMAGE],
          live=position(card),age=Date.now()-stamp(map?.last_updated),
          mapFresh=map&&map.entity_id===IMAGE&&
            !["unknown","unavailable"].includes(map.state)&&
            validNumber(age)&&age>=-10000&&age<90000;''',
          '''    const a=card.vac?.attributes||{},map=card._hass?.states?.[IMAGE],
          mapFresh=rasterFresh(map),live=activePose(card,map);''')

    s=one(s,'''      const minT=now-Math.min(3*3600000,Math.max(60000,(Number.isFinite(mins)?mins+0.5:2)*60000));''',
          '''      // Never pull recorder samples from a previous cleaning cycle.
      const candidate=now-Math.min(3*3600000,Math.max(60000,(Number.isFinite(mins)?mins+0.5:2)*60000));
      const minT=Math.max(candidate,Number.isFinite(ui.runStartAt)?ui.runStartAt:0);''')

    s=one(s,'''    const active=["cleaning","returning"].includes(card.vac?.state);
    const isDocked=card.vac?.state==="docked"&&a.charging==="on";''',
          '''    const active=["cleaning","returning"].includes(card.vac?.state);
    // Drop previously captured XY on a new cleaning run or changed map
    // geometry. Do not mix separate sessions and static calibrations.
    const geometry=calibrationKey(map),state=card.vac?.state||"unavailable";
    if(geometry&&ui.geometry&&geometry!==ui.geometry){
      ui.points=[];
      ui.lastSample=0;
      ui.historyRequested=true; // old recorder rows belong to old geometry
      ui.historyNote="Zmieniono geometrię mapy — ślad przerwany";
    }
    if(geometry)ui.geometry=geometry;
    if(state==="cleaning"&&(!ui.lastVacuumState||
       !["cleaning","returning"].includes(ui.lastVacuumState))){
      ui.points=[];
      ui.lastSample=0;
      ui.historyRequested=false;
      const changed=Date.parse(card.vac?.last_changed||"");
      ui.runStartAt=Number.isFinite(changed)&&
        changed<=Date.now()+10000&&changed>=Date.now()-3*3600000?
        changed:Date.now();
      ui.historyNote="Nowy cykl sprzątania";
    }
    if(state==="returning"&&!ui.lastVacuumState){
      // A card opened halfway through return has no verified cycle start:
      // collect future live points rather than stitch previous history.
      ui.historyRequested=true;
      ui.historyNote="Ślad od otwarcia panelu (brak początku cyklu)";
    }
    ui.lastVacuumState=state;
    const isDocked=card.vac?.state==="docked"&&a.charging==="on";''')

    s=one(s,'''    if(mapFresh&&good&&ui.loadedState!==map.state){''',
          '''    // Retain a historical picture, but no live robot dot / trace.
    const pictureAvailable=map?.entity_id===IMAGE&&
      typeof map.state==="string"&&
      !["unknown","unavailable"].includes(map.state);
    if(pictureAvailable&&good&&ui.loadedState!==map.state){''')
    s=one(s,'''      const pose=position(card);
      if(card.vac?.state!=="docked"||card.vac?.attributes?.charging!=="on"||!pose||
         !storeDock(card,pose.x,pose.y)){''',
          '''      const pose=dockedPose(card);
      if(!pose||!storeDock(card,pose.x,pose.y)){''')
    s=one(s,'''       card.vac?.state==="docked"&&a.charging==="on"&&position(card));''',
          '''       dockedPose(card));''')
    s=one(s,'''        " · obraz "+time(stamp(map.last_updated));''',
          '''        " · raster "+String(map.state).slice(11,19);''')

    s=one(s,'''              showTrace:false,placingDock:false};''',
          '''              showTrace:false,placingDock:false,
              geometry:"",lastVacuumState:null,runStartAt:null};''')

    return s


def patch(source:bytes):
    upgraded=upgraded_suffix().encode("utf-8")
    if V4_MARKER.encode() in source:
        require(source.count(V4_MARKER.encode())==1 and
                source.endswith(upgraded),
                "Unknown or modified installed V4 content")
        return source
    require(hashlib.sha256(source).hexdigest()==INSTALLED_V2_SHA,
            "Existing Viomi V2 card checksum differs; refusing to overwrite")
    v2suffix=v2.upgraded_suffix().encode("utf-8")
    require(source.endswith(v2suffix) and
            source.count(INSTALLED_V2_MARKER.encode())==1 and
            v3.V3_MARKER.encode() not in source,
            "Source must be exact installed V2, not a modified/custom V3")
    prefix=source[:-len(v2suffix)]
    require(hashlib.sha256(prefix).hexdigest()==v2.prior.BASELINE,
            "Guarded native Viomi/gallery base changed")
    return prefix+upgraded

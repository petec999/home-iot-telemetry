"""Viomi viewer V5: reject delayed history after a trace reset or new session.

Builds on EXACT immutable deployed V4 bytes. V4 stays untouched, with its own
working owner backup and SHA-pinned rollback script. V5 is only a reviewed
candidate; it does not install code, control the robot or change map files.

The existing V4 recorder async callback checks ui.generation after await,
but V4 increments that counter only when disconnecting. A new cleaning run,
a source-map calibration change or a user's manual "clear trace" can reset
ui.points while a recorder history request is pending. The delayed response
then fills the new trace with the old points. V5 invalidates all pending
history requests whenever the trace is reset.
"""
from __future__ import annotations

import hashlib
import patch_live_tracking_v4 as prior

INSTALLED_V4_SHA="d55bcc0a5544ceed57aac2a3b722a165329aa27eb177fcfb518a3c031b76a198"
OLD_MARKER=prior.V4_MARKER
MARKER="// VIOMI_LIVE_CLEANING_VIEW_V5"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def one(source, before, after):
    require(source.count(before)==1,
            "Unexpected reviewed V4 code at "+before[:100])
    return source.replace(before,after,1)


def upgraded_suffix():
    """Only add a generation invalidation helper and use it at exact points."""
    s=prior.upgraded_suffix()
    s=one(s,OLD_MARKER,MARKER)
    s=one(s,
          '  function disconnect(card){',
          '''  // The recorder's awaited result checks ui.generation after the
  // request resolves. Advance it whenever any user/session/map event
  // deliberately invalidates existing XY history.
  function cancelHistory(ui){
    ++ui.generation;
    ui.points=[];
    ui.lastSample=0;
  }
  function disconnect(card){''')

    s=one(s,
          '''    if(geometry&&ui.geometry&&geometry!==ui.geometry){
      ui.points=[];
      ui.lastSample=0;
      ui.historyRequested=true;''',
          '''    if(geometry&&ui.geometry&&geometry!==ui.geometry){
      cancelHistory(ui);
      ui.historyRequested=true;''')
    s=one(s,
          '''    if(state==="cleaning"&&(!ui.lastVacuumState||
       !["cleaning","returning"].includes(ui.lastVacuumState))){
      ui.points=[];
      ui.lastSample=0;
      ui.historyRequested=false;''',
          '''    if(state==="cleaning"&&(!ui.lastVacuumState||
       !["cleaning","returning"].includes(ui.lastVacuumState))){
      cancelHistory(ui);
      ui.historyRequested=false;''')
    s=one(s,
          '''    reset.onclick=()=>{
      ui.points=[];
      ui.lastSample=0;
      ui.historyNote="Ślad od wyczyszczenia (lokalny)";''',
          '''    reset.onclick=()=>{
      cancelHistory(ui);
      ui.historyNote="Ślad od wyczyszczenia (lokalny)";''')

    # The existing V1->V4 history handler already prevents stale arrivals:
    # if(card._liveCleaningView!==ui||ui.generation!==generation)return;
    require(
        "if(card._liveCleaningView!==ui||ui.generation!==generation)return;" in s,
        "Expected V4 async history generation guard missing")
    return s


def patch(source:bytes):
    desired=upgraded_suffix().encode("utf-8")
    if MARKER.encode() in source:
        require(source.count(MARKER.encode())==1 and
                source.endswith(desired),
                "Unknown or modified deployed V5 source")
        return source
    require(hashlib.sha256(source).hexdigest()==INSTALLED_V4_SHA,
            "Installed V4 SHA-256 differs; refusing replacement")
    old=prior.upgraded_suffix().encode("utf-8")
    require(source.endswith(old) and
            source.count(OLD_MARKER.encode())==1 and
            MARKER.encode() not in source,
            "Expected one exact deployed V4 suffix")
    # The exact prefix is proven by comparing the full installed V4 checksum;
    # all native preview and Floor Control guards remain byte-for-byte intact.
    return source[:-len(old)]+desired

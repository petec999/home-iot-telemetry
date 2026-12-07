#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Minimal, safe HA MQTT status channel for a Viomi archival floor observation.

Only publishes an ALLOWLISTED, non-actionable observation already verified
by observe_floor_identity.py; never sends robot commands or modifies map files.
One-shot publisher does not schedule future executions, create SSH access,
publish secrets, use public web servers, or grant navigation permissions.

Discovery config is retained, but STATE IS NEVER RETAINED, and the MQTT
sensor expires after 180 seconds (Home Assistant restores remaining TTL).
"""
from __future__ import annotations

import json
import os
import time
import urllib.request

FORMAT="viomi-floor-archive-observation-v1"
TOPIC="home-iot-telemetry/viomi/v8/archive_advisory/v1/state"
ATTR_TOPIC="home-iot-telemetry/viomi/v8/archive_advisory/v1/attributes"
DISCOVERY="homeassistant/sensor/viomi_v8_archival_observation_v1/config"
ENTITY="sensor.viomi_archiwalny_kandydat_mapy"
TTL=180
SAFE_KEYS=("same_map_id","same_map_catalogue",
           "same_static_scheme_grid","stable_scheme_sections_qualified")


def require(ok,why):
    if not ok: raise ValueError(why)


def discovery():
    """Only creates a read-only diagnostic sensor, not an MQTT command entity."""
    return {
        "name":"Viomi — archiwalny kandydat mapy",
        "unique_id":"viomi_v8_archive_candidate_readonly_v1",
        "default_entity_id":ENTITY,
        "entity_category":"diagnostic",
        "icon":"mdi:layers-triple",
        "state_topic":TOPIC,
        "json_attributes_topic":ATTR_TOPIC,
        "expire_after":TTL,
        "qos":1,
    }


def sanitized(report, now=None):
    """Build NEW payload; never forward unrecognized future/raw report fields."""
    require(type(report) is dict,"Missing observation")
    require(report.get("format")==FORMAT and
            report.get("outcome")=="completed" and
            report.get("type")=="ARCHIVE_OBSERVATION_ONLY",
            "Wrong diagnostic format")
    for key in ("two_consistent_ssh_reads",):
        require(report.get(key) is True,"Unverified SSH capture")
    require(type(report.get("verified_archive_count")) is int and
            report["verified_archive_count"]==2,
            "Expected two independently verified archives")
    for key in ("private_raw_data_in_output","physical_floor_confirmed",
                "active_floor_confirmation","navigation_authorized",
                "restore_authorized","room_cleaning_authorized"):
        require(report.get(key) is False,"Source observation has action flags")
    for key in ("robot_commands","robot_file_writes","ha_config_writes"):
        require(type(report.get(key)) is int and report[key]==0,
                "Unexpected device/config writes")
    at=report.get("observed_at_epoch")
    now=int(time.time()) if now is None else now
    require(type(at) is int and type(now) is int and 0<=now-at<=TTL,
            "Observation stale or future-dated")
    candidate=report.get("archive_content_candidate")
    require(candidate in ("parter","pietro"),"Missing unique archived floor label")
    records=report.get("archived_floor_comparisons")
    require(type(records) is list and len(records)==2 and
            all(type(item) is dict for item in records) and
            {item.get("floor") for item in records}=={"parter","pietro"},
            "Invalid archived floor comparisons")
    checked=[]
    for f in ("parter","pietro"):
        item=next(x for x in records if x["floor"]==f)
        match=item.get("archive_content_candidate")
        require(type(match) is bool,"Invalid archive match flag")
        values={k:item.get(k) for k in SAFE_KEYS}
        require(all(type(v) is bool for v in values.values()),
                "Unrecognized archive evidence")
        require(match==(f==candidate) and
                (not match or all(values.values())) and
                (match or not all(values.values())),
                "Conflicting archive matches")
        pose=item.get("two_pose_section_changed")
        require(pose is None or type(pose) is bool,"Invalid position change")
        checked.append({"floor":f,**values,
                        "two_pose_section_changed":pose,
                        "archive_content_candidate":match})
    c=report.get("live_checkpoint")
    require(type(c) is dict and
            c.get("checkpoint_qualified_for_navigation") is False,
            "Unqualified or actionable checkpoint")
    changed=c.get("scheme_vs_finished_changed_cells")
    same=c.get("scheme_vs_finished_same_cells")
    pair=c.get("unfinished_pair_state")
    require(type(changed) is int and 0<=changed<=2_000_000 and
            type(same) is bool and same==(changed==0) and
            pair in ("absent","complete_pair"),
            "Unsafe or inconsistent SLAM comparison")
    return {
        "format":FORMAT,"type":"ARCHIVE_OBSERVATION_ONLY",
        "outcome":"completed","observed_at_epoch":at,
        "verified_archive_count":2,"two_consistent_ssh_reads":True,
        "archive_content_candidate":candidate,
        "archived_floor_comparisons":checked,
        "live_checkpoint":{
            "scheme_vs_finished_changed_cells":changed,
            "scheme_vs_finished_same_cells":same,
            "unfinished_pair_state":pair,
            "checkpoint_qualified_for_navigation":False,
        },
        "private_raw_data_in_output":False,
        "robot_commands":0,"robot_file_writes":0,"ha_config_writes":0,
        "physical_floor_confirmed":False,"active_floor_confirmation":False,
        "navigation_authorized":False,"restore_authorized":False,
        "room_cleaning_authorized":False,
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None


def publish(report, now=None, *, opener=None, token=None):
    """Write ONLY MQTT state through already authenticated Supervisor API."""
    allowed=sanitized(report,now)
    token=token if token is not None else os.environ.get("SUPERVISOR_TOKEN")
    require(type(token) is str and bool(token),"Supervisor token unavailable")
    encoded=json.dumps(allowed,sort_keys=True,ensure_ascii=True,
                       allow_nan=False,separators=(",",":"))
    require(len(encoded.encode())<=4096,"Diagnostic state exceeds bound")
    connector=opener if opener is not None else urllib.request.build_opener(NoRedirect())
    # Attributes BEFORE state: the sensor only becomes freshly available if
    # the complete allowlisted JSON reached the broker. Both are unretained.
    for topic,payload in ((ATTR_TOPIC,encoded),(TOPIC,"obserwacja")):
        req=urllib.request.Request(
            "http://supervisor/core/api/services/mqtt/publish",
            data=json.dumps({"topic":topic,"payload":payload,"qos":1,
                             "retain":False},separators=(",",":")).encode(),
            headers={"Authorization":"Bearer "+token,
                     "Content-Type":"application/json"},
            method="POST")
        with connector.open(req,timeout=15) as response:
            require(response.status in (200,201),"MQTT publish rejected")
            require(len(response.read(4097))<=4096,
                    "Oversize MQTT service response")
    return {"result":"published_readonly_advisory",
            "entity_id":ENTITY,"archive_content_candidate":allowed["archive_content_candidate"],
            "observed_at_epoch":allowed["observed_at_epoch"],"ttl_seconds":TTL,
            "state_retained":False,"robot_commands":0,"robot_map_file_writes":0,
            "floor_control_changed":False,"navigation_authorized":False}


def self_test():
    d=discovery()
    assert d["expire_after"]==180 and "command_topic" not in d
    assert "value_template" not in d and d["state_topic"]!=d["json_attributes_topic"]
    print("PASS: fixed no-command MQTT discovery and expiration")


if __name__=="__main__":
    self_test()

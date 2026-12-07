#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One-shot reviewed Viomi archival floor observation -> local HA MQTT sensor.

Must execute only as an individually approved, SHA-pinned bridge v4 plan.
- Calls the SAME read-only, strict observe_floor_identity.main, twice checking
  fresh docked HA state and performing two matched SSH READS.
- Does NOT write to Viomi, restore map data, send robot commands or restart HA.
- Publishes only sanitized diagnostic flags to the HA MQTT *sensor* state topic,
  no private poses, room names, map IDs, geometry or credentials.
- No automatic scheduling, no command_topic; expiry is handled by HA sensor.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import time

import mqtt_floor_advisory as channel
import observe_floor_identity as observer


def main():
    report_stream=io.StringIO()
    # Do not let the original machine-readable report leak as raw MQTT payload:
    # always process through a strict field allowlist.
    try:
        with contextlib.redirect_stdout(report_stream):
            code=observer.main()
        if code!=0:
            try:failure=json.loads(report_stream.getvalue())
            except (ValueError,TypeError):failure={}
            output={"outcome":"refused","failed_stage":str(failure.get("failed_stage","unknown"))[:56],
                    "robot_commands":0,"robot_file_writes":0,"ha_config_writes":0,
                    "published":False,"navigation_authorized":False}
            print(json.dumps(output,sort_keys=True))
            return 2
        report=json.loads(report_stream.getvalue())
        # Revalidate freshness, zero mutation flags and entire proof contract.
        result=channel.publish(report,now=int(time.time()))
    except (OSError,ValueError,TypeError,KeyError,RuntimeError) as error:
        # Never echo exception message; may contain private transport metadata.
        print(json.dumps({"outcome":"refused","failed_stage":"sanitization_or_mqtt",
                          "error_type":type(error).__name__,
                          "robot_commands":0,"robot_file_writes":0,
                          "published":False,"navigation_authorized":False}))
        return 2
    print(json.dumps({"outcome":"completed",**result},sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())

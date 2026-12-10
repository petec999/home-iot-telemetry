# SPDX-License-Identifier: Apache-2.0
"""Optional owner-local read-only Viomi rename preview WebSocket."""
from __future__ import annotations

import asyncio
from functools import partial
import time

import voluptuous as vol
from homeassistant.components import websocket_api

from . import native_mrpt
from .native_workspace_rename_service import safe_validate

DOMAIN="viomi_native_rename"
COMMAND=DOMAIN+"/validate"
CONFIG_SCHEMA=vol.Schema({vol.Optional(DOMAIN):vol.Any(None,vol.Schema({}))},
                         extra=vol.ALLOW_EXTRA)


async def async_setup(hass, config):
    """Explicit opt-in YAML, separate from the robot integration."""
    if DOMAIN not in config:
        return True
    if DOMAIN in hass.data:
        return True
    state={"busy":False,"next":0.0}
    config_dir=hass.config.path()
    media_dir="/media/viomi-native-preview"

    @websocket_api.websocket_command({
        vol.Required("type"):COMMAND,
        vol.Required("intent"):vol.All(str,vol.Length(min=1,max=4096)),
    })
    @websocket_api.async_response
    async def validate(hass,connection,msg):
        if not connection.user.is_admin:
            connection.send_error(msg["id"],"unauthorized","Administrator required")
            return
        if state["busy"] or time.monotonic()<state["next"]:
            connection.send_error(msg["id"],"busy","Preview validation busy")
            return
        state["busy"]=True
        state["next"]=time.monotonic()+1.0
        # Shield executor work against cancellation so disconnecting clients
        # cannot open another slot while the native decoder is still running.
        try:
            job=hass.async_add_executor_job(partial(safe_validate,msg["intent"],native_mrpt,
                config_dir=config_dir,media_dir=media_dir))
        except Exception:
            state["busy"]=False
            connection.send_error(msg["id"],"preview_failed","Preview unavailable")
            return
        def completed(future):
            state["busy"]=False
            if not future.cancelled():
                future.exception()
        job.add_done_callback(completed)
        try:
            result=await asyncio.shield(job)
        except Exception:
            connection.send_error(msg["id"],"preview_failed","Preview unavailable")
            return
        if result is None:
            connection.send_error(msg["id"],"unqualified_preview","Preview refused")
        else:
            connection.send_result(msg["id"],result)

    websocket_api.async_register_command(hass,validate)
    hass.data[DOMAIN]=state
    return True

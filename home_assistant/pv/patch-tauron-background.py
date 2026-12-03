#!/usr/bin/env python3
"""Patch Tauron AMIplus nonblocking startup and resumable history (v2.7.3 structure).
No HA Core changes. Audit by default; --apply backs up and patches source.
--restore PATH restores a previous source backup. Restart Core once after apply.
"""
import argparse
import base64
import hashlib
import json
import os
import pathlib
import socket
import struct
import sys
import time

HOST = "supervisor"
MARKER = "# LOCAL_PATCH_TAURON_BACKGROUND_V1"

def token():
    value = os.environ.get("SUPERVISOR_TOKEN")
    if not value:
        raise RuntimeError("Run inside HA Terminal & SSH (SUPERVISOR_TOKEN required)")
    return value

class WS:
    """Small standard-library RFC6455 client for the local Supervisor proxy."""
    def __init__(self):
        self.sock = socket.create_connection((HOST, 80), timeout=90)
        self.stream = self.sock.makefile("rb")
        key = base64.b64encode(os.urandom(16)).decode()
        headers = (
            "GET /core/websocket HTTP/1.1\r\nHost: supervisor\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + key + "\r\n\r\n"
        )
        self.sock.sendall(headers.encode())
        status = self.stream.readline().decode().strip()
        if not status.startswith("HTTP/1.1 101 "):
            self.close()
            raise RuntimeError("WebSocket handshake failed: " + status)
        response_headers = {}
        while True:
            line = self.stream.readline()
            if line == b"\r\n":
                break
            if not line:
                raise RuntimeError("Incomplete WebSocket handshake")
            k, _, v = line.decode().partition(":")
            response_headers[k.lower()] = v.strip()
        expected = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
        ).digest()).decode()
        if response_headers.get("sec-websocket-accept") != expected:
            raise RuntimeError("WebSocket handshake validation failed")
        first = self.recv_json()
        if first.get("type") == "auth_required":
            self.send_json({"type": "auth", "access_token": token()})
            first = self.recv_json()
        if first.get("type") != "auth_ok":
            raise RuntimeError("WebSocket authentication failed")
        self.request_id = 0

    def close(self):
        self.stream.close()
        self.sock.close()

    def exact(self, count):
        data = self.stream.read(count)
        if len(data) != count:
            raise RuntimeError("WebSocket connection closed")
        return data

    def send_frame(self, opcode, data):
        size = len(data)
        head = bytes([0x80 | opcode])
        if size < 126:
            head += bytes([0x80 | size])
        elif size <= 65535:
            head += bytes([0x80 | 126]) + struct.pack("!H", size)
        else:
            head += bytes([0x80 | 127]) + struct.pack("!Q", size)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def send_json(self, msg):
        self.send_frame(1, json.dumps(msg).encode())

    def recv_json(self):
        parts = bytearray()
        while True:
            first, second = self.exact(2)
            opcode = first & 0x0F
            size = second & 0x7F
            if size == 126:
                size = struct.unpack("!H", self.exact(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self.exact(8))[0]
            if size > 16 * 1024 * 1024:
                raise RuntimeError("WebSocket response too large")
            mask = self.exact(4) if second & 0x80 else None
            data = self.exact(size)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 9:
                self.send_frame(10, data)
                continue
            if opcode == 10:
                continue
            if opcode == 8:
                raise RuntimeError("WebSocket closed by HA")
            if opcode not in (0, 1):
                raise RuntimeError("Unexpected WebSocket frame")
            parts.extend(data)
            if first & 0x80:
                return json.loads(parts)

    def call(self, kind, **kwargs):
        self.request_id += 1
        rid = self.request_id
        self.send_json({"id": rid, "type": kind, **kwargs})
        while True:
            msg = self.recv_json()
            if msg.get("id") != rid:
                continue
            if msg.get("success") is not True:
                raise RuntimeError("WebSocket " + kind + " failed: " +
                                   str(msg.get("error", {}).get("code", "unknown")))
            return msg.get("result")


PATCHES = json.loads("{\"__init__.py\":[[\"from homeassistant.core import HomeAssistant\\n\",\"from homeassistant.core import HomeAssistant\\nfrom homeassistant.helpers import entity_registry as er\\n\"],[\"    meter_name = config_entry.data[CONF_METER_NAME]\\n    tariff = config_entry.data[CONF_TARIFF]\\n\",\"    meter_name = config_entry.data[CONF_METER_NAME]\\n    tariff = config_entry.data[CONF_TARIFF]\\n\\n    # Only one enabled config entry per account/meter may import data.\\n    candidates = [e for e in hass.config_entries.async_entries(DOMAIN)\\n                  if e.disabled_by is None and e.data.get(CONF_METER_ID) == meter_id\\n                  and e.data.get(CONF_USERNAME) == user]\\n    if len(candidates) > 1:\\n        registry = er.async_get(hass)\\n        primary = max(candidates, key=lambda e: (\\n            len(er.async_entries_for_config_entry(registry, e.entry_id)),\\n            -e.created_at.timestamp(), e.entry_id))\\n        if primary.entry_id != config_entry.entry_id:\\n            _LOGGER.warning(\\\"Duplicate Tauron meter configuration skipped\\\")\\n            return False\\n\"],[\"    await tauron_amiplus_update_coordinator.async_request_refresh()\\n    return True\",\"    config_entry.async_create_background_task(\\n        hass, tauron_amiplus_update_coordinator.async_request_refresh(),\\n        name=\\\"Tauron AMIplus initial refresh\\\", eager_start=False)\\n    return True\"],[\"    await hass.config_entries.async_unload_platforms(config_entry, PLATFORMS)\\n    return True\\n\\n\\nasync def async_reload_entry(hass, entry) -> None:\\n    \\\"\\\"\\\"Reload config entry.\\\"\\\"\\\"\\n    await async_unload_entry(hass, entry)\\n    await async_setup_entry(hass, entry)\",\"    return await hass.config_entries.async_unload_platforms(config_entry, PLATFORMS)\\n\\n\\nasync def async_reload_entry(hass, entry) -> None:\\n    \\\"\\\"\\\"Reload via HA so background tasks and listeners are cleaned up.\\\"\\\"\\\"\\n    await hass.config_entries.async_reload(entry.entry_id)\"]],\"sensor.py\":[[\"    async_add_entities(sensors, True)\",\"    async_add_entities(sensors, False)\"],[\"        dataset = data.generation if self._generation else data.consumption\\n        self._tariff = data.tariff\\n\",\"        dataset = data.generation if self._generation else data.consumption\\n        self._tariff = data.tariff\\n        if dataset is None:\\n            self._state = None\\n            self._params = {}\\n            self.async_write_ha_state()\\n            return\\n\"],[\"        elif self._sensor_type.endswith(CONST_CONFIGURABLE) and dataset.json_configurable_hourly is not None:\\n            self.update_values(dataset.json_configurable_hourly)\\n        self.async_write_ha_state()\",\"        elif self._sensor_type.endswith(CONST_CONFIGURABLE) and dataset.json_configurable_hourly is not None:\\n            self.update_values(dataset.json_configurable_hourly)\\n        else:\\n            # Missing history is unknown, not zero or a stale annual sum.\\n            self._state = None\\n            self._params = {}\\n        self.async_write_ha_state()\"]],\"config_flow.py\":[[\"                await self.hass.config_entries.async_reload(self.config_entry.entry_id)\\n                return output\",\"                # The config-entry update listener handles the reload.\\n                return output\"]],\"coordinator.py\":[[\"import datetime\\nimport logging\\n\",\"import asyncio\\nimport datetime\\nimport logging\\n\\nfrom aiohttp import ClientError\\n\"],[\"from homeassistant.helpers.update_coordinator import DataUpdateCoordinator\",\"from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed\"],[\"from .connector import TauronAmiplusConnector, TauronAmiplusRawData\",\"from .connector import TauronAmiplusConnector, TauronAmiplusRawData, PersistentDailyDataCache\"],[\"        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=DEFAULT_UPDATE_INTERVAL,\\n                         update_method=self.update_method)\",\"        entry = hass.config_entries.async_get_entry(config_entry_id)\\n        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry,\\n                         update_interval=DEFAULT_UPDATE_INTERVAL, update_method=self.update_method)\\n        self.operation_lock = asyncio.Lock()\\n        self.last_update_success = False\"],[\"        self.meter_id = meter_id\\n\",\"        if entry is not None:\\n            self.connector._cache = PersistentDailyDataCache(meter_id, hass, config_entry_id)\\n        self.meter_id = meter_id\\n\"],[\"    async def update_method(self) -> TauronAmiplusRawData:\\n        self.log(\\\"Starting data update\\\")\\n        data = await self._update()\\n        self.log(\\\"Downloaded all data\\\")\\n        if data is not None and self.store_statistics:\\n            self.log(\\\"Starting statistics update\\\")\\n            await self.generate_statistics(data)\\n            self.log(\\\"Updated all statistics\\\")\\n        return data\\n\\n\",\"    async def update_method(self) -> TauronAmiplusRawData:\\n        async with self.operation_lock:\\n            self.update_interval = DEFAULT_UPDATE_INTERVAL\\n            basic = None\\n            def publish_basic(data):\\n                nonlocal basic\\n                basic = data\\n                if self.data is None:\\n                    self.async_set_updated_data(data)\\n                    _LOGGER.info(\\\"Tauron: basic readings available; importing history\\\")\\n            try:\\n                try:\\n                    data = await self.connector.get_raw_data(publish_basic=publish_basic)\\n                except (TimeoutError, ClientError, UpdateFailed) as err:\\n                    retry = max(600, getattr(err, \\\"retry_after\\\", None) or 0)\\n                    self.update_interval = datetime.timedelta(seconds=retry)\\n                    if basic is None:\\n                        raise UpdateFailed(\\\"Tauron request interrupted; retry scheduled\\\", retry_after=retry) from err\\n                    _LOGGER.warning(\\\"Tauron history interrupted (%s); retry scheduled; basic data retained\\\", type(err).__name__)\\n                    return basic\\n                self.async_set_updated_data(data)\\n                _LOGGER.info(\\\"Tauron: sensor history downloaded\\\")\\n                if data is not None and self.store_statistics:\\n                    try:\\n                        await self.generate_statistics(data)\\n                    except (TimeoutError, ClientError, UpdateFailed) as err:\\n                        retry = max(600, getattr(err, \\\"retry_after\\\", None) or 0)\\n                        self.update_interval = datetime.timedelta(seconds=retry)\\n                        _LOGGER.warning(\\\"Tauron statistics interrupted (%s); retry scheduled\\\", type(err).__name__)\\n                    except Exception:\\n                        _LOGGER.exception(\\\"Tauron statistics import failed; sensor values retained\\\")\\n                    else:\\n                        _LOGGER.info(\\\"Tauron: statistics import complete\\\")\\n                return data\\n            finally:\\n                cache = self.connector._cache\\n                if isinstance(cache, PersistentDailyDataCache):\\n                    await cache.async_checkpoint(force=True)\\n\\n\"]],\"connector.py\":[[\"import datetime\\nimport logging\\n\",\"import asyncio\\nimport copy\\nimport datetime\\nimport logging\\nimport math\\n\"],[\"from aiohttp import ClientSession\",\"from aiohttp import ClientSession, ClientTimeout\"],[\"from homeassistant.helpers.storage import Store\",\"from homeassistant.helpers.storage import Store\\nfrom homeassistant.helpers.update_coordinator import UpdateFailed\"],[\"    async def get_raw_data(self) -> TauronAmiplusRawData:\\n        data = TauronAmiplusRawData()\\n        # data.payments = await self.get_moj_tauron()\\n        data.tariff = await self.login()\\n        generation_max_cache = datetime.datetime.now()\\n        data.consumption, consumption_max_cache = await self.get_data_set(generation=False)\\n        if self._show_generation or self._show_balanced:\\n            data.generation, generation_max_cache = await self.get_data_set(generation=True)\\n        else:\\n            data.generation = TauronAmiplusDataSet()\\n        self._cache.delete_older_than(min(consumption_max_cache, generation_max_cache))\\n        return data\\n\\n    async def get_data_set(self, generation) -> Tuple[TauronAmiplusDataSet, datetime.datetime]:\\n        dataset = TauronAmiplusDataSet()\\n        dataset.json_reading = await self.get_reading(generation)\\n        dataset.json_daily, dataset.daily_date = await self.get_values_daily(generation)\\n        dataset.json_monthly = await self.get_values_monthly(generation)\\n        dataset.json_yearly = await self.get_values_yearly(generation)\\n\",\"    async def get_raw_data(self, publish_basic=None) -> TauronAmiplusRawData:\\n        if isinstance(self._cache, PersistentDailyDataCache):\\n            await self._cache.async_prepare()\\n        data = TauronAmiplusRawData()\\n        data.tariff = await self.login()\\n        data.consumption = await self.get_basic_data_set(False)\\n        include_generation = self._show_generation or self._show_balanced\\n        data.generation = (await self.get_basic_data_set(True)\\n                           if include_generation else TauronAmiplusDataSet())\\n        if publish_basic is not None:\\n            publish_basic(copy.deepcopy(data))\\n        consumption_max_cache = await self.get_history_data_set(data.consumption, False)\\n        generation_max_cache = datetime.datetime.now()\\n        if include_generation:\\n            generation_max_cache = await self.get_history_data_set(data.generation, True)\\n        self._cache.delete_older_than(min(consumption_max_cache, generation_max_cache))\\n        return data\\n\\n    async def get_data_set(self, generation) -> Tuple[TauronAmiplusDataSet, datetime.datetime]:\\n        dataset = await self.get_basic_data_set(generation)\\n        return dataset, await self.get_history_data_set(dataset, generation)\\n\\n    async def get_basic_data_set(self, generation) -> TauronAmiplusDataSet:\\n        dataset = TauronAmiplusDataSet()\\n        dataset.json_reading = await self.get_reading(generation)\\n        dataset.json_daily, dataset.daily_date = await self.get_values_daily(generation)\\n        dataset.json_monthly = await self.get_values_monthly(generation)\\n        dataset.json_yearly = await self.get_values_yearly(generation)\\n        return dataset\\n\\n    async def get_history_data_set(self, dataset, generation) -> datetime.datetime:\\n\"],[\"        return dataset, cache_max\\n\",\"        return cache_max\\n\"],[\"            potential_max = end - datetime.timedelta(days=2)\",\"            potential_max = start - datetime.timedelta(days=2)\"],[\"        session = async_create_clientsession(self._hass)\\n\",\"        session = async_create_clientsession(self._hass, timeout=ClientTimeout(total=60, connect=15))\\n\"],[\"            session_to_return = async_create_clientsession(self._hass)\\n\",\"            session_to_return = async_create_clientsession(self._hass, timeout=ClientTimeout(total=60, connect=15))\\n\"],[\"    def clear_cache(self) -> None:\\n        self._cache.clear()\",\"    async def clear_cache(self) -> None:\\n        self._cache.clear()\\n        if isinstance(self._cache, PersistentDailyDataCache):\\n            await self._cache.async_checkpoint(force=True)\"],[\"        self.log(f\\\"Downloading daily data for day: {day_str}, generation: {generation}\\\")\\n        values = await self.get_chart_values(payload)\",\"        self.log(f\\\"Downloading daily data for day: {day_str}, generation: {generation}\\\")\\n        await asyncio.sleep(0.5)\\n        values = await self.get_chart_values(payload)\"],[\"            self.log(f\\\"Downloaded daily data for day: {day_str}, generation: {generation}\\\")\\n            return values\",\"            if isinstance(self._cache, PersistentDailyDataCache):\\n                await self._cache.async_checkpoint()\\n            self.log(f\\\"Downloaded daily data for day: {day_str}, generation: {generation}\\\")\\n            return values\"],[\"        if response.status == 200 and response_text.startswith('{\\\"success\\\":true'):\\n\",\"        if response.status == 429:\\n            raise UpdateFailed('Tauron rate limit', retry_after=1800)\\n        if response.status >= 500:\\n            raise UpdateFailed('Tauron server unavailable', retry_after=600)\\n        if response.status == 200 and response_text.startswith('{\\\"success\\\":true'):\\n\"],[\"        if \\\"Przekroczono maksymalną liczbę logowań.\\\" in response_text:\\n            self.log(\\\"Too many login attempts\\\")\\n            raise Exception(\\\"Too many login attempts\\\")\",\"        if \\\"Przekroczono maksymalną liczbę logowań.\\\" in response_text:\\n            raise UpdateFailed('Tauron login limit; no immediate retry', retry_after=3600)\"],[\"        if \\\"Przekroczono maksymalną liczbę logowań.\\\" in login_response_text:\\n            self.log(\\\"Too many login attempts\\\")\\n            raise Exception(\\\"Too many login attempts\\\")\",\"        if \\\"Przekroczono maksymalną liczbę logowań.\\\" in login_response_text:\\n            raise UpdateFailed('Tauron login limit; no immediate retry', retry_after=3600)\"],[\"    @staticmethod\\n    def _format_date(date):\\n        return date.strftime(\\\"%Y-%m-%d\\\")\\n\\n    def log(self, msg):\\n        _LOGGER.debug(f\\\"[{self._meter_id}]: {msg}\\\")\\n\",\"    @staticmethod\\n    def _format_date(date):\\n        return date.strftime(\\\"%Y-%m-%d\\\")\\n\\n    def log(self, msg):\\n        _LOGGER.debug(f\\\"[{self._meter_id}]: {msg}\\\")\\n\\n\\nclass PersistentDailyDataCache(DailyDataCache):\\n    \\\"\\\"\\\"Checkpoint only complete, mature days, without credentials or sessions.\\\"\\\"\\\"\\n\\n    def __init__(self, meter_id, hass, entry_id):\\n        super().__init__(meter_id)\\n        self._store = Store(hass, 1, f\\\"tauron_amiplus_history_{entry_id}\\\",\\n                            private=True, atomic_writes=True)\\n        self._loaded = False\\n        self._dirty = 0\\n\\n    @staticmethod\\n    def _mature(key):\\n        try:\\n            return datetime.date.fromisoformat(key) <= datetime.date.today() - datetime.timedelta(days=3)\\n        except (ValueError, TypeError):\\n            return False\\n\\n    @staticmethod\\n    def _complete(key, value):\\n        try:\\n            data = value[\\\"data\\\"]\\n            rows = data[\\\"allData\\\"]\\n            if not isinstance(rows, list) or len(rows) not in (23, 24, 25):\\n                return False\\n            if not isinstance(data[\\\"zones\\\"], dict) or not isinstance(data[\\\"zonesName\\\"], dict):\\n                return False\\n            if not math.isfinite(float(data[\\\"sum\\\"])):\\n                return False\\n            return all(row.get(\\\"Date\\\") == key and row.get(\\\"Status\\\") is not None\\n                       and math.isfinite(float(row[\\\"EC\\\"])) and float(row[\\\"EC\\\"]) >= 0\\n                       for row in rows)\\n        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):\\n            return False\\n\\n    async def async_prepare(self):\\n        if not self._loaded:\\n            try:\\n                data = await self._store.async_load()\\n                if isinstance(data, dict) and data.get(\\\"meter\\\") == self._meter_id:\\n                    for key, target in ((\\\"consumption\\\", self._consumption_data),\\n                                        (\\\"generation\\\", self._generation_data)):\\n                        saved = data.get(key, {})\\n                        if isinstance(saved, dict):\\n                            target.update({k:v for k,v in saved.items()\\n                                           if self._mature(k) and self._complete(k,v)})\\n                _LOGGER.info(\\\"Tauron: resumed cache (%d import days, %d export days)\\\",\\n                             len(self._consumption_data), len(self._generation_data))\\n            except Exception:\\n                _LOGGER.warning(\\\"Tauron persistent cache could not be loaded; continuing in memory\\\")\\n            self._loaded = True\\n        for table in (self._consumption_data, self._generation_data):\\n            for key in list(table):\\n                if not self._mature(key):\\n                    del table[key]\\n\\n    def add_value(self, date, generation, value):\\n        key = self._format_date(date)\\n        if not self._complete(key, value):\\n            return\\n        old = self.get_value(date, generation)\\n        super().add_value(date, generation, value)\\n        if self._mature(key) and old != value:\\n            self._dirty += 1\\n\\n    def delete_older_than(self, date):\\n        cutoff = min(date.date(), datetime.date.today() - datetime.timedelta(days=400)).isoformat()\\n        for table in (self._consumption_data, self._generation_data):\\n            for key in list(table):\\n                if key < cutoff:\\n                    del table[key]\\n                    self._dirty += 1\\n\\n    def clear(self):\\n        super().clear()\\n        self._loaded = True\\n        self._dirty += 1\\n\\n    async def async_checkpoint(self, force=False):\\n        if not self._dirty or (not force and self._dirty < 14):\\n            return\\n        snapshot = {\\\"meter\\\": self._meter_id,\\n                    \\\"consumption\\\": {k:v for k,v in self._consumption_data.items() if self._mature(k)},\\n                    \\\"generation\\\": {k:v for k,v in self._generation_data.items() if self._mature(k)}}\\n        try:\\n            await self._store.async_save(snapshot)\\n        except Exception:\\n            _LOGGER.warning(\\\"Tauron history checkpoint could not be saved\\\")\\n            return\\n        self._dirty = 0\\n        _LOGGER.info(\\\"Tauron: history checkpoint (%d import days, %d export days)\\\",\\n                     len(snapshot[\\\"consumption\\\"]), len(snapshot[\\\"generation\\\"]))\\n\"]],\"services.py\":[[\"from homeassistant.helpers import device_registry as dr\\n\",\"from homeassistant.helpers import device_registry as dr\\nfrom homeassistant.config_entries import ConfigEntryState\\nfrom homeassistant.exceptions import HomeAssistantError\\n\"],[\"class DownloadStatisticsService:\",\"def loaded_entry(hass, device):\\n    if device is None:\\n        raise HomeAssistantError(\\\"Tauron device not found\\\")\\n    entries = [hass.config_entries.async_get_entry(i) for i in device.config_entries]\\n    entries = [e for e in entries if e is not None and e.domain == DOMAIN and e.state == ConfigEntryState.LOADED]\\n    if len(entries) != 1:\\n        raise HomeAssistantError(\\\"Expected exactly one loaded Tauron entry\\\")\\n    return entries[0]\\n\\n\\nclass DownloadStatisticsService:\"],[\"        [config_entry_id, *_] = device.config_entries\\n        config_entry = self._hass.config_entries.async_get_entry(config_entry_id)\\n        await TauronAmiplusStatisticsUpdater.manually_update(self._hass, start_date, config_entry)\",\"        config_entry = loaded_entry(self._hass, device)\\n        lock = config_entry.runtime_data.coordinator.operation_lock\\n        if lock.locked():\\n            raise HomeAssistantError(\\\"Tauron history import already in progress\\\")\\n        async with lock:\\n            await TauronAmiplusStatisticsUpdater.manually_update(self._hass, start_date, config_entry)\"],[\"        [config_entry_id, *_] = device.config_entries\\n        config_entry: TauronAmiplusConfigEntry = self._hass.config_entries.async_get_entry(config_entry_id)\\n        config_entry.runtime_data.coordinator.connector.clear_cache()\",\"        config_entry = loaded_entry(self._hass, device)\\n        coordinator = config_entry.runtime_data.coordinator\\n        if coordinator.operation_lock.locked():\\n            raise HomeAssistantError(\\\"Cannot clear cache during an import\\\")\\n        async with coordinator.operation_lock:\\n            await coordinator.connector.clear_cache()\"]]}")

def root_dir():
    for root in (pathlib.Path("/config"), pathlib.Path("/homeassistant")):
        if (root/"custom_components/tauron_amiplus/manifest.json").is_file():
            return root
    raise RuntimeError("Installed Tauron AMIplus directory not found")

def plan(component):
    manifest = json.loads((component/"manifest.json").read_text())
    if manifest.get("domain") != "tauron_amiplus":
        raise RuntimeError("Not a Tauron AMIplus installation")
    print("Installed version:", manifest.get("version","unknown"))
    result = {}
    for filename, operations in PATCHES.items():
        path = component/filename
        before = path.read_text()
        if MARKER in before:
            compile(before,str(path),"exec")
            print("Already patched:",filename)
            continue
        after = before
        for old,new in operations:
            if after.count(old) != 1:
                raise RuntimeError("Incompatible or modified version: "+filename+
                                   ". No files have been changed.")
            after = after.replace(old,new,1)
        after += "\n"+MARKER+"\n"
        compile(after,str(path),"exec")
        result[filename] = (before,after)
        print("Validated patch:",filename)
    return result

def duplicate_plan(root):
    entries = json.loads((root/".storage/core.config_entries").read_text())["data"]["entries"]
    entities = json.loads((root/".storage/core.entity_registry").read_text())["data"]["entities"]
    groups = {}
    for e in entries:
        d=e.get("data",{})
        if e.get("domain")=="tauron_amiplus" and not e.get("disabled_by"):
            groups.setdefault((d.get("username"),d.get("energy_meter_id")),[]).append(e)
    result=[]
    for (account,meter),group in groups.items():
        if not account or not meter or len(group)<2:
            continue
        counts={e["entry_id"]:sum(r.get("config_entry_id")==e["entry_id"] for r in entities) for e in group}
        owners=[k for k,v in counts.items() if v>0]
        if len(owners)!=1:
            print("Duplicate owner ambiguous; runtime guard will prevent parallel imports")
            continue
        for e in group:
            eid=e["entry_id"]
            if eid!=owners[0] and counts[eid]==0:
                result.append(eid)
                print("Confirmed unused duplicate:",eid[-4:])
    return result

def disable_duplicates(ids):
    if not ids:
        return
    ws=None
    try:
        ws=WS()
        live=ws.call("config_entries/get",domain="tauron_amiplus")
        for eid in ids:
            record=next((x for x in live if x.get("entry_id")==eid),{})
            if record.get("disabled_by"):
                continue
            if record.get("state") not in ("setup_error","not_loaded","setup_retry"):
                print("SKIP duplicate with active or unknown state:",eid[-4:])
                continue
            ws.call("config_entries/disable",entry_id=eid,disabled_by="user")
            after=ws.call("config_entries/get",domain="tauron_amiplus")
            status=next((x for x in after if x.get("entry_id")==eid),{})
            print("Duplicate",eid[-4:],"disabled:",status.get("disabled_by")=="user")
    except Exception as exc:
        print("WARNING: duplicate disable not confirmed:",type(exc).__name__)
        print("Disable the unused Tauron entry manually if necessary; runtime guard installed.")
    finally:
        if ws is not None:
            ws.close()

def atomic_write(path,content):
    tmp=path.with_name(path.name+".tauron-patch-tmp")
    try:
        tmp.write_text(content)
        os.chmod(tmp,path.stat().st_mode & 0o777)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def apply(root,component,changes,ids):
    if changes:
        folder=root/"tauron-patch-backups"
        folder.mkdir(mode=0o700,exist_ok=True)
        backup=folder/("background-"+str(time.time_ns()))
        backup.mkdir(mode=0o700)
        for name,(before,_) in changes.items():
            (backup/name).write_text(before)
            os.chmod(backup/name,0o600)
        print("Backup:",backup)
        written=[]
        try:
            for name,(before,after) in changes.items():
                path=component/name
                if path.read_text()!=before:
                    raise RuntimeError("Source changed concurrently: "+name)
                atomic_write(path,after)
                written.append(name)
            for name,(_,after) in changes.items():
                if (component/name).read_text()!=after:
                    raise RuntimeError("Patch verification failed: "+name)
        except Exception:
            for name in reversed(written):
                atomic_write(component/name,(backup/name).read_text())
            raise
    disable_duplicates(ids)
    print("PASS: source patch validated and installed. No HA Core files or energy statistics changed.")
    print("Restart HA Core once to load the new Python modules.")

def restore(root,component,backup):
    folder=(root/"tauron-patch-backups").resolve()
    backup=pathlib.Path(backup).resolve()
    if backup.parent!=folder or not backup.name.startswith("background-"):
        raise RuntimeError("Choose a backup directory printed by this installer")
    changes={}
    for name in PATCHES:
        f=backup/name
        if f.is_file():
            s=f.read_text()
            compile(s,str(f),"exec")
            changes[name]=s
    if not changes:
        raise RuntimeError("No backed-up source files")
    for name,s in changes.items():
        atomic_write(component/name,s)
    print("Restored source files. Restart HA Core. Duplicate entries remain disabled.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--restore")
    args=parser.parse_args()
    root=root_dir()
    component=root/"custom_components/tauron_amiplus"
    if args.restore:
        restore(root,component,args.restore)
        return
    changes=plan(component)
    ids=duplicate_plan(root)
    if args.apply:
        apply(root,component,changes,ids)
    else:
        print("AUDIT ONLY. Re-run with --apply.")

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:",str(exc),file=sys.stderr)
        sys.exit(1)

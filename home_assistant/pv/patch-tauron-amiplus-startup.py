#!/usr/bin/env python3
"""Version-guarded startup and persistent history fix for Tauron AMIplus v2.7.3."""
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
import urllib.error
import urllib.request

HOST = "supervisor"
BASE = "http://supervisor/core/api"

def token():
    value = os.environ.get("SUPERVISOR_TOKEN")
    if not value:
        raise RuntimeError("Run in HA Terminal & SSH (SUPERVISOR_TOKEN required)")
    return value

def api(path, body=None, method=None, missing_ok=False):
    req = urllib.request.Request(
        BASE + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"},
        method=method or ("GET" if body is None else "POST"),
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            raw = response.read().decode()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        if missing_ok and exc.code == 404:
            return None
        raise RuntimeError("HA REST " + path + ": HTTP " + str(exc.code)) from None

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



import ast
import shutil
import tempfile

VERSION = "2.7.3"
HASHES = {
    "__init__.py": "4570b76385a016be822f7050e7ee4ac8b9e9eb87",
    "sensor.py": "84cc62c57e2afd2c137579282870279e40c3d37e",
    "coordinator.py": "41f4af14d9a33293ea68dee7135ee487cefbb672",
    "connector.py": "c64ba980f97459834893b836863498f0e30d7681",
    "config_flow.py": "c33ca8cf1bf6267e0a75608011683dad7e468fb8",
}
MARKER = "# LOCAL PATCH: nonblocking history v1"
TARGET_DOMAIN = "tauron_amiplus"

def replace_once(s, before, after):
    if s.count(before) != 1:
        raise RuntimeError("Unexpected upstream source: " + before[:90])
    return s.replace(before,after,1)

def replace_block(s, begin, end, new):
    if s.count(begin)!=1:
        raise RuntimeError("Unexpected method: "+begin)
    a=s.index(begin)
    b=s.index(end,a+len(begin))
    return s[:a]+new+s[b:]

def patch_init(s):
    s=replace_once(s,
        "    await tauron_amiplus_update_coordinator.async_request_refresh()\n",
        """    # Fetch data after entity registration, not inside the setup deadline.
    config_entry.async_create_background_task(
        hass, tauron_amiplus_update_coordinator.async_request_refresh(),
        "Tauron AMIplus initial history", eager_start=False,
    )
""")
    s=replace_once(s,
        "    await async_unload_entry(hass, entry)\n    await async_setup_entry(hass, entry)\n",
        "    await hass.config_entries.async_reload(entry.entry_id)\n")
    s=replace_once(s,
        "    await hass.config_entries.async_unload_platforms(config_entry, PLATFORMS)\n    return True\n",
        "    return await hass.config_entries.async_unload_platforms(config_entry, PLATFORMS)\n")
    return s

def patch_sensor(s):
    return replace_once(s,"    async_add_entities(sensors, True)\n",
                           "    async_add_entities(sensors, False)\n")

def patch_options(s):
    # The registered update listener already reloads the config entry.
    return replace_once(s,"                await self.hass.config_entries.async_reload(self.config_entry.entry_id)\n","")

COORDINATOR_METHODS = '''    def _publish_basic(self, data):
        # The refresh is already running. Do not schedule another refresh here.
        if self.data is None or not self.last_update_success:
            self.data = copy.deepcopy(data)
            self.last_update_success = True
            self.async_update_listeners()
            _LOGGER.info("Tauron: basic readings available; fetching history")

    async def update_method(self) -> TauronAmiplusRawData:
        async with self._history_lock:
            self.update_interval = DEFAULT_UPDATE_INTERVAL
            try:
                data = await self.connector.get_raw_data(on_basic=self._publish_basic)
                if self.connector._history_error is not None:
                    # Do not publish a partially assembled long-range aggregate.
                    delay = max(3600, getattr(self.connector._history_error, "retry_after", 0) or 0)
                    self.update_interval = datetime.timedelta(seconds=delay)
                    _LOGGER.warning("Tauron: basic readings available; history deferred (%s)",
                                    type(self.connector._history_error).__name__)
                    return data
                if data is not None and self.store_statistics:
                    try:
                        await self.generate_statistics(data)
                    except ConfigEntryAuthFailed:
                        raise
                    except Exception as err:
                        # Keep valid sensor readings when the optional import fails.
                        self.update_interval = datetime.timedelta(
                            seconds=max(3600, getattr(err, "retry_after", 0) or 0))
                        _LOGGER.warning("Tauron: statistics deferred (%s)", type(err).__name__)
                _LOGGER.info("Tauron: refresh finished")
                return data
            finally:
                await self.connector._flush_history_cache()

'''
def patch_coordinator(s):
    s=replace_once(s,"import datetime\n","import asyncio\nimport copy\nimport datetime\n")
    s=replace_once(s,"from homeassistant.core import HomeAssistant\n",
        "from homeassistant.core import HomeAssistant\nfrom homeassistant.exceptions import ConfigEntryAuthFailed\n")
    s=replace_once(s,"                                                show_configurable_date)\n",
        "                                                show_configurable_date, persist_history=True)\n")
    s=replace_once(s,"        self.store_statistics = store_statistics\n",
        "        self.store_statistics = store_statistics\n        self._history_lock = asyncio.Lock()\n")
    s=replace_block(s,"    async def update_method(","    async def generate_statistics(",COORDINATOR_METHODS)
    return s

CACHE_METHODS = '''    @staticmethod
    def _old_enough(day):
        return day.date() <= datetime.date.today() - datetime.timedelta(days=3)

    @staticmethod
    def _complete_day(day, value):
        # DST-aware completeness. Never persist an empty or partial day.
        try:
            date = day.date()
            zone = ZoneInfo("Europe/Warsaw")
            start = datetime.datetime.combine(date, datetime.time(), zone)
            end = start + datetime.timedelta(days=1)
            hours = round((end.timestamp()-start.timestamp())/3600)
            d = value["data"]
            rows = d["allData"]
            if len(rows) != hours or not isinstance(d["zones"],dict) or not isinstance(d["zonesName"],dict):
                return False
            if not math.isfinite(float(d["sum"])) or float(d["sum"]) < 0:
                return False
            return all(r["Date"]==date.isoformat() and r["Status"] is not None
                       and math.isfinite(float(r["EC"])) and float(r["EC"])>=0
                       and r.get("Zone") is not None for r in rows)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            return False

    def _cache_cutoff(self):
        cutoff = datetime.date.today()-datetime.timedelta(days=400)
        if self._show_configurable and self._show_configurable_date is not None:
            cutoff = min(cutoff, self._show_configurable_date)
        return cutoff

    async def _load_history_cache(self):
        if self._history_loaded:
            return
        self._history_loaded = True
        if self._history_store is None:
            return
        try:
            saved = await self._history_store.async_load()
            if not isinstance(saved,dict):
                return
            cutoff = self._cache_cutoff()
            count = 0
            for generation,key in ((False,"consumption"),(True,"generation")):
                days = saved.get(key,{})
                if not isinstance(days,dict):
                    continue
                for date_str,value in days.items():
                    try:
                        day = datetime.datetime.fromisoformat(date_str)
                    except (ValueError,TypeError):
                        continue
                    if day.date()>=cutoff and self._old_enough(day) and self._complete_day(day,value):
                        self._cache.add_value(day,generation,value)
                        count += 1
            _LOGGER.info("Tauron: restored %s complete days from history cache",count)
        except Exception as err:
            _LOGGER.warning("Tauron: history cache load failed (%s)",type(err).__name__)

    def _history_snapshot(self):
        cutoff = self._cache_cutoff().isoformat()
        return {
            "consumption": {k:v for k,v in self._cache._consumption_data.items() if k>=cutoff},
            "generation": {k:v for k,v in self._cache._generation_data.items() if k>=cutoff},
        }

    async def _flush_history_cache(self):
        if self._history_store is None or not self._history_dirty:
            return
        try:
            snapshot = self._history_snapshot()
            await self._history_store.async_save(snapshot)
            self._history_dirty = 0
            _LOGGER.info("Tauron: history checkpoint saved (%s consumption, %s generation days)",
                         len(snapshot["consumption"]),len(snapshot["generation"]))
        except Exception as err:
            _LOGGER.warning("Tauron: history checkpoint failed (%s)",type(err).__name__)

    async def get_raw_data(self, on_basic=None) -> TauronAmiplusRawData:
        await self._load_history_cache()
        self._history_error = None
        data = TauronAmiplusRawData()
        data.tariff = await self.login()
        include_generation = self._show_generation or self._show_balanced
        data.consumption = await self._basic_data_set(False)
        data.generation = await self._basic_data_set(True) if include_generation else TauronAmiplusDataSet()
        # Copy to avoid mutating a published snapshot during the long import.
        basic = copy.deepcopy(data)
        if on_basic is not None:
            on_basic(basic)
        try:
            await self._fill_history(data.consumption,False)
            if include_generation:
                await self._fill_history(data.generation,True)
            return data
        except ConfigEntryAuthFailed:
            raise
        except Exception as err:
            if on_basic is None:
                # The manual statistics service must never silently import partial history.
                raise
            self._history_error = err
            return basic
        finally:
            await self._flush_history_cache()

    async def _basic_data_set(self,generation):
        dataset = TauronAmiplusDataSet()
        dataset.json_reading = await self.get_reading(generation)
        dataset.json_daily, dataset.daily_date = await self.get_values_daily(generation)
        dataset.json_monthly = await self.get_values_monthly(generation)
        dataset.json_yearly = await self.get_values_yearly(generation)
        return dataset

    async def _fill_history(self,dataset,generation):
        dataset.json_month_hourly = await self.get_values_month_hourly(generation)
        dataset.json_last_30_days_hourly = await self.get_values_last_30_days_hourly(generation)
        now = datetime.datetime.now()
        if self._show_12_months:
            dataset.json_last_12_months_hourly = await self.get_values_12_months_hourly(generation)
        if self._show_balanced_yearly:
            dataset.json_year_hourly = await self.get_values_year_hourly(generation)
        if self._show_configurable and self._show_configurable_date is not None:
            start = datetime.datetime.combine(self._show_configurable_date,now.time())
            dataset.json_configurable_hourly = await self.get_raw_values_daily_for_range(start,now,generation)

    async def get_data_set(self,generation):
        # Retain the upstream method signature for callers outside this module.
        data = await self._basic_data_set(generation)
        await self._fill_history(data,generation)
        return data,datetime.datetime.combine(self._cache_cutoff(),datetime.time())

'''
def patch_connector(s):
    s=replace_once(s,"import datetime\n","import asyncio\nimport copy\nimport datetime\nimport math\nfrom zoneinfo import ZoneInfo\n")
    s=replace_once(s,"from aiohttp import ClientSession\n","from aiohttp import ClientSession, ClientTimeout, ClientConnectionError\n")
    s=replace_once(s,"from homeassistant.helpers.storage import Store\n","from homeassistant.helpers.storage import Store\nfrom homeassistant.helpers.update_coordinator import UpdateFailed\n")
    s=replace_once(s,"        show_configurable_date: datetime.date = None,\n",
        "        show_configurable_date: datetime.date = None,\n        persist_history: bool = False,\n")
    s=replace_once(s,"        self._storage_key = f\"{STORAGE_KEY_PREFIX}_{config_entry_id}\" if config_entry_id is not None else None\n",
        """        self._storage_key = f"{STORAGE_KEY_PREFIX}_{config_entry_id}" if config_entry_id is not None else None
        self._history_store = (Store(hass,1,f"tauron_amiplus_history_{config_entry_id}")
                               if persist_history and hass is not None and config_entry_id else None)
        self._history_dirty = 0
        self._history_loaded = False
        self._history_error = None
""")
    s=replace_block(s,"    async def get_raw_data(","    async def login_service(",CACHE_METHODS)
    if s.count("async_create_clientsession(self._hass)") != 2:
        raise RuntimeError("Unexpected session construction")
    s=s.replace("async_create_clientsession(self._hass)","async_create_clientsession(self._hass, timeout=ClientTimeout(total=60))")
    s=replace_once(s,"        cached_data = self._cache.get_value(day, generation)\n",
        "        cached_data = self._cache.get_value(day, generation) if self._old_enough(day) else None\n")
    s=replace_once(s,'        self.log(f"Downloading daily data for day: {day_str}, generation: {generation}")\n        values = await self.get_chart_values(payload)\n        if values is not None:\n',
        """        self.log(f"Downloading daily data for day: {day_str}, generation: {generation}")
        # Sequential and deliberately paced. Retry only one transient transport failure.
        await asyncio.sleep(0.5)
        try:
            values = await self.get_chart_values(payload)
        except (TimeoutError,ClientConnectionError):
            await asyncio.sleep(10)
            values = await self.get_chart_values(payload)
        if values is not None:
""")
    s=replace_once(s,
        "            if all(self.contains_data(a) for a in values[\"data\"][\"allData\"]):\n                self._cache.add_value(day, generation, values)\n",
        """            if self._old_enough(day) and self._complete_day(day,values):
                self._cache.add_value(day,generation,values)
                if self._history_store is not None:
                    self._history_dirty += 1
                    if self._history_dirty >= 20:
                        await self._flush_history_cache()
""")
    s=replace_once(s,
        "            raise Exception(\"Too many login attempts\")\n        if response.status == 200",
        """            raise UpdateFailed("Tauron login limit",retry_after=30600)
        if response.status == 429:
            raise UpdateFailed("Tauron rate limit",retry_after=30600)
        if response.status >= 500:
            raise UpdateFailed(f"Tauron HTTP {response.status}",retry_after=3600)
        if response.status == 200""")
    s=replace_once(s,"    def clear_cache(self) -> None:\n        self._cache.clear()\n",
        """    def clear_cache(self) -> None:
        self._cache.clear()
        if self._history_store is not None:
            self._history_store.async_delay_save(self._history_snapshot,1)
""")
    return s

PATCHES={"__init__.py":patch_init,"sensor.py":patch_sensor,"coordinator.py":patch_coordinator,
         "connector.py":patch_connector,"config_flow.py":patch_options}

def git_blob(data):
    return hashlib.sha1(("blob "+str(len(data))+"\0").encode()+data).hexdigest()

def root_dir():
    for root in (pathlib.Path("/config"),pathlib.Path("/homeassistant")):
        if (root/"custom_components"/TARGET_DOMAIN/"manifest.json").is_file():
            return root
    raise RuntimeError("Tauron AMIplus not found in HA configuration")

def patch_files(root):
    folder=root/"custom_components"/TARGET_DOMAIN
    manifest=json.loads((folder/"manifest.json").read_text())
    version=str(manifest.get("version","")).lstrip("v")
    if version!=VERSION:
        raise RuntimeError("Unsupported installed Tauron AMIplus version: "+version+
                           "; expected "+VERSION+". No files changed.")
    changes={}
    for name,expected in HASHES.items():
        p=folder/name
        raw=p.read_bytes()
        source=raw.decode()
        if MARKER in source:
            print("Already patched:",name)
            continue
        if git_blob(raw)!=expected:
            # Release packages sometimes normalize CRLF line endings.
            raw=raw.replace(b"\r\n",b"\n")
            if git_blob(raw)!=expected:
                raise RuntimeError("Source differs from upstream v"+VERSION+": "+name+"; no changes.")
            source=raw.decode()
        updated=MARKER+"\n"+PATCHES[name](source)
        compile(updated,str(p),"exec")
        ast.parse(updated)
        changes[p]=updated
    return changes

def self_test():
    # Execute just the completeness validator with no HA imports or network.
    import datetime
    import math
    from zoneinfo import ZoneInfo
    tree=ast.parse("class T:\n"+CACHE_METHODS)
    tree.body[0].body=[node for node in tree.body[0].body if isinstance(node,ast.FunctionDef)
                       and node.name in ("_complete_day","_old_enough")]
    namespace={"datetime":datetime,"ZoneInfo":ZoneInfo,"math":math}
    exec(compile(ast.fix_missing_locations(tree),"<cache validator>","exec"),namespace)
    validate=namespace["T"]._complete_day
    for date,hours in ((datetime.datetime(2026,1,1),24),
                       (datetime.datetime(2026,3,29),23),
                       (datetime.datetime(2026,10,25),25)):
        rows=[{"Date":date.date().isoformat(),"EC":"1.0","Status":"0","Zone":"1"} for _ in range(hours)]
        v={"data":{"allData":rows,"sum":hours,"zones":{"1":hours},"zonesName":{"1":"G11"}}}
        assert validate(date,v)
        v["data"]["allData"]=rows[:-1]
        assert not validate(date,v)
        v["data"]["allData"]=rows
        rows[0]["EC"]="NaN"
        assert not validate(date,v)
    assert not namespace["T"]._old_enough(datetime.datetime.now())
    print("PASS: cache validation tests (including DST)")

def duplicate_plan(root):
    entries=json.loads((root/".storage/core.config_entries").read_text())["data"]["entries"]
    registry=json.loads((root/".storage/core.entity_registry").read_text())["data"]["entities"]
    groups={}
    for entry in entries:
        if entry.get("domain")==TARGET_DOMAIN:
            meter=entry.get("data",{}).get("energy_meter_id")
            if not isinstance(meter,str) or not meter:
                raise RuntimeError("Cannot verify identity of Tauron entries")
            groups.setdefault(meter,[]).append(entry)
    disabled=[]
    for group in groups.values():
        active=[e for e in group if not e.get("disabled_by")]
        if len(active)<=1:
            continue
        owned={e["entry_id"]:sum(r.get("config_entry_id")==e["entry_id"] for r in registry) for e in active}
        owners=[e for e in active if owned[e["entry_id"]]>0]
        if len(owners)!=1:
            raise RuntimeError("Duplicate Tauron entries with ambiguous entity ownership; no changes.")
        owner=owners[0]
        print("KEEP Tauron entry:",owner["entry_id"][-4:],"registered entities:",owned[owner["entry_id"]])
        for e in active:
            if e is not owner:
                disabled.append(e["entry_id"])
                print("PLAN disable duplicate:",e["entry_id"][-4:])
    return disabled

def run(apply):
    root=root_dir()
    changes=patch_files(root)
    duplicates=duplicate_plan(root)
    print("Validated source files to patch:",len(changes))
    if not apply:
        print("AUDIT ONLY. No changes.")
        return
    if not changes and not duplicates:
        print("Already applied. Restart HA only if the new code has not been loaded.")
        return
    folder=root/"tauron-patch-backups"
    folder.mkdir(exist_ok=True)
    backup=folder/("startup-v1-"+str(time.time_ns()))
    backup.mkdir(mode=0o700)
    for p in changes:
        shutil.copy2(p,backup/p.name)
    print("Backup:",backup)
    # Disable the duplicate through HA's supported API, never edit .storage.
    if duplicates:
        ws=WS()
        try:
            for eid in duplicates:
                result=ws.call("config_entries/disable",entry_id=eid,disabled_by="user")
                live=ws.call("config_entries/get",domain=TARGET_DOMAIN)
                entry=next((x for x in live if x.get("entry_id")==eid),{})
                if entry.get("disabled_by")!="user":
                    raise RuntimeError("Duplicate disable was not verified: "+eid[-4:])
                print("DISABLED duplicate:",eid[-4:],"restart required:",result.get("require_restart"))
        finally:
            ws.close()
    applied=[]
    try:
        for p,source in changes.items():
            temp=p.with_name(p.name+".localpatch.tmp")
            temp.write_text(source)
            shutil.copymode(p,temp)
            os.replace(temp,p)
            applied.append(p)
            print("PATCHED:",p.name)
    except Exception:
        for p in reversed(applied):
            shutil.copy2(backup/p.name,p)
        raise
    print("PASS: files patched. Original settings, history and credentials preserved.")
    print("Restart HA Core once to load the new Python modules: ha core restart")
    print("No restart was performed by this installer.")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    try:
        self_test()
        if not args.self_test:
            run(args.apply)
    except Exception as exc:
        print("ERROR:",type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

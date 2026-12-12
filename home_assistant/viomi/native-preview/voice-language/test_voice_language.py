"""Synthetic tests of the read-only Viomi voice language sensor."""
import asyncio
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import patch


class Entity:
    pass


class DeviceError(Exception):
    pass


def load():
    names = ("homeassistant", "homeassistant.components",
             "homeassistant.components.sensor", "homeassistant.const",
             "homeassistant.helpers", "homeassistant.helpers.update_coordinator",
             "homeassistant.helpers.event",
             "miio", "_voice_test", "_voice_test.const")
    modules = {name: types.ModuleType(name) for name in names}
    modules["homeassistant.components.sensor"].SensorEntity = Entity
    modules["homeassistant.components.sensor"].SensorDeviceClass = types.SimpleNamespace(BATTERY="battery")
    modules["homeassistant.const"].EntityCategory = types.SimpleNamespace(DIAGNOSTIC="diagnostic")
    modules["homeassistant.helpers.update_coordinator"].CoordinatorEntity = type("CoordinatorEntity", (), {})
    modules["homeassistant.helpers.event"].async_track_time_interval = lambda *a, **k: None
    modules["miio"].DeviceException = DeviceError
    modules["_voice_test.const"].DOMAIN = "xiaomi_viomi"
    spec = importlib.util.spec_from_file_location("_voice_test.sensor", pathlib.Path(__file__).with_name("sensor.py"))
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


M = load()


class VoiceLanguageTests(unittest.TestCase):
    def test_device_readback_only(self):
        for value in ("pl", "en", "zh", "pt-BR", "custom_pack"):
            self.assertEqual(M.voice_language({"curVoice":value,"targetVoice":"en"}), value)
            self.assertEqual(M.voice_language([{"curVoice":value}]), value)

    def test_refuse_non_current_or_malformed(self):
        for raw in (None, [], ["ok"], {"targetVoice":"pl"}, {"curVoice":""},
                    {"curVoice":123}, {"curVoice":"https://example.invalid"},
                    [{"curVoice":"pl"},{"curVoice":"en"}], {"curVoice": "a"*33}):
            self.assertIsNone(M.voice_language(raw))


    def test_idle_ignores_old_progress(self):
        self.assertEqual(M.voice_status({"curVoice":"en","targetVoice":"","progress":100}),
                         dict(current="en",target=None,progress=None,operation="idle"))

    def test_downloading_is_not_current_language(self):
        self.assertEqual(M.voice_status([{"curVoice":"en","targetVoice":"pl","progress":42}]),
                         dict(current="en",target="pl",progress=42,operation="downloading"))

    def test_installing_does_not_confirm_switch(self):
        for target,progress in (("pl",100),("en",None),("zh",0)):
            with self.subTest(target=target,progress=progress):
                result=M.voice_status({"curVoice":"custom_pack","targetVoice":target,"progress":progress})
                self.assertEqual(result["operation"],"installing")
                self.assertEqual(result["current"],"custom_pack")

    def test_missing_or_invalid_optional_fields_unknown(self):
        for raw in ({"curVoice":"en"}, {"curVoice":"en","targetVoice":"https://invalid","progress":50},
                    {"curVoice":"en","targetVoice":"pl","progress":True},
                    {"curVoice":"en","targetVoice":"pl","progress":101},
                    {"curVoice":"en","targetVoice":"pl","progress":"100"}):
            with self.subTest(raw=raw):
                result=M.voice_status(raw)
                self.assertEqual(result["operation"],"unknown")
                self.assertEqual(result["current"],"en")

    def test_invalid_current_never_uses_target(self):
        self.assertIsNone(M.voice_status({"curVoice":"","targetVoice":"pl","progress":100}))


class PollTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.lock = asyncio.Lock()
        self.calls = []
        self.response = {"curVoice":"pl"}
        def send(method, params, *, retry_count):
            self.assertTrue(self.lock.locked())
            self.calls.append((method, params, retry_count))
            if isinstance(self.response, Exception):
                raise self.response
            return self.response
        async def run(fn):
            return fn()
        self.coordinator = types.SimpleNamespace(
            uid="synthetic", device_info={}, io_lock=self.lock, last_update_success=True,
            device=types.SimpleNamespace(send=send),
            hass=types.SimpleNamespace(async_add_executor_job=run))
        self.sensor = M.ViomiVoiceLanguageSensor(self.coordinator)

    async def test_real_read_then_throttle_and_refresh(self):
        with patch.object(M.time, "monotonic", return_value=1000):
            await self.sensor.async_update()
            await self.sensor.async_update()
        self.assertEqual(self.calls,[("get_downloadstatus",[],1)])
        self.assertEqual(self.sensor._attr_native_value,"pl")
        self.assertTrue(self.sensor._attr_available)
        self.response = [{"curVoice":"en"}]
        with patch.object(M.time,"monotonic",return_value=1301):
            await self.sensor.async_update()
        self.assertEqual(self.sensor._attr_native_value,"en")
        self.assertEqual(len(self.calls),2)

    async def test_failed_or_unqualified_response_clears_state(self):
        with patch.object(M.time, "monotonic", return_value=1000):
            await self.sensor.async_update()
        self.response = DeviceError()
        with patch.object(M.time, "monotonic", return_value=1301):
            await self.sensor.async_update()
        self.assertIsNone(self.sensor._attr_native_value)
        self.assertFalse(self.sensor._attr_available)

    async def test_offline_coordinator_no_device_call(self):
        self.coordinator.last_update_success = False
        await self.sensor.async_update()
        self.assertFalse(self.sensor._attr_available)
        self.assertEqual(self.calls,[])


    async def test_real_progress_attributes_and_sample_time(self):
        self.response={"curVoice":"en","targetVoice":"pl","progress":42}
        with patch.object(M.time,"monotonic",return_value=1000):
            await self.sensor.async_update()
            original=dict(self.sensor._attr_extra_state_attributes)
            await self.sensor.async_update()
        self.assertEqual(self.sensor._attr_native_value,"en")
        self.assertEqual(original["target_language"],"pl")
        self.assertEqual(original["download_progress"],42)
        self.assertEqual(original["voice_operation"],"downloading")
        self.assertTrue(original["voice_sampled_at"].endswith("+00:00"))
        self.assertEqual(original,self.sensor._attr_extra_state_attributes)
        self.assertEqual(len(self.calls),1)
        self.response={"curVoice":"pl","targetVoice":"","progress":100}
        with patch.object(M.time,"monotonic",return_value=1301):
            await self.sensor.async_update()
        self.assertEqual(self.sensor._attr_native_value,"pl")
        self.assertEqual(self.sensor._attr_extra_state_attributes["voice_operation"],"idle")
        self.assertIsNone(self.sensor._attr_extra_state_attributes["download_progress"])

    async def test_failed_read_clears_previous_progress(self):
        self.response={"curVoice":"en","targetVoice":"pl","progress":42}
        with patch.object(M.time,"monotonic",return_value=1000):
            await self.sensor.async_update()
        self.response=DeviceError()
        with patch.object(M.time,"monotonic",return_value=1301):
            await self.sensor.async_update()
        self.assertFalse(self.sensor._attr_available)
        self.assertEqual(self.sensor._attr_extra_state_attributes,{})
        self.assertIsNone(self.sensor._attr_native_value)


class FastReadTests(PollTests):
    def set_active(self, age=0, script_state="on", robot_state="docked",
                   current=1, charging="on"):
        from datetime import datetime, timezone, timedelta
        self.coordinator.hass.states = {
            "script.viomi_voice_language_change": types.SimpleNamespace(
                state=script_state, attributes={"current":current,
                    "last_triggered":datetime.now(timezone.utc)-timedelta(seconds=age)}),
            "vacuum.viomi_v8_local": types.SimpleNamespace(
                state=robot_state, attributes={"charging":charging}),
        }

    async def test_active_throttle_then_return_to_normal(self):
        self.set_active()
        with patch.object(M.time, "monotonic", return_value=1000):
            await self.sensor.async_update()
        with patch.object(M.time, "monotonic", return_value=1024):
            await self.sensor.async_update()
        self.assertEqual(len(self.calls),1)
        with patch.object(M.time, "monotonic", return_value=1030):
            await self.sensor.async_update()
        self.assertEqual(len(self.calls),2)
        self.set_active(script_state="off")
        with patch.object(M.time, "monotonic", return_value=1060):
            await self.sensor.async_update()
        self.assertEqual(len(self.calls),2)
        with patch.object(M.time, "monotonic", return_value=1331):
            await self.sensor.async_update()
        self.assertEqual(len(self.calls),3)

    async def test_active_guard(self):
        for kw in (dict(age=600),dict(age=-60),dict(script_state="off"),
                   dict(robot_state="cleaning"),dict(current=0),dict(charging="off")):
            self.set_active(**kw)
            self.assertFalse(self.sensor._fast_read_active(), kw)
        self.set_active()
        self.assertTrue(self.sensor._fast_read_active())

    async def test_timer_only_active_and_one_pending(self):
        from unittest.mock import AsyncMock
        self.sensor.async_update_ha_state = AsyncMock()
        await self.sensor._active_refresh(None)
        self.sensor.async_update_ha_state.assert_not_awaited()
        self.set_active()
        self.sensor._fast_refresh_pending = True
        await self.sensor._active_refresh(None)
        self.sensor.async_update_ha_state.assert_not_awaited()
        self.sensor._fast_refresh_pending = False
        await self.sensor._active_refresh(None)
        self.sensor.async_update_ha_state.assert_awaited_once_with(force_refresh=True)
        self.assertFalse(self.sensor._fast_refresh_pending)


if __name__ == "__main__":
    unittest.main()

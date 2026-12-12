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
             "miio", "_voice_test", "_voice_test.const")
    modules = {name: types.ModuleType(name) for name in names}
    modules["homeassistant.components.sensor"].SensorEntity = Entity
    modules["homeassistant.components.sensor"].SensorDeviceClass = types.SimpleNamespace(BATTERY="battery")
    modules["homeassistant.const"].EntityCategory = types.SimpleNamespace(DIAGNOSTIC="diagnostic")
    modules["homeassistant.helpers.update_coordinator"].CoordinatorEntity = type("CoordinatorEntity", (), {})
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


if __name__ == "__main__":
    unittest.main()

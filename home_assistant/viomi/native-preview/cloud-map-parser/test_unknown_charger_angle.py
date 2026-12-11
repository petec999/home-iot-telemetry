"""Regression fixtures for the narrow Viomi 0.1.3 unknown-angle retry.

No household bytes, cloud API, HA, firmware, or device connections.
The upstream test double models its published cursor behavior, not its
entire renderer. Production still requires the actual parser's full retry.
"""
import importlib.util
import pathlib
import struct
import sys
import types
import unittest
from unittest.mock import patch

MID = 0x1234ABCD
FLAGS = 0x1f
P = struct.pack
IMAGE = P("<I", MID) + bytes(8) + P("<II", 2, 3) + bytes(20) + bytes([10, 10, 255, 0, 60, 10])
STATUS = P("<I", MID) + bytes(40)
HISTORY = P("<III", MID, 0, 2) + P("<Bff", 1, 0.1, 0.2) + P("<Bff", 0, 0.3, 0.4)
RESTRICTIONS = P("<III", MID, 0, 1) + bytes(12) + P("<8f", 1, 2, 1, 2, 3, 4, 3, 4) + bytes(48)
CHARGER_START = 4 + len(STATUS) + len(IMAGE) + len(HISTORY)
ANGLE = CHARGER_START + 12


def packet(x=1100.0, y=1100.0, angle=0.0):
    return P("<I", FLAGS) + STATUS + IMAGE + HISTORY + P("<Ifff", MID, x, y, angle) + RESTRICTIONS


def error(offset=ANGLE, mid=MID, magic=0, section="restricted_areas"):
    return ValueError(f"error parsing section {section} at offset {offset:#x}: magic check failed. Magic: {magic:#x}, Map ID: {mid:#x}")


class Original:
    """Cursor test double: 0.1.3 returns before reading an unknown angle."""
    def __init__(self, *args):
        self.calls = []
        self.fail_retry = False

    def parse(self, raw, *args, **kwargs):
        self.calls.append(raw)
        x, y = struct.unpack_from("<ff", raw, CHARGER_START + 4)
        unknown = 1100.0 in (x, y)
        cursor = CHARGER_START + (12 if unknown else 16)
        actual = struct.unpack_from("<I", raw, cursor)[0]
        if actual != MID:
            raise error(cursor, magic=actual)
        if self.fail_retry:
            raise ValueError("later section invalid")
        if raw[cursor:] != RESTRICTIONS:
            raise ValueError("unexpected restrictions")
        return types.SimpleNamespace(
            image=types.SimpleNamespace(is_empty=False), charger=None if unknown else (x,y),
            walls=[(1,2,3,4)], rooms={10:"synthetic"}, path=HISTORY)


def load_candidate():
    modules = {}
    for name in ("vacuum_map_parser_viomi", "vacuum_map_parser_viomi.map_data_parser",
                 "_viomi_test", "_viomi_test.base", "_viomi_test.base.model",
                 "_viomi_test.base.vacuum_v2"):
        modules[name] = types.ModuleType(name)
    modules["vacuum_map_parser_viomi.map_data_parser"].ViomiMapDataParser = Original
    modules["_viomi_test.base.model"].VacuumApi = types.SimpleNamespace(VIOMI=object())
    modules["_viomi_test.base.model"].VacuumConfig = object
    modules["_viomi_test.base.vacuum_v2"].BaseXiaomiCloudVacuumV2 = object
    path = pathlib.Path(__file__).with_name("vacuum_viomi.py")
    spec = importlib.util.spec_from_file_location("_viomi_test.vacuum_viomi", path)
    result = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(result)
    return result


M = load_candidate()


class RetryTests(unittest.TestCase):
    def test_exact_four_byte_retry_preserves_restrictions_and_path(self):
        raw = packet()
        normalized = M._viomi_unknown_charger_retry(raw, error())
        self.assertEqual(normalized, raw[:ANGLE] + raw[ANGLE+4:])
        self.assertEqual(normalized[:ANGLE], raw[:ANGLE])
        self.assertEqual(normalized[ANGLE:], RESTRICTIONS)
        parser = M.ViomiMapDataParser()
        result = parser.parse(raw)
        self.assertEqual(parser.calls, [raw, normalized])
        self.assertEqual(result.walls, [(1,2,3,4)])
        self.assertEqual(result.rooms, {10:"synthetic"})
        self.assertEqual(result.path, HISTORY)
        self.assertIsNone(result.charger)
        self.assertFalse(parser._viomi_partial)
        self.assertTrue(parser._viomi_charger_retry_active)

    def test_normal_charger_unchanged(self):
        raw = packet(x=2.0, y=3.0, angle=0.5)
        parser = M.ViomiMapDataParser()
        parser.parse(raw)
        self.assertEqual(parser.calls, [raw])
        self.assertFalse(parser._viomi_charger_retry_active)

    def test_one_unknown_coordinate(self):
        self.assertIsNotNone(M._viomi_unknown_charger_retry(packet(y=4.0), error()))

    def test_refuse_nonmatching_or_ambiguous_evidence(self):
        raw = packet()
        candidates = [
            (raw, error(offset=ANGLE+4)),
            (raw, error(mid=0)),
            (raw, error(magic=1)),
            (raw, error(section="realtime")),
            (packet(x=1.0, y=2.0), error()),
            (packet(x=float("nan")), error()),
            (packet(angle=1.0), error()),
            (raw[:ANGLE] + P("<I", 1) + raw[ANGLE+4:], error()),
            (raw[:ANGLE+4] + P("<I", 1) + raw[ANGLE+8:], error()),
            (raw[:-1], error()),
            (raw + b"\x00", error()),
            (P("<I", FLAGS | 0x100) + raw[4:], error()),
            (P("<I", FLAGS & ~8) + raw[4:], error()),
            (raw[:ANGLE+12] + P("<I", 999999) + raw[ANGLE+16:], error()),
        ]
        for data, exc in candidates:
            with self.subTest(data_length=len(data), error=str(exc)):
                self.assertIsNone(M._viomi_unknown_charger_retry(data, exc))

    def test_later_section_must_still_parse(self):
        parser = M.ViomiMapDataParser()
        parser.fail_retry = True
        with self.assertRaisesRegex(ValueError, "later section invalid"):
            parser.parse(packet())
        self.assertEqual(len(parser.calls), 2)
        self.assertFalse(parser._viomi_charger_retry_active)

    def test_declared_following_block_boundary(self):
        raw = packet()
        extended = P("<I", FLAGS | 0x20) + raw[4:] + P("<III", MID, 0, 0)
        fixed = M._viomi_unknown_charger_retry(extended, error())
        self.assertEqual(fixed, extended[:ANGLE]+extended[ANGLE+4:])
        invalid = extended[:-12] + P("<III", 0, 0, 0)
        self.assertIsNone(M._viomi_unknown_charger_retry(invalid,error()))

    def test_charger_without_history(self):
        raw = P("<I", FLAGS & ~4) + STATUS + IMAGE + P("<Ifff", MID,1100,1100,0) + RESTRICTIONS
        off = ANGLE - len(HISTORY)
        self.assertEqual(M._viomi_unknown_charger_retry(raw,error(offset=off)), raw[:off]+raw[off+4:])



RT_FLAGS = FLAGS | 0x80 | 0x800
REALTIME = P("<I", MID) + bytes(5) + P("<fff", 1100, 1100, 0)
UNKNOWN = P("<I", MID) + b"\x05\x06\x07"
RT_START = CHARGER_START + 12 + len(RESTRICTIONS)
RT_ANGLE = RT_START + 17


def realtime_packet(charger_unknown=True):
    charger = P("<Ifff", MID, 1100, 1100, 0) if charger_unknown else P("<Ifff", MID, 2, 3, 0.5)
    return P("<I", RT_FLAGS) + STATUS + IMAGE + HISTORY + charger + RESTRICTIONS + REALTIME + UNKNOWN


def realtime_error(offset=RT_ANGLE, mid=MID, magic=0):
    return error(offset=offset, mid=mid, magic=magic, section="unknown1")


def realtime_original(self, raw, *args, **kwargs):
    # Explicit model of the upstream cursor and all fixture payload bytes.
    self.calls.append(raw)
    x, y = struct.unpack_from("<ff", raw, CHARGER_START + 4)
    charger_unknown = 1100.0 in (x, y)
    pos = CHARGER_START + (12 if charger_unknown else 16)
    actual = struct.unpack_from("<I", raw, pos)[0]
    if actual != MID:
        raise error(pos, magic=actual)
    if raw[pos:pos+len(RESTRICTIONS)] != RESTRICTIONS:
        raise ValueError("unexpected restrictions")
    pos += len(RESTRICTIONS)
    if raw[pos:pos+4] != P("<I", MID):
        raise ValueError("unexpected realtime header")
    x, y = struct.unpack_from("<ff", raw, pos+9)
    vacuum_unknown = 1100.0 in (x, y)
    pos += 17 if vacuum_unknown else 21
    actual = struct.unpack_from("<I", raw, pos)[0]
    if actual != MID:
        raise realtime_error(offset=pos, magic=actual)
    if self.fail_retry or raw[pos:] != UNKNOWN:
        raise ValueError("later section invalid")
    return types.SimpleNamespace(
        image=types.SimpleNamespace(is_empty=False), charger=None if charger_unknown else (2,3),
        vacuum_position=None if vacuum_unknown else (x,y),
        walls=[(1,2,3,4)], rooms={10:"synthetic"}, path=HISTORY)


class RealtimeRetryTests(unittest.TestCase):
    def test_double_retry_preserves_every_other_byte_and_identity(self):
        raw = realtime_packet()
        normalized = raw[:ANGLE]+raw[ANGLE+4:]
        final = normalized[:RT_ANGLE]+normalized[RT_ANGLE+4:]
        with patch.object(Original, "parse", realtime_original):
            parser = M.ViomiMapDataParser()
            result = parser.parse(raw)
        self.assertEqual(parser.calls, [raw, normalized, final])
        self.assertEqual(result._viomi_cloud_map_id, MID)
        self.assertIsNone(result.charger)
        self.assertIsNone(result.vacuum_position)
        self.assertEqual(result.walls, [(1,2,3,4)])
        self.assertEqual(result.path, HISTORY)
        self.assertEqual(result.rooms, {10:"synthetic"})
        self.assertFalse(parser._viomi_partial)
        self.assertTrue(parser._viomi_charger_retry_active)
        self.assertTrue(parser._viomi_realtime_retry_active)

    def test_direct_retry_with_known_charger(self):
        raw = realtime_packet(charger_unknown=False)
        with patch.object(Original, "parse", realtime_original):
            parser = M.ViomiMapDataParser()
            result = parser.parse(raw)
        self.assertEqual(parser.calls, [raw, raw[:RT_ANGLE+4]+raw[RT_ANGLE+8:]])
        self.assertEqual(result.charger, (2,3))
        self.assertIsNone(result.vacuum_position)
        self.assertFalse(parser._viomi_charger_retry_active)
        self.assertEqual(result._viomi_cloud_map_id, MID)

    def test_reject_inexact_realtime_cursor_evidence(self):
        packet0 = realtime_packet()
        raw = packet0[:ANGLE]+packet0[ANGLE+4:]
        variants = [
            (raw, realtime_error(offset=RT_ANGLE+1)),
            (raw, realtime_error(mid=0)),
            (raw, realtime_error(magic=1)),
            (raw, error(offset=RT_ANGLE, section="rooms")),
            (raw[:RT_ANGLE]+P("<f", 1.0)+raw[RT_ANGLE+4:], realtime_error()),
            (raw[:RT_ANGLE-8]+P("<ff", 1.0, 2.0)+raw[RT_ANGLE:], realtime_error()),
            (raw[:RT_ANGLE-8]+P("<ff", float("nan"), 1100.0)+raw[RT_ANGLE:], realtime_error()),
            (raw[:RT_ANGLE+4]+P("<I", 1)+raw[RT_ANGLE+8:], realtime_error()),
            (raw[:RT_ANGLE+7], realtime_error()),
            (P("<I", RT_FLAGS & ~0x800)+raw[4:], realtime_error()),
            (P("<I", RT_FLAGS | 0x100)+raw[4:], realtime_error()),
            (raw[:CHARGER_START+12]+P("<I", 1)+raw[CHARGER_START+16:], realtime_error()),
        ]
        for data, exc in variants:
            with self.subTest(length=len(data), error=str(exc)):
                self.assertIsNone(M._viomi_unknown_realtime_retry(data, exc))

    def test_later_parse_error_not_suppressed(self):
        with patch.object(Original, "parse", realtime_original):
            parser = M.ViomiMapDataParser()
            parser.fail_retry = True
            with self.assertRaisesRegex(ValueError, "later section invalid"):
                parser.parse(realtime_packet())
        self.assertEqual(len(parser.calls), 3)


class FloorIdentityTests(unittest.TestCase):
    def setUp(self):
        self.status = dict(v=2, t=1000, p=0, b=0, r=1, i=MID, g=MID, u=MID+1, a="parter")

    def test_matches_only_native_active_archive(self):
        self.assertTrue(M.viomi_floor_identity_matches(MID, self.status, 1010))
        self.assertFalse(M.viomi_floor_identity_matches(MID+1, self.status, 1010))
        upper = dict(self.status, a="pietro", i=MID+1)
        self.assertTrue(M.viomi_floor_identity_matches(MID+1, upper, 1010))
        self.assertFalse(M.viomi_floor_identity_matches(MID, upper, 1010))

    def test_missing_stale_conflicting_or_busy_fails_closed(self):
        for changed in (
            dict(a=""), dict(a="pietro"), dict(i=MID+1), dict(p=1), dict(b=1),
            dict(t=954), dict(t=1011), dict(v=1), dict(u=MID), dict(g=0),
            dict(i=True), dict(p=False), dict(r=2), dict(t=None),
        ):
            with self.subTest(changed=changed):
                self.assertFalse(M.viomi_floor_identity_matches(MID, dict(self.status, **changed), 1010))
        for invalid in (None, {}, "garbage"):
            self.assertFalse(M.viomi_floor_identity_matches(MID, invalid, 1010))
        for invalid in (None, 0, True, float("nan")):
            self.assertFalse(M.viomi_floor_identity_matches(invalid, self.status, 1010))

    def test_partial_preview_is_not_a_qualified_id(self):
        data = types.SimpleNamespace()
        self.assertIsNone(M._viomi_tag_identity(data, packet(), full=False)._viomi_cloud_map_id)
        self.assertEqual(M._viomi_tag_identity(data, packet(), full=True)._viomi_cloud_map_id, MID)



def load_image_candidate():
    # Stub only the HA boundary. Run the real candidate image methods,
    # including inherited _map_data -> overridden _data dispatch.
    class Base:
        @property
        def available(self):
            return self.coordinator_ok

        def _data(self):
            return self.cached_data

        def _map_data(self):
            data = self._data()
            return data.map_data if data is not None else None

        @property
        def extra_state_attributes(self):
            return {"last_update_timestamp": "synthetic"} if self._data() else {}

    class Image:
        pass

    names = (
        "homeassistant", "homeassistant.components", "homeassistant.components.image",
        "homeassistant.core", "homeassistant.helpers", "homeassistant.helpers.event",
        "homeassistant.helpers.entity_platform", "_viomi_test", "_viomi_test.config_flow",
        "_viomi_test.const", "_viomi_test.coordinator", "_viomi_test.entity",
        "_viomi_test.connector", "_viomi_test.connector.vacuums",
        "_viomi_test.connector.vacuums.base", "_viomi_test.connector.vacuums.base.model",
    )
    modules = {name:types.ModuleType(name) for name in names}
    modules["homeassistant.components.image"].DOMAIN = "image"
    modules["homeassistant.components.image"].ImageEntity = Image
    modules["homeassistant.components.image"].ImageEntityDescription = object
    modules["homeassistant.core"].HomeAssistant = object
    modules["homeassistant.core"].callback = lambda f:f
    modules["homeassistant.helpers.event"].async_track_state_change_event = lambda *a:None
    modules["homeassistant.helpers.entity_platform"].AddEntitiesCallback = object
    modules["_viomi_test.config_flow"].XiaomiCloudMapExtractorConfigEntry = object
    modules["_viomi_test.const"].CONTENT_TYPE = "image/png"
    modules["_viomi_test.coordinator"].XiaomiCloudMapExtractorDataUpdateCoordinator = object
    modules["_viomi_test.entity"].XiaomiCloudMapExtractorEntity = Base
    modules["_viomi_test.connector.vacuums.base.model"].VacuumApi = M.VacuumApi
    modules["_viomi_test.connector.vacuums.vacuum_viomi"] = M
    path = pathlib.Path(__file__).with_name("image.py")
    spec = importlib.util.spec_from_file_location("_viomi_test.image", path)
    result = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(result)
    return result


class FloorBoundImageTests(unittest.TestCase):
    def setUp(self):
        import json
        self.json = json
        self.module = load_image_candidate()
        cls = self.module.XiaomiCloudMapExtractorImageEntity
        self.image = cls.__new__(cls)
        self.image._used_map_api = M.VacuumApi.VIOMI
        self.image.coordinator_ok = True
        self.image.cached_data = types.SimpleNamespace(
            map_data=types.SimpleNamespace(
                _viomi_cloud_map_id=MID,
                calibration=lambda:[1,2,3],
                rooms={10:types.SimpleNamespace(as_dict=lambda:{"test":True})},
            ),
            map_image=b"synthetic-image",
            last_image_update_timestamp="synthetic-timestamp",
        )
        self.image.hass = types.SimpleNamespace(states={})
        self.status = dict(v=2,t=1000,p=0,b=0,r=1,i=MID,g=MID,u=MID+1,a="parter")
        self.set_status()
        clock = patch.object(self.module, "time", return_value=1010)
        clock.start()
        self.addCleanup(clock.stop)

    def set_status(self, **changes):
        self.image.hass.states["input_text.viomi_floor_status"] = types.SimpleNamespace(
            state=self.json.dumps(dict(self.status, **changes)))

    def assert_hidden(self):
        self.assertFalse(self.image.available)
        self.assertIsNone(self.image.image())
        self.assertIsNone(self.image.image_last_updated)
        self.assertNotIn("calibration_points", self.image.extra_state_attributes)
        self.assertNotIn("rooms", self.image.extra_state_attributes)

    def test_exact_same_floor_display(self):
        self.assertTrue(self.image.available)
        self.assertEqual(self.image.image(), b"synthetic-image")
        self.assertEqual(self.image.extra_state_attributes["calibration_points"], [1,2,3])
        self.assertIn(10, self.image.extra_state_attributes["rooms"])

    def test_cached_image_and_calibration_hidden_immediately_after_switch(self):
        self.set_status(a="pietro", i=MID+1)
        self.assert_hidden()
        self.assertIsNotNone(self.image.cached_data)

    def test_partial_busy_pending_stale_and_missing_hide(self):
        for changed in (dict(b=1), dict(p=1), dict(t=900), dict(a="")):
            with self.subTest(changed=changed):
                self.set_status(**changed)
                self.assert_hidden()
        self.set_status()
        self.image.cached_data.map_data._viomi_cloud_map_id = None
        self.assert_hidden()
        self.image.cached_data.map_data._viomi_cloud_map_id = MID
        self.image.hass.states.clear()
        self.assert_hidden()

    def test_non_viomi_unchanged(self):
        self.image._used_map_api = object()
        self.image.hass.states.clear()
        self.assertTrue(self.image.available)
        self.assertEqual(self.image.image(), b"synthetic-image")


if __name__ == "__main__":
    unittest.main()

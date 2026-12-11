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


if __name__ == "__main__":
    unittest.main()

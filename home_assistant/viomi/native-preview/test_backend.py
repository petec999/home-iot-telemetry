"""Offline checks. Run python -m unittest test_backend from this directory."""
import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock
import zlib

import backend
import patch_bridge


def fixture():
    width, height = 20, 18
    cells = bytearray(width * height)
    cells[3 * width + 2] = 1   # Isolated, weak cell outside the stronger region.
    cells[12 * width + 14] = 129
    cells[12 * width + 15] = 127
    frame = [0.0, 20.0, 0.0, 18.0, 1.0]
    digest = hashlib.sha256(cells).hexdigest()
    grid = {"width": width, "height": height, "bounds_and_resolution_raw": frame, "cells_sha256": digest}
    native = backend.HEADER + struct.pack("<BII5f", 8, width, height, *frame) + cells
    files = {backend.GRID_PATH: native}
    capture = {
        "analysis": {"candidate_validation": {
            "map_id": 101, "finished_grid": grid, "scheme_matches_finished_grid": True}},
        "transport": "authorized-ssh", "matching_read_passes": 2,
        "floor_label_user_supplied": "pietro", "files": {backend.GRID_PATH: hashlib.sha256(native).hexdigest()},
        "collected_utc": "2025-05-01T08:30:15+00:00",
    }
    archive = copy.deepcopy(capture)
    archive["floor_label_user_supplied"] = "parter"
    return digest, capture, files, archive


def read_png(blob):
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG signature")
    pos = 8
    payload = bytearray()
    while pos < len(blob):
        size = struct.unpack_from(">I", blob, pos)[0]
        tag = blob[pos + 4:pos + 8]
        data = blob[pos + 8:pos + 8 + size]
        crc = struct.unpack_from(">I", blob, pos + size + 8)[0]
        if crc != zlib.crc32(tag + data):
            raise ValueError("Invalid chunk CRC")
        if tag == b"IHDR":
            width, height, depth, color, compress, flt, interlace = struct.unpack(">IIBBBBB", data)
            if (depth, color, compress, flt, interlace) != (8, 0, 0, 0, 0):
                raise ValueError("Expected a grayscale PNG")
        elif tag == b"IDAT":
            payload.extend(data)
        pos += size + 12
    all_rows = zlib.decompress(payload)
    rows = [all_rows[n:n + 1 + width] for n in range(0, len(all_rows), 1 + width)]
    if len(rows) != height or any(len(row) != width + 1 or row[0] != 0 for row in rows):
        raise ValueError("Invalid PNG scanlines")
    return [row[1:] for row in rows]


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name)
        self.directory = self.parent / "preview"
        self.digest, self.live, self.files, self.archive = fixture()
        self.png = self.directory / f"parter-101-{self.digest}.png"

    def publish(self):
        return backend.publish("parter", self.live, self.files, self.archive, self.directory)

    def test_geo_and_png(self):
        self.assertEqual(self.publish(), self.digest)
        rows = read_png(self.png.read_bytes())
        self.assertEqual((len(rows[0]), len(rows)), (18, 14))
        self.assertGreater(rows[11][2], rows[0][0])  # The remote weak cell survived the crop.
        self.assertEqual((rows[2][14], rows[2][15]), (0, 254))
        self.assertEqual(rows[0][0], 127)
        before = self.png.read_bytes()
        self.assertEqual(self.publish(), self.digest)
        self.assertEqual(before, self.png.read_bytes())

    def test_neutral_grid_shows_full_frame(self):
        rows = read_png(backend._png(bytes(49), 7, 7))
        self.assertEqual(rows, [bytes([127]) * 7] * 7)

    def test_archived_identity_and_frame_guards(self):
        for field, value in (("map_id", 102), ("cells_sha256", "f"*64), ("width", 21),
                             ("bounds_and_resolution_raw", [1, 21, 0, 18, 1])):
            with self.subTest(field=field):
                digest, self.live, self.files, self.archive = fixture()
                saved = self.archive["analysis"]["candidate_validation"]
                (saved if field == "map_id" else saved["finished_grid"])[field] = value
                with self.assertRaises(ValueError):
                    self.publish()
                self.assertFalse(self.png.exists())

    def test_evidence_and_content_guards(self):
        self.live["matching_read_passes"] = 1
        with self.assertRaises(ValueError):
            self.publish()
        self.live["matching_read_passes"] = 2
        candidate = self.live["analysis"]["candidate_validation"]
        candidate["scheme_matches_finished_grid"] = False
        with self.assertRaises(ValueError):
            self.publish()
        candidate["scheme_matches_finished_grid"] = True
        raw = bytearray(self.files[backend.GRID_PATH])
        raw[-1] = 255
        self.files[backend.GRID_PATH] = raw
        with self.assertRaises(ValueError):
            self.publish()

    def test_candidate_and_irrelevant_metadata(self):
        self.archive["files"]["resume"] = "different-saved-version"
        self.assertEqual(self.publish(), self.digest)
        self.assertEqual(backend.publish("candidate", self.live, self.files, None, self.directory), self.digest)
        self.assertTrue((self.directory / f"candidate-101-{self.digest}.png").is_file())
        with self.assertRaises(ValueError):
            backend.publish("candidate", self.live, self.files, self.archive, self.directory)

    def test_media_modes_repair_and_no_symlink_follow(self):
        prior = os.umask(0o077)
        try:
            self.publish()
            self.assertEqual(stat.S_IMODE(self.png.stat().st_mode), 0o644)
            self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o755)
            expected = self.png.read_bytes()
            self.png.write_bytes(b"old incomplete cached preview")
            self.publish()
            self.assertEqual(self.png.read_bytes(), expected)
            self.png.unlink()
            outside = self.parent / "outside"
            outside.write_bytes(b"untouched")
            self.png.symlink_to(outside)
            self.publish()
            self.assertEqual(outside.read_bytes(), b"untouched")
            self.assertFalse(self.png.is_symlink())
            self.assertEqual(self.png.read_bytes(), expected)
            alias = self.parent / "alias"
            alias.symlink_to(self.directory, target_is_directory=True)
            with self.assertRaises(OSError):
                backend.publish("parter", self.live, self.files, self.archive, alias)
        finally:
            os.umask(prior)


def bridge_source():
    configured = os.environ.get("VIOMI_BRIDGE_SOURCE")
    if configured:
        return Path(configured).read_text()
    here = Path(__file__).resolve().parent
    for directory in (here / "source", here, here.parent, here.parents[1] / "home_assistant" / "viomi"):
        candidate = directory / "install-native-floor-bridge.py"
        if candidate.is_file():
            return candidate.read_text()
    raise RuntimeError("Set VIOMI_BRIDGE_SOURCE to the household install-native-floor-bridge.py")


class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = bridge_source()
        cls.patched = patch_bridge.apply_patch(cls.original)
        cls.bridge_module = {"__name__": "offline_floor_bridge"}
        exec(compile(cls.patched, "floor-bridge.py", "exec"), cls.bridge_module)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bridge_module["ROOT"] = self.root
        self.digest, self.live, self.files, self.archive = fixture()

    def test_patch_legacy_requests_and_status_budget(self):
        self.assertEqual(patch_bridge.apply_patch(self.patched), self.patched)
        self.bridge_module["selftest"]()
        parse = self.bridge_module["parse_request"]
        for op, floor in (("confirm", "parter"), ("save", "pietro")):
            q = {"op": op, "f": floor, "id": "unique123", "t": 331}
            self.assertIsNone(parse(json.dumps(q), 331, ""))
            bound = dict(q, i=101, h=self.digest)
            self.assertEqual(parse(json.dumps(bound), 331, ""), bound)
            for invalid in (dict(bound, i=True), dict(bound, h=""), dict(bound, f="x")):
                self.assertIsNone(parse(json.dumps(invalid), 331, ""))
        s = dict(g=2**32-1, u=2**32-1, a="pietro", i=2**32-1, c=1, b=1, p=0, r=1,
                 k="a"*40, m="ż"*200, z=1770000000, h=self.digest)
        packed = self.bridge_module["pack"](s)
        self.assertLessEqual(len(packed), 255)
        report = json.loads(packed)
        self.assertEqual((report["v"], report["h"], report["z"]), (2, self.digest, s["z"]))

    def bridge(self):
        obj = self.bridge_module["Bridge"].__new__(self.bridge_module["Bridge"])
        obj.s = dict(g=101, u=0, p=0, b=0, a="parter", r=1, i=101, h=self.digest, z=123)
        obj.candidate = None
        obj.archives = Mock()
        obj.capture = Mock()
        obj.fc = Mock()
        obj.r = Mock()
        return obj

    def test_confirm_is_bound_to_displayed_and_fresh_digest(self):
        request = dict(op="confirm", f="parter", i=101, h=self.digest)
        obj = self.bridge()
        obj.job(request)
        self.assertEqual(obj.s["r"], 0)
        obj.capture.assert_called_once()
        for mismatch_before in (True, False):
            obj = self.bridge()
            if mismatch_before:
                obj.s["h"] = "f"*64
            else:
                obj.capture.side_effect = lambda: obj.s.update(h="f"*64)
            with self.assertRaises(RuntimeError):
                obj.job(request)
            self.assertEqual(obj.s["r"], 1)
            self.assertEqual(obj.capture.call_count, int(not mismatch_before))

    def test_save_requires_both_captures_of_same_candidate(self):
        obj = self.bridge()
        obj.s.update(a="", c=1, i=202)
        obj.candidate = ("candidate", {"hash":"a"})
        obj.current = self.live, self.files
        request = dict(op="save", f="pietro", i=202, h=self.digest)
        obj.job(request)
        obj.fc.save_floor.assert_called_once_with(obj.r, self.root, "pietro", self.live, self.files)
        obj.fc.reset_mock()
        obj.capture.side_effect = lambda: obj.s.update(h="f"*64)
        with self.assertRaises(RuntimeError):
            obj.job(request)
        obj.fc.save_floor.assert_not_called()

    def test_stale_evidence_cleared_when_capture_or_render_fails(self):
        obj = self.bridge()
        obj.stationary = Mock(side_effect=RuntimeError("not stationary"))
        with self.assertRaises(RuntimeError):
            self.bridge_module["Bridge"].capture(obj)
        self.assertEqual((obj.s["r"], obj.s["h"], obj.s["z"]), (1,"",0))
        obj.preview = SimpleNamespace(publish=Mock(side_effect=OSError("media unavailable")))
        obj.publish_preview("parter", self.live, self.files, self.archive)
        self.assertEqual((obj.s["h"], obj.s["z"]), ("",0))


if __name__ == "__main__":
    unittest.main()

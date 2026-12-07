"""Offline tests for the native-preview install transaction and its HA media check."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.parse
import urllib.request


def read_module(filename):
    spec = importlib.util.spec_from_file_location("floor_preview_installer", filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


here = Path(__file__).resolve().parent
install_path = here / "install.py"
if not install_path.exists():
    install_path = next(p for base in here.parents for p in
                        [base / "home_assistant/viomi/native-preview/install.py"] if p.is_file())
installer = read_module(install_path)
SHA = hashlib.sha256(b"fictional native occupancy grid").hexdigest()
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNoAAAAggCBd81ytgAAAABJRU5ErkJggg=="
)
PATCH_BRIDGE = """def apply_patch(s):
    return s if s.endswith('# upgraded\\n') else s + '# upgraded\\n'
"""
PATCH_CARD = """def transform_js(s):
    return s if s.endswith('// upgraded\\n') else s + '// upgraded\\n'
"""


class FakeHA:
    def __init__(self, resource, origin):
        self.resource = {"id": "card-id", "type": "module", "url": resource + "?v=old"}
        self.resource_updates = []
        self.media_requests = []
        self.origin = origin
        self.bad_path = False
        self.fail_resource_commit = False

    def call(self, command, **data):
        if command == "lovelace/resources":
            return [dict(self.resource)]
        if command == "lovelace/resources/update":
            assert data["resource_id"] == self.resource["id"]
            assert data["res_type"] == "module"
            self.resource["url"] = data["url"]
            self.resource_updates.append(data["url"])
            if self.fail_resource_commit:
                self.fail_resource_commit = False
                raise RuntimeError("connection lost after resource committed")
            return None
        if command == "media_source/resolve_media":
            prefix = "media-source://media_source/local/viomi-native-preview/"
            ident = data["media_content_id"]
            assert ident.startswith(prefix)
            self.media_requests.append(ident)
            path = "/media/local/other/" if self.bad_path else "/media/local/viomi-native-preview/"
            return {"url": path + ident.removeprefix(prefix) + "?authSig=example",
                    "mime_type": "image/png"}
        if command == "get_config":
            return {"internal_url": self.origin, "external_url": None}
        raise AssertionError(command)


class TestInstaller(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.temp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.base = self.temp / "manager"
        self.floors = self.base / "floor-control"
        self.floors.mkdir(parents=True)
        self.media = self.temp / "media" / "viomi-native-preview"
        self.media.mkdir(parents=True)
        self.sources = self.temp / "sources"
        self.sources.mkdir()
        self.ws_tmp = self.temp / "ws"
        self.ws_tmp.mkdir()
        self.bridge_file = self.base / "floor-bridge.py"
        self.bridge_file.write_text("# previous worker\n")
        self.card = self.temp / "card.js"
        self.card.write_text("const test = 1;\n")
        self.renderer = self.base / "viomi_native_preview.py"
        (self.sources / "patch_bridge.py").write_text(PATCH_BRIDGE)
        (self.sources / "patch_card.py").write_text(PATCH_CARD)
        (self.sources / "backend.py").write_text("READY = True\n")
        self.old_bridge = self.bridge_file.read_bytes()
        self.old_card = self.card.read_bytes()
        self.start_url = installer.RESOURCE + "?v=old"
        self.ha = FakeHA(installer.RESOURCE, "http://homeassistant:8123")
        self.report = {"v": 1, "b": 0, "p": 0, "t": int(time.time())}
        self.worker = "previous"
        self.workers = []
        self.http_calls = []
        self.wrong_image = False
        self.fake_bridge = mock.Mock()
        self.fake_bridge.STAT = "input_text.test"
        self.fake_bridge.token.return_value = "synthetic-addon-token"
        self.fake_bridge.get_text.side_effect = lambda _: json.dumps(self.report)
        self.fake_bridge.state.return_value = {"state": "docked"}
        self.fake_bridge.launch.side_effect = self.launch
        self.fake_bridge.NoRedirect = urllib.request.HTTPRedirectHandler
        self.fake_bridge.request.side_effect = self.core_info
        self.fake_bridge.atomic.side_effect = self.write_atomic
        original_load = installer.load

        def load(path, name):
            return self.fake_bridge if path == self.bridge_file else original_load(path, name)

        for key, value in dict(BASE=self.base, FLOORS=self.floors, BRIDGE=self.bridge_file,
                               RENDERER=self.renderer, CARD=self.card, MEDIA=self.media).items():
            self.stack.enter_context(mock.patch.object(installer, key, value))
        self.stack.enter_context(mock.patch.object(installer, "load", side_effect=load))
        self.stack.enter_context(mock.patch.object(installer, "websocket", side_effect=lambda *a: contextlib.nullcontext(self.ha)))
        self.stack.enter_context(mock.patch.object(installer, "stop_worker", side_effect=self.stop))
        self.stack.enter_context(mock.patch.object(installer.urllib.request, "build_opener", return_value=mock.Mock(open=self.http_open)))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    @staticmethod
    def write_atomic(path, data, mode=0o600):
        new = path.with_name("." + path.name + ".tmp")
        new.write_bytes(data)
        new.chmod(mode)
        os.replace(new, path)

    def core_info(self, url, *args, **kwargs):
        if url == "http://supervisor/core/info":
            return {"result": "ok", "data": {"ip_address": "172.30.32.1", "port": 8123, "ssl": False}}
        raise AssertionError(url)

    def stop(self):
        # No map transaction may run when the old or failed worker is killed.
        with self.assertRaisesRegex(RuntimeError, "Operacja"):
            with installer.exclusive(self.floors / "lock"):
                pass
        self.worker = None
        self.workers.append("stop")

    def launch(self):
        with installer.exclusive(self.floors / "lock"):
            self.assertIsNone(self.worker)
        upgraded = self.bridge_file.read_bytes() != self.old_bridge
        self.worker = "upgraded" if upgraded else "previous"
        self.workers.append(self.worker)
        now = int(time.time())
        self.report = {"v": 2 if upgraded else 1, "t": now, "z": now, "b": 0, "p": 0,
                       "i": 7, "g": 7, "u": 8, "a": "parter", "h": SHA if upgraded else ""}
        if upgraded:
            (self.media / ("parter-7-" + SHA + ".png")).write_bytes(PNG)

    def http_open(self, req, timeout=None):
        url = urllib.parse.urlsplit(req.full_url if hasattr(req, "full_url") else req)
        self.http_calls.append(url)
        if url.netloc == "supervisor" and url.path == "/core/info":
            return io.BytesIO(json.dumps(self.core_info("http://supervisor/core/info")).encode())
        # Supervisor /core/api only proxies /api endpoints. /media is served by Core.
        self.assertIn(url.hostname, ("homeassistant", "172.30.32.1"))
        self.assertEqual(url.port, 8123)
        self.assertEqual(url.query, "authSig=example")
        self.assertEqual(url.path, "/media/local/viomi-native-preview/parter-7-" + SHA + ".png")
        self.assertFalse(hasattr(req, "get_header") and req.get_header("Authorization"))
        return io.BytesIO(b"wrong bytes" if self.wrong_image else PNG)

    def run_install(self):
        installer.install(self.sources, self.ws_tmp)

    def test_first_install_and_idempotent_second_run(self):
        self.run_install()
        self.assertEqual(self.worker, "upgraded")
        saved = (self.bridge_file.read_bytes(), self.card.read_bytes(), self.renderer.read_bytes())
        self.assertNotEqual(saved[0], self.old_bridge)
        self.assertNotEqual(saved[1], self.old_card)
        self.assertEqual(saved[2], (self.sources / "backend.py").read_bytes())
        expected_url = installer.RESOURCE + "?v=native-preview-" + hashlib.sha256(saved[1]).hexdigest()[:16]
        self.assertEqual(self.ha.resource_updates, [expected_url])
        self.run_install()
        self.assertEqual(self.workers, ["stop", "upgraded"])
        self.assertEqual(self.ha.resource_updates, [expected_url])
        self.assertEqual(len(self.ha.media_requests), 2)
        self.assertEqual(len(list(self.base.glob("preview-backup-*"))), 1)

    def assert_restored(self):
        self.assertEqual(self.worker, "previous")
        self.assertEqual(self.workers, ["stop", "upgraded", "stop", "previous"])
        self.assertEqual(self.bridge_file.read_bytes(), self.old_bridge)
        self.assertEqual(self.card.read_bytes(), self.old_card)
        self.assertFalse(self.renderer.exists())
        self.assertEqual(self.ha.resource["url"], self.start_url)

    def test_bad_media_bytes_roll_back(self):
        self.wrong_image = True
        with self.assertRaises(RuntimeError):
            self.run_install()
        self.assert_restored()
        self.assertEqual(self.ha.resource_updates, [])

    def test_other_resolved_file_is_rejected_before_get(self):
        self.ha.bad_path = True
        with self.assertRaises(RuntimeError):
            self.run_install()
        self.assert_restored()
        self.assertFalse(any(url.path.startswith("/media/") for url in self.http_calls))

    def test_fsync_failure_after_replace_restores_the_replaced_file(self):
        write = self.write_atomic
        failures = [self.bridge_file]

        def fails_after_replacing(path, data, mode=0o600):
            write(path, data, mode)
            if path in failures:
                failures.remove(path)
                raise OSError("directory sync failed after replace")

        self.fake_bridge.atomic.side_effect = fails_after_replacing
        with self.assertRaisesRegex(OSError, "directory sync"):
            self.run_install()
        self.assertEqual(self.bridge_file.read_bytes(), self.old_bridge)
        self.assertEqual(self.card.read_bytes(), self.old_card)
        self.assertFalse(self.renderer.exists())
        self.assertEqual(self.ha.resource["url"], self.start_url)
        self.assertEqual(self.worker, "previous")

    def test_resource_commit_lost_response_rolls_back_url_as_well(self):
        self.ha.fail_resource_commit = True
        with self.assertRaisesRegex(RuntimeError, "connection lost"):
            self.run_install()
        self.assert_restored()
        self.assertEqual(len(self.ha.resource_updates), 2)

    def test_pending_transaction_preserves_worker_files_and_resource(self):
        (self.floors / "pending.json").write_text("{}")
        with self.assertRaisesRegex(RuntimeError, "transakcj"):
            self.run_install()
        self.assertEqual(self.worker, "previous")
        self.assertEqual(self.workers, [])
        self.assertEqual(self.card.read_bytes(), self.old_card)
        self.assertEqual(self.ha.resource_updates, [])

    def test_floor_lock_preserves_running_worker(self):
        with installer.exclusive(self.floors / "lock"), self.assertRaisesRegex(RuntimeError, "Operacja"):
            self.run_install()
        self.assertEqual(self.worker, "previous")
        self.assertEqual(self.workers, [])


@unittest.skipUnless(Path("/proc/locks").exists() and sys.platform.startswith("linux"), "Linux worker lock")
class TestRealWorker(unittest.TestCase):
    def test_only_process_with_matching_script_args_and_lock_is_stopped(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            script = root / "floor-bridge.py"
            script.write_text("from pathlib import Path\nimport fcntl,time\n"
                              "p=Path(__file__).parent\nf=(p/'bridge.lock').open('a')\n"
                              "fcntl.flock(f, fcntl.LOCK_EX)\n(p/'ready').touch()\ntime.sleep(20)\n")
            with mock.patch.object(installer, "BASE", root), mock.patch.object(installer, "BRIDGE", script):
                proc = subprocess.Popen([sys.executable, str(script), "--worker"])
                try:
                    until = time.monotonic() + 5
                    while not (root / "ready").exists() and time.monotonic() < until:
                        time.sleep(0.02)
                    self.assertEqual(installer.worker_pid(), proc.pid)
                    installer.stop_worker()
                    self.assertLess(proc.wait(timeout=5), 0)
                    self.assertIsNone(installer.worker_pid())
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()


if __name__ == "__main__":
    unittest.main()

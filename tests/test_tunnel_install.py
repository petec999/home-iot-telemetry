"""Offline installer checks; all credentials, terminal input and API replies are synthetic."""
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "tunnel_install", Path(__file__).resolve().parents[1] / "home_assistant/install-tunnel.py")
tunnel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tunnel)

TUNNEL_ID = "tunnel_synthetic_example"
SECRET = "synthetic-key-not-a-real-credential"


class FakeTTY:
    def __init__(self, lines):
        self.lines = iter(lines)
        self.output = ""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def isatty(self):
        return True

    def write(self, text):
        self.output += text

    def flush(self):
        pass

    def readline(self):
        return next(self.lines, "")


class Supervisor:
    def __init__(self):
        self.installed = False
        self.state = "stopped"
        self.boot = "manual"
        self.options = {}
        self.events = []

    def __call__(self, path, body=None):
        self.events.append((path, body))
        if path == "/addons":
            return {"addons": [{"slug": tunnel.SLUG, "state": self.state}] if self.installed else []}
        if path == tunnel.APP + "/info":
            return {"options": dict(self.options), "state": self.state, "boot": self.boot}
        if path == "/store/addons/" + tunnel.SLUG + "/install":
            self.installed = True
        elif path == tunnel.APP + "/options":
            self.options.update(body.get("options", {}))
            self.boot = body.get("boot", self.boot)
        elif path == tunnel.APP + "/start":
            self.state = "started"
        elif path == tunnel.APP + "/stop":
            self.state = "stopped"
        return {}

    def mutations(self):
        return [(path, body) for path, body in self.events if body is not None]


class TunnelInstallTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.folder = self.root / "chatgpt_tunnel"
        self.supervisor = Supervisor()
        self.stdout = io.StringIO()
        self.addCleanup(patch.stopall)
        self.patch("api", side_effect=self.supervisor)
        self.runtime = self.patch("runtime_process", return_value=None)
        self.kill = self.patch("os.kill")
        self.pidfd_signal = self.patch("signal.pidfd_send_signal", create=True)
        self.ready = self.patch("wait_ready", side_effect=lambda: self.supervisor.events.append(("READY", None)))
        self.patch("Path", side_effect=lambda value: self.root if value == "/addons" else Path(value))
        sock = self.patch("socket.socket")
        sock.return_value.__enter__.return_value.connect_ex.return_value = 111
        patch.dict(tunnel.os.environ, {"SUPERVISOR_TOKEN": "synthetic-supervisor-token"}, clear=True).start()
        patch("sys.stdout", self.stdout).start()

    def patch(self, name, **kwargs):
        target = tunnel
        parts = name.split(".")
        for part in parts[:-1]:
            target = getattr(target, part)
        return patch.object(target, parts[-1], **kwargs).start()

    def terminal(self, lines=(TUNNEL_ID + "\n", "\n"), secret=SECRET):
        tty = FakeTTY(lines)
        opened = patch.object(tunnel, "open_terminal", return_value=tty).start()
        key = patch.object(tunnel.getpass, "getpass", return_value=secret).start()
        return tty, opened, key

    def existing(self, url="https://ha.example.test/api/mcp", allow_http="false", running=False):
        self.folder.mkdir()
        cfg = self.folder / "config.yaml"
        cfg.write_text(json.dumps(tunnel.manifest(url, allow_http)))
        self.supervisor.installed = True
        self.supervisor.state = "started" if running else "stopped"
        self.supervisor.options = {tunnel.ID: TUNNEL_ID, tunnel.KEY: SECRET}
        return cfg

    def assert_no_changes(self):
        self.assertEqual(self.supervisor.mutations(), [])
        self.kill.assert_not_called()
        self.pidfd_signal.assert_not_called()
        self.assertNotIn("Autostart włączony", self.stdout.getvalue())

    def test_new_configuration_uses_hidden_key_and_enables_boot_after_ready(self):
        tty, opened, key = self.terminal()
        tunnel.main(["--configure"])
        opened.assert_called_once_with()
        key.assert_called_once_with("Klucz API (wpis niewidoczny): ", stream=tty)
        self.assertEqual(self.supervisor.options, {tunnel.ID: TUNNEL_ID, tunnel.KEY: SECRET})
        manifest_text = (self.folder / "config.yaml").read_text()
        self.assertEqual(json.loads(manifest_text)["environment"][tunnel.PLAIN], "true")
        self.assertNotIn(SECRET, manifest_text + tty.output + self.stdout.getvalue())
        self.assertLess(self.supervisor.events.index(("READY", None)),
                        self.supervisor.events.index((tunnel.APP + "/options", {"boot": "auto"})))
        self.assertEqual(self.supervisor.boot, "auto")
        self.assertIn("Dodatek tunelu uruchomiony.", self.stdout.getvalue())
        self.assertIn("Połączenie z ChatGPT wymaga osobnego sprawdzenia.", self.stdout.getvalue())
        self.kill.assert_not_called()
        self.pidfd_signal.assert_not_called()

    def test_saved_configuration_is_reused_without_prompt_or_url_replacement(self):
        cfg = self.existing()
        before = cfg.read_bytes()
        opened = patch.object(tunnel, "open_terminal", side_effect=AssertionError("unexpected prompt")).start()
        tunnel.main(["--configure"])
        opened.assert_not_called()
        self.assertEqual(cfg.read_bytes(), before)
        self.assertEqual(self.supervisor.options[tunnel.KEY], SECRET)

    def test_complete_environment_needs_no_terminal(self):
        tunnel.os.environ.update({tunnel.ID: TUNNEL_ID, tunnel.KEY: SECRET, tunnel.URL: tunnel.DEFAULT_URL})
        opened = patch.object(tunnel, "open_terminal", side_effect=AssertionError("unexpected prompt")).start()
        tunnel.main(["--configure"])
        opened.assert_not_called()
        self.assertEqual(self.supervisor.boot, "auto")

    def test_invalid_or_incomplete_input_does_not_mutate(self):
        cases = [
            (["wrong-id\n", "\n"], SECRET),
            (["\n", "\n"], SECRET),
            ([TUNNEL_ID + "\n", "file:///tmp/not-an-endpoint\n"], SECRET),
            ([TUNNEL_ID + "\n", "http://user:secret@example.test/api/mcp\n"], SECRET),
            ([TUNNEL_ID + "\n", "https://example.test:invalid/api/mcp\n"], SECRET),
            ([TUNNEL_ID + "\n", "http://other.example.test/api/mcp\n"], SECRET),
            ([TUNNEL_ID + "\n", "\n"], ""),
            ([TUNNEL_ID + "\n", "\n"], "invalid key"),
            ([TUNNEL_ID + "\n"], SECRET),
        ]
        for lines, secret in cases:
            with self.subTest(lines=lines, secret_empty=not secret):
                self.terminal(lines, secret)
                with self.assertRaises(RuntimeError):
                    tunnel.main(["--configure"])
                self.assert_no_changes()
                self.assertFalse(self.folder.exists())

    def test_getpass_fallback_is_rejected_before_visible_read(self):
        tty, _, key = self.terminal()
        key.side_effect = lambda *args, **kwargs: tunnel.getpass.fallback_getpass("key: ", tty)
        with patch.object(tunnel.getpass, "_raw_input") as visible_read:
            with self.assertRaisesRegex(RuntimeError, "Nie można ukryć klucza"):
                tunnel.main(["--configure"])
        visible_read.assert_not_called()
        self.assertNotIn("may be echoed", tty.output)
        self.assert_no_changes()

    def test_no_terminal_refuses_without_changes(self):
        patch.object(tunnel, "open_terminal", side_effect=OSError("synthetic no tty")).start()
        with self.assertRaisesRegex(RuntimeError, "Brak interaktywnego terminala"):
            tunnel.main(["--configure"])
        self.assert_no_changes()

    @unittest.skipUnless(hasattr(os, "openpty"), "requires POSIX pseudoterminal")
    def test_terminal_reader_accepts_a_nonseekable_synthetic_pty(self):
        master, slave = os.openpty()
        raw_file = io.FileIO
        try:
            with patch.object(tunnel.io, "FileIO", side_effect=lambda *args: raw_file(os.dup(slave), "r+")) as opened:
                with tunnel.open_terminal() as tty:
                    self.assertTrue(tty.isatty())
                    tty.write("synthetic prompt: ")
                    tty.flush()
                    os.set_blocking(master, False)
                    self.assertIn(b"synthetic prompt", os.read(master, 100))
                    os.write(master, b"synthetic input\n")
                    self.assertEqual(tty.readline(), "synthetic input\n")
                opened.assert_called_once_with("/dev/tty", "r+")
        finally:
            os.close(slave)
            os.close(master)

    def test_foreground_runtime_requires_normal_migration_and_is_not_stopped(self):
        self.runtime.return_value = Path("/synthetic/123")
        with patch.object(tunnel, "migrate_settings") as migrate:
            with self.assertRaisesRegex(RuntimeError, "bez --configure"):
                tunnel.main(["--configure"])
        migrate.assert_not_called()
        self.assertEqual(self.supervisor.events, [])
        self.assert_no_changes()

    def test_runtime_started_during_prompt_is_not_duplicated_or_stopped(self):
        self.terminal()
        self.runtime.side_effect = [None, Path("/synthetic/123")]
        with self.assertRaisesRegex(RuntimeError, "bez --configure"):
            tunnel.main(["--configure"])
        self.assert_no_changes()
        self.assertFalse(self.folder.exists())

    def test_different_tunnel_id_is_refused(self):
        cfg = self.existing()
        before = cfg.read_bytes()
        tunnel.os.environ[tunnel.ID] = "tunnel_different_synthetic"
        with self.assertRaisesRegex(RuntimeError, "innego tunelu"):
            tunnel.main(["--configure"])
        self.assertEqual(cfg.read_bytes(), before)
        self.assert_no_changes()

    def test_existing_url_and_plaintext_setting_are_not_changed(self):
        cfg = self.existing(tunnel.DEFAULT_URL, "false")
        before = cfg.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "HARPOON_ALLOW_PLAINTEXT_HTTP"):
            tunnel.main(["--configure"])
        self.assertEqual(cfg.read_bytes(), before)
        self.assert_no_changes()

    def test_running_addon_with_different_key_is_not_replaced(self):
        self.existing(running=True)
        tunnel.os.environ[tunnel.KEY] = "different-synthetic-key"
        with self.assertRaisesRegex(RuntimeError, "inne dane dostępowe"):
            tunnel.main(["--configure"])
        self.assert_no_changes()
        self.assertEqual(self.supervisor.state, "started")

    def test_prompt_interrupt_does_not_report_success(self):
        _, _, key = self.terminal()
        key.side_effect = KeyboardInterrupt
        with self.assertRaisesRegex(RuntimeError, "Przerwano konfigurację"):
            tunnel.main(["--configure"])
        self.assert_no_changes()

    def test_readiness_failure_or_interrupt_does_not_enable_autostart(self):
        for failure in (RuntimeError("synthetic not ready"), KeyboardInterrupt()):
            with self.subTest(failure=type(failure).__name__):
                self.supervisor.events.clear()
                self.supervisor.installed = False
                self.terminal()
                self.ready.side_effect = failure
                with self.assertRaises(type(failure)):
                    tunnel.main(["--configure"])
                self.assertEqual(self.supervisor.boot, "manual")
                self.assertEqual(self.supervisor.state, "stopped")
                self.assertNotIn((tunnel.APP + "/options", {"boot": "auto"}), self.supervisor.events)
                self.assertNotIn("Autostart włączony", self.stdout.getvalue())
                self.kill.assert_not_called()

    def test_missing_configuration_points_to_configure(self):
        with self.assertRaisesRegex(RuntimeError, "--configure"):
            tunnel.main([])
        self.assert_no_changes()

    def test_secret_argument_is_rejected_without_echoing_it(self):
        with self.assertRaises(RuntimeError) as error:
            tunnel.main(["--configure", "--api-key", SECRET])
        self.assertNotIn(SECRET, str(error.exception) + self.stdout.getvalue())
        self.assertEqual(self.supervisor.events, [])
        self.assert_no_changes()


if __name__ == "__main__":
    unittest.main()

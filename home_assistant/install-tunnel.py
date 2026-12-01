#!/usr/bin/env python3
"""Migrate or locally configure the OpenAI MCP tunnel as a Home Assistant app."""
import getpass
import io
import json
import os
from pathlib import Path
import signal
import socket
import sys
import time
import warnings
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request


SLUG = "local_chatgpt_tunnel"
APP = "/addons/" + SLUG
PORT = 17822
ID = "CONTROL_PLANE_TUNNEL_ID"
KEY = "CONTROL_PLANE_API_KEY"
URL = "MCP_SERVER_URL"
PLAIN = "HARPOON_ALLOW_PLAINTEXT_HTTP"
FIELDS = (ID, KEY, URL, PLAIN)
DEFAULT_URL = "http://homeassistant.local:8123/api/mcp"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


# Local Supervisor credentials must only reach the Supervisor.
local_http = build_opener(ProxyHandler({}), NoRedirect())


def api(path, body=None):
    req = Request("http://supervisor" + path,
                  headers={"Authorization": "Bearer " + os.environ["SUPERVISOR_TOKEN"],
                           "Content-Type": "application/json"},
                  data=None if body is None else json.dumps(body).encode())
    try:
        with local_http.open(req, timeout=300) as response:
            result = json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"Supervisor {path}: HTTP {exc.code}") from None
    if result.get("result") != "ok":
        raise RuntimeError(f"Supervisor odrzucił operację {path}.")
    return result.get("data") or {}


def runtime_process():
    """Only select the operator's foreground runtime in this app's PID namespace."""
    candidates = []
    namespace = os.stat("/proc/self/ns/pid")
    for p in Path("/proc").iterdir():
        if not p.name.isdecimal():
            continue
        try:
            if p.stat().st_uid != os.geteuid() or not os.path.samestat(namespace, (p / "ns/pid").stat()):
                continue
            exe = os.readlink(p / "exe").removesuffix(" (deleted)")
            if Path(exe).name != "tunnel-client-runtime":
                continue
            args = (p / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
            if len(args) < 2 or args[1] != b"run":
                continue
            if len(args) > 2:
                raise RuntimeError("Ten proces używa dodatkowych flag. Pozostawiono go bez zmian.")
            candidates.append(p)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    if len(candidates) > 1:
        raise RuntimeError("Działa kilka procesów tunelu. Nie można jednoznacznie wybrać sesji.")
    return candidates[0] if candidates else None


def migrate_settings(process):
    if process is None:
        return {k: os.environ[k] for k in FIELDS if k in os.environ}
    # The caller selects exactly one runtime before opening its environment.
    fields = {}
    for record in (process / "environ").read_bytes().split(b"\0"):
        name, sep, value = record.partition(b"=")
        key = os.fsdecode(name)
        if sep and key in FIELDS:
            fields[key] = os.fsdecode(value)
    return fields


def manifest(url, allow_http):
    return dict(name="ChatGPT Tunnel", slug="chatgpt_tunnel", version="v0.0.21",
                description="Secure MCP Tunnel do Home Assistant", arch=["amd64", "aarch64"],
                image="ghcr.io/openai/tunnel-client", legacy=True, host_network=True,
                startup="application", boot="manual", options={},
                schema={ID: "str?", KEY: "password?"},
                environment={URL: url, PLAIN: allow_http, "HEALTH_LISTEN_ADDR": f"127.0.0.1:{PORT}"})


def validate_url(url):
    try:
        address = urlsplit(url)
        valid = (address.scheme in ("http", "https") and address.hostname
                 and not address.username and not address.password
                 and not any(c.isspace() or ord(c) < 32 for c in url))
        address.port  # Also reject an invalid port without echoing the supplied URL.
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError("Nieobsługiwany adres MCP.")
    return address


def read_api_key(tty):
    # getpass normally falls back to visible input if echo cannot be disabled.
    # Turn that warning into an error before the fallback reads anything.
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            return getpass.getpass("Klucz API (wpis niewidoczny): ", stream=tty).strip()
    except getpass.GetPassWarning:
        raise RuntimeError("Nie można ukryć klucza. Uruchom --configure w interaktywnym terminalu.") from None


def open_terminal():
    # A TTY cannot use the seekable buffer that open(..., "r+") creates.
    return io.TextIOWrapper(io.FileIO("/dev/tty", "r+"), encoding="utf-8", write_through=True)


def configure_settings(folder, settings):
    """Complete only missing values; never execute shell input or print credentials."""
    cfg = folder / "config.yaml"
    existing = json.loads(cfg.read_text()) if cfg.is_file() else {}
    current = existing.get("environment", {})
    states = {item["slug"]: item["state"] for item in api("/addons")["addons"]}
    if SLUG in states and not existing:
        raise RuntimeError("Nazwa dodatku jest już zajęta.")
    saved = api(APP + "/info").get("options", {}) if SLUG in states else {}
    values = dict(settings)
    if saved.get(ID) and values.get(ID) and saved[ID] != values[ID]:
        raise RuntimeError("Dodatek używa innego tunelu. Przerwano przed wprowadzeniem zmian.")
    for key in (URL, PLAIN):
        if key in values and key in current and values[key] != current[key]:
            raise RuntimeError("Istniejąca konfiguracja dodatku różni się od konfiguracji tunelu.")
        if key not in values and key in current:
            values[key] = current[key]
    for key in (ID, KEY):
        if not values.get(key) and saved.get(key):
            values[key] = saved[key]

    def validate_public():
        tunnel_id = values.get(ID, "")
        if (not tunnel_id.startswith("tunnel_") or len(tunnel_id) <= len("tunnel_")
                or any(c.isspace() or ord(c) < 32 for c in tunnel_id)):
            raise RuntimeError("Nieprawidłowy identyfikator tunelu; powinien zaczynać się od tunnel_.")
        address = validate_url(values[URL])
        if PLAIN not in values:
            values[PLAIN] = "true" if values[URL] == DEFAULT_URL else "false"
        if values[PLAIN] not in ("true", "false"):
            raise RuntimeError("HARPOON_ALLOW_PLAINTEXT_HTTP musi mieć wartość true lub false.")
        if address.scheme == "http" and values[PLAIN] != "true":
            raise RuntimeError("Ten adres HTTP wymaga HARPOON_ALLOW_PLAINTEXT_HTTP=true. Ustaw tę opcję jawnie albo użyj HTTPS.")
        if existing and existing != manifest(values[URL], values[PLAIN]):
            raise RuntimeError("Istniejąca konfiguracja dodatku różni się od konfiguracji tunelu.")

    if any(not values.get(key) for key in (ID, KEY, URL)):
        try:
            # Use the terminal even when the script itself came from a pipe.
            with open_terminal() as tty:
                if not tty.isatty():
                    raise OSError("no tty")

                def ask(prompt):
                    tty.write(prompt)
                    tty.flush()
                    line = tty.readline()
                    if not line:
                        raise EOFError
                    return line.strip()

                if not values.get(ID):
                    values[ID] = ask("Identyfikator tunelu (tunnel_…): ")
                if not values.get(URL):
                    values[URL] = ask(f"Adres MCP [{DEFAULT_URL}]: ") or DEFAULT_URL
                validate_public()
                if not values.get(KEY):
                    values[KEY] = read_api_key(tty)
        except (EOFError, KeyboardInterrupt):
            raise RuntimeError("Przerwano konfigurację. Nie wprowadzono zmian.") from None
        except OSError:
            raise RuntimeError("Brak interaktywnego terminala. Uruchom --configure w Advanced SSH & Web Terminal.") from None
    validate_public()
    if not values.get(KEY) or any(c.isspace() or ord(c) < 32 for c in values[KEY]):
        raise RuntimeError("Klucz API jest pusty albo ma nieprawidłowe znaki.")
    return values


def wait_ready():
    for _ in range(90):
        try:
            with local_http.open(f"http://127.0.0.1:{PORT}/readyz", timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("Brak gotowości usługi. Sprawdź dziennik dodatku ChatGPT Tunnel.")


def install(folder, settings):
    cfg = folder / "config.yaml"
    existing = json.loads(cfg.read_text()) if cfg.is_file() else {}
    current = existing.get("environment", {})
    url = settings.get(URL) or current.get(URL)
    allow_http = settings.get(PLAIN, current.get(PLAIN, "false"))
    if not url:
        raise RuntimeError("Brak działającego tunelu i zapisanej konfiguracji. Uruchom ten skrypt z --configure.")
    validate_url(url)
    wanted = manifest(url, allow_http)
    if existing and existing != wanted:
        raise RuntimeError("Istniejąca konfiguracja dodatku różni się od konfiguracji tunelu.")
    states = {item["slug"]: item["state"] for item in api("/addons")["addons"]}
    if SLUG in states and not existing:
        raise RuntimeError("Nazwa dodatku jest już zajęta.")
    saved = api(APP + "/info").get("options", {}) if SLUG in states else {}
    if saved.get(ID) and settings.get(ID) and settings[ID] != saved[ID]:
        raise RuntimeError("Dodatek używa innego tunelu. Przerwano przed wprowadzeniem zmian.")
    options = {k: settings.get(k) or saved.get(k) for k in (ID, KEY)}
    if not options[KEY] or not (options[ID] or "").startswith("tunnel_"):
        raise RuntimeError("Brak danych tunelu. Użyj --configure albo uruchom skrypt w drugim oknie dodatku z działającym tunelem.")
    running = states.get(SLUG) == "started"
    if running and any(options[k] != saved.get(k) for k in options):
        raise RuntimeError("Działający dodatek ma inne dane dostępowe. Zachowano obie sesje.")
    if not running:
        with socket.socket() as check:
            if check.connect_ex(("127.0.0.1", PORT)) == 0:
                raise RuntimeError(f"Port {PORT} jest już zajęty.")
    if not existing:
        folder.mkdir(exist_ok=True)
        with cfg.open("x") as file:
            file.write(json.dumps(wanted, indent=2) + "\n")
    if SLUG not in states:
        print("Instaluję oficjalny obraz OpenAI…", flush=True)
        api("/store/reload", {})
        api("/store/addons/" + SLUG + "/install", {})
    if not running:
        api(APP + "/options", {"options": options})
        api(APP + "/start", {})
    try:
        wait_ready()
        api(APP + "/options", {"boot": "auto"})
        info = api(APP + "/info")
        if info.get("boot") != "auto" or info.get("state") != "started":
            raise RuntimeError("Supervisor nie potwierdził autostartu i działania dodatku.")
    except (OSError, RuntimeError, KeyboardInterrupt):
        if not running:
            api(APP + "/stop", {})
        raise


def process_identity(process):
    # Linux stat field 22 identifies the lifetime of the process, including when
    # the shell suspended it. Names can contain spaces or closing parentheses.
    start_time = (process / "stat").read_text().rsplit(")", 1)[1].split()[19]
    return start_time, os.readlink(process / "exe")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print("Bez opcji: przenieś działający tunel. --configure: uzupełnij dane lokalnie; klucz wpisuje się niewidocznie.")
        return
    if args not in ([], ["--configure"]):
        raise RuntimeError("Dozwolona opcja: --configure. Nie podawaj klucza API w poleceniu.")
    configure = args == ["--configure"]
    if not os.environ.get("SUPERVISOR_TOKEN"):
        raise RuntimeError("Uruchom w Advanced SSH & Web Terminal w Home Assistant.")
    root = next((p for p in map(Path, ("/addons", "/local_apps")) if p.is_dir()), None)
    if not root:
        raise RuntimeError("Ten terminal nie udostępnia katalogu lokalnych dodatków.")
    process = runtime_process()
    if configure and process:
        raise RuntimeError("Tunel już działa w tym terminalu. Uruchom ten skrypt bez --configure, aby go przenieść.")
    if configure:
        settings = configure_settings(root / "chatgpt_tunnel", migrate_settings(None))
        if runtime_process():
            raise RuntimeError("W terminalu uruchomiono tunel. Uruchom ten skrypt bez --configure, aby go przenieść.")
    identity = process_identity(process) if process else None
    handle = None
    if process and hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
        handle = os.pidfd_open(int(process.name))
    try:
        if process and process_identity(process) != identity:
            raise RuntimeError("Proces tunelu zmienił się. Uruchom instalator ponownie.")
        install(root / "chatgpt_tunnel", settings if configure else migrate_settings(process))
        if process:
            try:
                for sig in (signal.SIGTERM, signal.SIGCONT):
                    if handle is not None:
                        signal.pidfd_send_signal(handle, sig)
                    elif process_identity(process) == identity:
                        os.kill(int(process.name), sig)
            except (FileNotFoundError, ProcessLookupError):
                pass
        print("Dodatek tunelu uruchomiony. Autostart włączony. Możesz zamknąć terminal.")
        print("Połączenie z ChatGPT wymaga osobnego sprawdzenia.")
    finally:
        if handle is not None:
            os.close(handle)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Przerwano instalator. Nie potwierdzono ukończenia konfiguracji.")
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))

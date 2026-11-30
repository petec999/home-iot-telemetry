#!/usr/bin/env python3
"""Move the running OpenAI MCP tunnel in Advanced SSH & Web Terminal to an HA app."""
import json
import os
from pathlib import Path
import signal
import socket
import sys
import time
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
        raise RuntimeError("Brak działającego tunelu w tej sesji dodatku i brak zapisanej konfiguracji.")
    address = urlsplit(url)
    if address.scheme not in ("http", "https") or not address.hostname or address.username or address.password:
        raise RuntimeError("Nieobsługiwany adres MCP.")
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
        raise RuntimeError("Nie znaleziono ustawień. Uruchom polecenie w drugim oknie tego samego dodatku z działającym tunelem.")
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
    except (OSError, RuntimeError):
        if not running:
            api(APP + "/stop", {})
        raise


def process_identity(process):
    # Linux stat field 22 identifies the lifetime of the process, including when
    # the shell suspended it. Names can contain spaces or closing parentheses.
    start_time = (process / "stat").read_text().rsplit(")", 1)[1].split()[19]
    return start_time, os.readlink(process / "exe")


def main():
    if not os.environ.get("SUPERVISOR_TOKEN"):
        raise RuntimeError("Uruchom w Advanced SSH & Web Terminal w Home Assistant.")
    root = next((p for p in map(Path, ("/addons", "/local_apps")) if p.is_dir()), None)
    if not root:
        raise RuntimeError("Ten terminal nie udostępnia katalogu lokalnych dodatków.")
    process = runtime_process()
    identity = process_identity(process) if process else None
    handle = None
    if process and hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
        handle = os.pidfd_open(int(process.name))
    try:
        if process and process_identity(process) != identity:
            raise RuntimeError("Proces tunelu zmienił się. Uruchom instalator ponownie.")
        install(root / "chatgpt_tunnel", migrate_settings(process))
        if process:
            try:
                for sig in (signal.SIGTERM, signal.SIGCONT):
                    if handle is not None:
                        signal.pidfd_send_signal(handle, sig)
                    elif process_identity(process) == identity:
                        os.kill(int(process.name), sig)
            except (FileNotFoundError, ProcessLookupError):
                pass
        print("Tunel gotowy. Autostart włączony. Możesz zamknąć terminal.")
    finally:
        if handle is not None:
            os.close(handle)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))

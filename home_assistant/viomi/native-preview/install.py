#!/usr/bin/env python3
"""Install a verified native floor preview on an existing Viomi Home Assistant dashboard."""
import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

REPO = 'https://raw.githubusercontent.com/petec999/home-iot-telemetry/'
PROJECT = 'home_assistant/viomi/native-preview/'
BASE = Path('/config/viomi-map-manager')
FLOORS = BASE / 'floor-control'
BRIDGE = BASE / 'floor-bridge.py'
RENDERER = BASE / 'viomi_native_preview.py'
CARD = Path('/config/www/viomi/viomi-room-map.js')
MEDIA = Path('/media/viomi-native-preview')
RESOURCE = '/local/viomi/viomi-room-map.js'
WS_HELPER = REPO + '626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py'
MODULES = ('backend.py', 'patch_bridge.py', 'patch_card.py')


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def download(url, limit=512 * 1024):
    with urllib.request.urlopen(url, timeout=35) as response:
        data = response.read(limit + 1)
    require(0 < len(data) <= limit, 'Nieprawidłowy rozmiar pobranego pliku')
    return data


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@contextlib.contextmanager
def exclusive(path, timeout=0):
    require(not path.is_symlink(), 'Nieprawidłowy plik blokady')
    with path.open('a') as handle:
        end = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                require(time.monotonic() < end, 'Operacja Viomi w toku (' + path.name + ').')
                time.sleep(0.3)
        yield


def get_report(bridge):
    return json.loads(bridge.get_text(bridge.STAT))


def can_install(bridge):
    require(not (FLOORS / 'pending.json').exists(), 'Najpierw zakończ trwającą transakcję Floor Control.')
    status = get_report(bridge)
    require(not status.get('p') and not status.get('b'), 'Mostek wykonuje operację.')
    require(bridge.state()['state'] in ('docked', 'idle'), 'Poczekaj na zakończenie pracy robota.')


def same_path_fd(pid, path):
    lock_stat = path.stat()
    for fd in Path('/proc', str(pid), 'fd').iterdir():
        try:
            st = fd.stat()
        except FileNotFoundError:
            continue
        if (st.st_dev, st.st_ino) == (lock_stat.st_dev, lock_stat.st_ino):
            return True
    return False


def worker_pid():
    lock_path = BASE / 'bridge.lock'
    with lock_path.open('a') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            return None
        candidates = []
        for p in Path('/proc').iterdir():
            if not p.name.isdigit():
                continue
            try:
                args = (p/'cmdline').read_bytes().split(b'\x00')
                if len(args) == 4 and args[1:] == [os.fsencode(BRIDGE), b'--worker', b'']:
                    if Path(os.fsdecode(args[0])).name.startswith('python') and same_path_fd(p.name, lock_path):
                        candidates.append(int(p.name))
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                continue
        require(len(candidates) == 1, 'Nie można jednoznacznie ustalić procesu mostka. Nie zatrzymano procesu.')
        return candidates[0]


def stop_worker():
    pid = worker_pid()
    if pid is None:
        return
    # Holding floor-control/lock excludes every robot job. Signal only the named worker.
    os.kill(pid, signal.SIGTERM)
    with exclusive(BASE/'bridge.lock', timeout=12):
        pass


@contextlib.contextmanager
def websocket(bridge, tmp):
    helper = tmp / 'ha_ws_client.py'
    if not helper.exists():
        helper.write_bytes(download(WS_HELPER))
    client = load(helper, 'ha_ws_client').WS('supervisor', 80, '/core/websocket')
    try:
        require(client.recv().get('type') == 'auth_required', 'Brak WebSocket HA')
        client.send({'type':'auth', 'access_token':bridge.token()})
        require(client.recv().get('type') == 'auth_ok', 'Brak autoryzacji WebSocket HA')
        yield client
    finally:
        client.close()


def card_resource(ws):
    matches = [item for item in ws.call('lovelace/resources')
               if item.get('url', '').split('?', 1)[0] == RESOURCE]
    require(len(matches) == 1 and matches[0].get('type', matches[0].get('res_type')) == 'module',
            'Brak jednoznacznego zasobu JS karty Viomi')
    return matches[0]


def resource_url(ws, resource, url):
    ws.call('lovelace/resources/update', resource_id=resource['id'], res_type='module', url=url)
    require(card_resource(ws)['url'] == url, 'HA nie potwierdził wersji karty')


def preview_file(status):
    floor = status.get('a')
    if not floor and status.get('c') == 1:
        floor = 'candidate'
    mid = status.get('i')
    grid = status.get('h')
    require(floor in ('parter', 'pietro', 'candidate') and type(mid) is int and 0 < mid <= 0xffffffff
            and isinstance(grid, str) and re.fullmatch('[a-f0-9]{64}', grid),
            'Brak zweryfikowanego podglądu z odczytu SSH. ' + str(status.get('m', '')))
    if floor != 'candidate':
        require(mid == status.get('g' if floor == 'parter' else 'u'), 'Rozbieżne ID podglądu i kopii')
    return f'{floor}-{mid}-{grid}.png'


def wait_preview(bridge, since):
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        report = get_report(bridge)
        if (report.get('v') == 2 and report.get('t', 0) >= since and not report.get('b')
                and not report.get('p') and report.get('z', 0) >= since):
            return report, preview_file(report)
        time.sleep(1)
    report = get_report(bridge)
    raise RuntimeError('Brak nowego odczytu mapy z mostka. ' + str(report.get('m', '')))


def check_media(ws, bridge, filename):
    local = MEDIA / filename
    ident = 'media-source://media_source/local/viomi-native-preview/' + filename
    result = ws.call('media_source/resolve_media', media_content_id=ident)
    url = urllib.parse.urlsplit(result['url'])
    safe_path = '/media/local/viomi-native-preview/' + filename
    require(urllib.parse.unquote(url.path) == safe_path and not url.fragment, 'Nieoczekiwana ścieżka mediów HA')
    # Supervisor forwards /core/api, but local media is served by Core itself.
    # The media source signs the URL; no Supervisor token goes to this host.
    require(bool(urllib.parse.parse_qs(url.query).get('authSig')), 'Brak podpisu adresu obrazu')
    info = bridge.request('http://supervisor/core/info')['data']
    port = int(info['port'])
    require(0 < port <= 65535, 'Nieprawidłowy port Core')
    scheme = 'https' if info['ssl'] else 'http'
    endpoint = f'{scheme}://homeassistant:{port}{url.path}?{url.query}'
    with urllib.request.build_opener(bridge.NoRedirect()).open(endpoint, timeout=25) as response:
        received = response.read(8 * 1024 * 1024 + 1)
    require(received.startswith(b'\x89PNG\r\n\x1a\n') and len(received) <= 8 * 1024 * 1024
            and received == local.read_bytes(), 'Obraz z HA różni się od lokalnego podglądu')


def install(sources, tmp):
    bridge = load(BRIDGE, 'installed_floor_bridge')
    bridge.token()
    require(MEDIA.parent.is_dir(), 'Dodatek terminala potrzebuje dostępu do /media')
    with exclusive(BASE/'native-preview-install.lock'), websocket(bridge, tmp) as ws:
        can_install(bridge)
        resource = card_resource(ws)
        paths = (BRIDGE, CARD, RENDERER)
        require(all(not path.is_symlink() for path in paths) and BRIDGE.is_file() and CARD.is_file(),
                'Nieoczekiwana ścieżka plików instalacji')
        original = {p: p.read_bytes() if p.exists() else None for p in paths}
        modes = {p: mode(p) if p.exists() else 0o600 for p in paths}
        patch_bridge = load(sources/'patch_bridge.py', 'preview_patch_bridge')
        patch_card = load(sources/'patch_card.py', 'preview_patch_card')
        updated = {BRIDGE:patch_bridge.apply_patch(original[BRIDGE].decode()).encode(),
                   CARD:patch_card.transform_js(original[CARD].decode()).encode(),
                   RENDERER:(sources/'backend.py').read_bytes()}
        for p in (BRIDGE, RENDERER):
            compile(updated[p], str(p), 'exec')
        if shutil.which('node'):
            js = tmp/'card.js'
            js.write_bytes(updated[CARD])
            subprocess.run(['node', '--check', str(js)], check=True)
        version = RESOURCE + '?v=native-preview-' + hashlib.sha256(updated[CARD]).hexdigest()[:16]
        current = get_report(bridge)
        if original == updated and resource['url'] == version and current.get('v') == 2 and current.get('h'):
            require(0 <= time.time() - current.get('t', 0) < 75, 'Brak świeżej odpowiedzi mostka')
            check_media(ws, bridge, preview_file(current))
            print('OK: zweryfikowany podgląd jest już dostępny w HA.')
            return
        backup = BASE / ('preview-backup-' + str(time.time_ns()))
        backup.mkdir(mode=0o700)
        for p, data in original.items():
            if data is not None:
                bridge.atomic(backup/p.name, data)
        bridge.atomic(backup/'resource.json', json.dumps(resource).encode())
        print('Kopia instalacji:', backup, flush=True)
        stopped = False
        touched = []
        try:
            with exclusive(FLOORS/'lock'):
                can_install(bridge)
                require(all((p.read_bytes() if p.exists() else None) == original[p] for p in paths),
                        'Pliki zmieniły się podczas instalacji')
                require(card_resource(ws)['url'] == resource['url'], 'Zasób karty został zmieniony')
                stop_worker()
                stopped = True
                for p in (RENDERER, BRIDGE, CARD):
                    if updated[p] != original[p]:
                        touched.append(p)
                        bridge.atomic(p, updated[p], modes[p])
            since = int(time.time())
            bridge.launch()
            report, filename = wait_preview(bridge, since)
            # Reading both native samples can take longer than the WS heartbeat.
            with websocket(bridge, tmp) as publish_ws:
                check_media(publish_ws, bridge, filename)
                require(card_resource(publish_ws)['url'] == resource['url'], 'Zasób karty zmienił się równocześnie')
                resource_url(publish_ws, resource, version)
            print('OK: obraz PNG pobrany przez Home Assistant i zgodny z odczytem.',
                  'ID', report['i'], 'SHA256 siatki', report['h'])
            print('Odśwież pulpit (Ctrl+F5). Potwierdź obraz i fizyczne położenie robota.')
        except BaseException:
            if stopped:
                with exclusive(FLOORS/'lock', timeout=90):
                    require(not (FLOORS/'pending.json').exists(), 'Przerwana transakcja. Kopia: ' + str(backup))
                    stop_worker()
                    for p in reversed(touched):
                        actual = p.read_bytes() if p.is_file() else None
                        if actual == original[p]:
                            continue
                        require(actual == updated[p], 'Równoczesna zmiana pliku ' + str(p))
                        if original[p] is None:
                            p.unlink()
                        else:
                            bridge.atomic(p, original[p], modes[p])
                bridge.launch()
                # The update may have been committed by HA even if its socket broke.
                with websocket(bridge, tmp) as recovery_ws:
                    if card_resource(recovery_ws)['url'] == version and resource['url'] != version:
                        resource_url(recovery_ws, resource, resource['url'])
                print('Przywrócono poprzednią wersję mostka i karty.', flush=True)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', required=True)
    parser.add_argument('--ref', help='40-znakowy SHA wersji GitHub, z której pobrać pliki poprawki')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='viomi-preview-') as d:
        temp = Path(d)
        sources = Path(__file__).resolve().parent
        if args.ref:
            require(re.fullmatch('[0-9a-f]{40}', args.ref), 'Podaj pełny SHA wersji')
            sources = temp/'sources'
            sources.mkdir()
            for name in MODULES:
                (sources/name).write_bytes(download(REPO + args.ref + '/' + PROJECT + name))
        install(sources, temp)


if __name__ == '__main__':
    main()

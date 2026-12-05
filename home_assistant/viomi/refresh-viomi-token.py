#!/usr/bin/env python3
"""Refresh existing Viomi HA entries via authorized SSH. Never print tokens."""
import argparse
import copy
import datetime
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

HOST = '192.168.1.129'
MAC = '64:90:c1:6c:81:08'


def parse_token(raw):
    if re.fullmatch(rb'[0-9a-fA-F]{32}', raw.strip()):
        value = raw.strip().decode('ascii').lower()
    elif len(raw) == 16:
        value = raw.hex()
    elif raw.endswith((b'\r\n', b'\n', b'\r')):
        # Stock Viomi V8 0017 writes 16 printable ASCII token bytes
        # followed by a line terminator. Encode the bytes, not the terminator.
        line = raw[:-2] if raw.endswith(b'\r\n') else raw[:-1]
        if len(line) != 16 or not all(32 <= x <= 126 for x in line):
            raise ValueError('Nieznany format device.token')
        value = line.hex()
    else:
        raise ValueError('Nieznany format device.token')
    if value in ('0' * 32, 'f' * 32):
        raise ValueError('Token domyslny lub pusty')
    return value


def read_robot():
    cmd = ['ssh', '-T', '-o', 'ConnectTimeout=8', '-o', 'NumberOfPasswordPrompts=1',
           '-o', 'HostKeyAlgorithms=+ssh-rsa', '-o', 'PubkeyAcceptedAlgorithms=+ssh-rsa',
           '-o', 'MACs=+hmac-sha1', '-o', 'StrictHostKeyChecking=ask', 'root@' + HOST,
           'cat /sys/class/net/wlan0/address && cat /etc/miio/device.token']
    print('SSH do Viomi: wpisz haslo roota, jesli zapyta.', flush=True)
    p = subprocess.run(cmd, stdout=subprocess.PIPE, timeout=120)
    if p.returncode:
        raise RuntimeError('SSH nieudane; nie zmieniono HA')
    mac, sep, raw = p.stdout.partition(b'\n')
    if not sep or mac.decode('ascii', 'replace').strip().lower() != MAC:
        raise ValueError('Nie zgadza sie MAC robota; nie zmieniono HA')
    return parse_token(raw)


def plan(original, token):
    out = copy.deepcopy(original)
    entries = out['data']['entries']
    local = [e for e in entries if e.get('domain') == 'xiaomi_viomi' and e.get('data', {}).get('host') == HOST]
    maps = [e for e in entries if e.get('domain') == 'robot_vacuum_map' and e.get('data', {}).get('host') == HOST]
    if len(local) != 1 or len(maps) > 1:
        raise ValueError('Niejednoznaczna konfiguracja Viomi; nic nie zmieniono')
    changes = []
    for entry in local + maps:
        data = entry['data']
        options = entry.get('options', {})
        if not isinstance(options, dict) or options.get('host', HOST) != HOST:
            raise ValueError('Niezgodne opcje wpisu; nic nie zmieniono')
        targets = [data] + ([options] if 'token' in options else [])
        if any(not isinstance(d.get('token'), str) or not re.fullmatch(r'[0-9a-fA-F]{32}', d['token']) for d in targets):
            raise ValueError('Nieznany format konfiguracji; nic nie zmieniono')
        if any(d['token'].lower() != token for d in targets):
            for d in targets:
                d['token'] = token
            changes.append(entry['domain'])
    return out, changes


def atomic(path, content):
    st = path.stat()
    fd, tmp = tempfile.mkstemp(prefix='.viomi-token-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), stat.S_IMODE(st.st_mode))
            os.fchown(f.fileno(), st.st_uid, st.st_gid)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def backup(path, raw):
    folder = path.parent.parent / 'viomi-token-backups'
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('Niebezpieczny katalog kopii')
    folder.chmod(0o700)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    name = folder / ('core.config_entries-' + stamp + '.json')
    fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    return name


def selftest():
    a, b = '12' * 16, '34' * 16
    assert parse_token(bytes.fromhex(a)) == a
    assert parse_token((a.upper() + '\n').encode()) == a
    sample = b'Ab9-xy_Q!2345678'
    assert len(sample) == 16
    for ending in (b'', b'\n', b'\r\n', b'\r'):
        assert parse_token(sample + ending) == sample.hex()
    # Do not strip a real byte from a binary token.
    binary = bytes(range(1, 16)) + b'\n'
    assert parse_token(binary) == binary.hex()
    for raw in (b'', b'bad', b'\x00' * 16, b'ff' * 16,
                sample + b'x', sample + b'\n\n', b'\x01' * 16 + b'\n'):
        try:
            parse_token(raw)
        except ValueError:
            pass
        else:
            raise AssertionError('Invalid token accepted')
    orig = {'data': {'entries': [
        {'domain': 'xiaomi_viomi', 'data': {'host': HOST, 'token': a}, 'entry_id': 'local'},
        {'domain': 'robot_vacuum_map', 'data': {'host': HOST, 'token': a}, 'options': {'token': a}},
        {'domain': 'robot_vacuum_map', 'data': {'host': '192.168.1.200', 'token': a}},
        {'domain': 'other', 'data': {'host': HOST, 'token': a}}]}}
    out, changes = plan(orig, b)
    assert changes == ['xiaomi_viomi', 'robot_vacuum_map']
    assert out['data']['entries'][0]['entry_id'] == 'local'
    assert out['data']['entries'][0]['data']['token'] == b
    assert out['data']['entries'][1]['options']['token'] == b
    assert out['data']['entries'][2:] == orig['data']['entries'][2:]
    assert orig['data']['entries'][0]['data']['token'] == a
    assert plan(out, b)[1] == []
    try:
        plan({'data': {'entries': []}}, b)
    except ValueError:
        pass
    else:
        raise AssertionError('Missing entry accepted')
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / '.storage' / 'core.config_entries'
        p.parent.mkdir()
        p.write_bytes(b'old')
        p.chmod(0o600)
        saved = backup(p, b'old')
        atomic(p, b'new')
        assert saved.read_bytes() == b'old' and p.read_bytes() == b'new'
        assert stat.S_IMODE(saved.stat().st_mode) == 0o600
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
    print('PASS: token, selekcja wpisow, kopia, zapis atomowy')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply', action='store_true')
    p.add_argument('--self-test', action='store_true')
    args = p.parse_args()
    selftest()
    if args.self_test:
        return
    path = Path('/config/.storage/core.config_entries')
    if not path.is_file() or path.is_symlink():
        raise ValueError('Uruchom w terminalu HA')
    token = read_robot()
    _, changes = plan(json.loads(path.read_bytes()), token)
    if not changes:
        print('Token juz zgodny. Nie zmieniono HA; potrzebna inna diagnostyka MiIO.')
        return
    print('Rozny token w:', ', '.join(changes), flush=True)
    if not args.apply:
        print('DRY RUN - bez zmian. Uzyj --apply.')
        return
    print('Zatrzymuje HA Core na czas bezpiecznej aktualizacji.', flush=True)
    subprocess.run(['ha', 'core', 'stop'], check=True)
    safe_to_start = True
    try:
        raw = path.read_bytes()
        updated, changes = plan(json.loads(raw), token)
        if changes:
            saved = backup(path, raw)
            print('Prywatna kopia:', saved, flush=True)
            new = (json.dumps(updated, ensure_ascii=False, indent=2) + '\n').encode()
            try:
                atomic(path, new)
                if path.read_bytes() != new:
                    raise RuntimeError('Nieudana weryfikacja zapisu')
            except BaseException:
                safe_to_start = False
                atomic(path, raw)
                safe_to_start = path.read_bytes() == raw
                raise
            print('Zaktualizowano:', ', '.join(changes), flush=True)
    finally:
        if safe_to_start:
            subprocess.run(['ha', 'core', 'start'], check=True)
        else:
            print('UWAGA: HA pozostawiony zatrzymany; sprawdz kopie konfiguracji.', flush=True)
    print('SUCCESS: HA uruchomiony. Sprawdz encje Viomi.')


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as e:
        # Do not echo arbitrary subprocess arguments or configuration values.
        if isinstance(e, (ValueError, RuntimeError)) and not isinstance(e, json.JSONDecodeError):
            raise SystemExit(str(e)) from None
        raise SystemExit('Przerwano: ' + type(e).__name__ + '. Sprawdz ostatni etap; token nie jest wyswietlany.') from None

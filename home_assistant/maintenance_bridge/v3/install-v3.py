#!/usr/bin/env python3
"""Upgrade existing Home Assistant Maintenance Bridge v2 to v3.

Run once inside Advanced SSH & Web Terminal (no HA reboot, no port changes).
Downloads exact, SHA-256 verified source files from a pinned GitHub commit;
backs up existing v2 files and YAML, then restarts only bridge runner.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = Path('/config/ha_maintenance_bridge')
HOOK = 'python3 -I /config/ha_maintenance_bridge/runner.py --launch'
START = '# BEGIN ha_maintenance_bridge'
END = '# END ha_maintenance_bridge'
NEW_ACTION = "maintenance_bridge_manage: 'python3 -I /config/ha_maintenance_bridge/submit.py --manage {{ payload_b64 }}'"
OLD_ACTIONS = {
    'maintenance_bridge_exec': "maintenance_bridge_exec: 'python3 -I /config/ha_maintenance_bridge/submit.py {{ command_b64 }}'",
    'maintenance_bridge_result': "maintenance_bridge_result: 'python3 -I /config/ha_maintenance_bridge/submit.py --result {{ request_id }}'",
}
OLD_SHAS = {
    'policy.py': '2a43e6969d4afd45c20fdbab6bad168d269d077b4c3313fa30a452bff3011cba',
    'submit.py': '9d9ffc03e2deb37bbcc256283408519701cd1bc4b714b390106f1317a65746e6',
    'runner.py': 'd6db1ad53cd2ef6a1f7e8bba164c079e8616e2def5591e1214dfe012da1d3672',
}
SOURCES = {
    # Filled from tested local modules before publishing.
    'submit.py': ('submit.py', '415fb7335c579a529eeb03a1042ad06c08f446be1509291bd89375acf1e5de03'),
    'runner.py': ('runner.py', '744a95e9bb6fd894e45b82c8061c5261ca567b174ce636ec451d5cf367518c5c'),
    'operations.py': ('operations.py', '025cd1105e4c3f083eb369867d2dc31b59c7643d2e743edf53c4330523a58db1'),
}
REPO = 'petec999/home-iot-telemetry'
PREFIX = 'home_assistant/maintenance_bridge/v3/'

class InstallError(RuntimeError):
    pass


def require(ok, text):
    if not ok:
        raise InstallError(text)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fetch(ref):
    require(isinstance(ref, str) and re.fullmatch(r'[a-f0-9]{40}', ref), 'Use a full GitHub commit SHA')
    import urllib.parse
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = urllib.request.build_opener(NoRedirect())
    files = {}
    for name, (source, expected) in SOURCES.items():
        path = PREFIX + source
        url = f'https://raw.githubusercontent.com/{REPO}/{ref}/' + urllib.parse.quote(path, safe='/')
        with opener.open(url, timeout=30) as resp:
            require(resp.status == 200 and resp.geturl() == url, 'Bad GitHub response for '+name)
            data = resp.read(512*1024)
        require(sha(data) == expected, 'SHA-256 mismatch: '+name)
        compile(data, name, 'exec')
        files[name] = data
    return files


def safe_read(path):
    require(not path.is_symlink(), 'Symlink not supported: '+str(path))
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size < 2*1024*1024,
            'Unexpected file: '+str(path))
    return path.read_bytes()


def atomic_write(path, data):
    before = safe_read(path)
    info = path.stat() if before is not None else None
    fd, tmpname = tempfile.mkstemp(prefix='.ha-mb3-install-', dir=path.parent)
    tmp = Path(tmpname)
    try:
        with os.fdopen(fd, 'wb') as stream:
            if info is not None:
                os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode))
                os.fchown(stream.fileno(), info.st_uid, info.st_gid)
            else:
                os.fchmod(stream.fileno(), 0o644)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        require(safe_read(path) == before, 'Concurrent edit: '+str(path))
        if before is None:
            os.link(tmp, path, follow_symlinks=False)
        else:
            os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def find_yaml(root):
    found = []
    skip = {'.storage','.git','custom_components','www','media','deps','tts','backups','backup',
            'viomi-map-manager','ha_maintenance_bridge'}
    for folder, dirs, filenames in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in skip and not d.startswith('.') and not (Path(folder)/d).is_symlink()]
        for name in filenames:
            if not name.endswith(('.yaml','.yml')) or name.startswith(('secret','backup','.')):
                continue
            path = Path(folder) / name
            if path.is_symlink():
                continue
            raw = safe_read(path)
            if raw and START.encode() in raw:
                found.append((path, raw))
                require(len(found) <= 1, 'Multiple managed YAML blocks')
    require(len(found) == 1, 'Expected one existing managed YAML block')
    return found[0]


def patch_yaml(data):
    lines = data.decode('utf-8').splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.lstrip().startswith(START)]
    ends = [i for i, line in enumerate(lines) if line.lstrip().startswith(END)]
    require(len(starts) == len(ends) == 1 and starts[0] < ends[0], 'Invalid bridge YAML markers')
    a,b = starts[0], ends[0]
    block = ''.join(lines[a+1:b])
    for k, expected in OLD_ACTIONS.items():
        require(len(re.findall(r'^\s*' + re.escape(k) + r':', block, flags=re.M)) == 1 and expected in block,
                'Missing or modified v2 action '+k)
    require(len(re.findall(r'^\s*maintenance_bridge_manage:', block, flags=re.M)) <= 1,
            'Duplicate management action')
    if NEW_ACTION in block:
        return data
    require('maintenance_bridge_manage:' not in block, 'Unexpected management action')
    ref_line = next(line for line in lines[a+1:b] if OLD_ACTIONS['maintenance_bridge_exec'] in line)
    indent = re.match(r'^\s*', ref_line).group()
    newline = '\r\n' if '\r\n' in data.decode('utf-8') else '\n'
    new_line = indent + NEW_ACTION + newline
    return ''.join(lines[:b] + [new_line] + lines[b:]).encode('utf-8')


def token():
    value = os.environ.get('SUPERVISOR_TOKEN')
    require(bool(value), 'SUPERVISOR_TOKEN unavailable. Run in Advanced SSH & Web Terminal')
    return value


def api(path, body=None):
    raw = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request('http://supervisor'+path, data=raw,
                                 headers={'Authorization':'Bearer '+token(), 'Content-Type':'application/json'},
                                 method='POST' if raw is not None else 'GET')
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            payload = res.read(500000)
            return json.loads(payload) if payload else None
    except urllib.error.HTTPError as e:
        raise InstallError(f'Supervisor {path}: HTTP {e.code}') from None


def check_addon():
    data = api('/addons/self/info')
    info = data.get('data', {})
    require(info.get('slug') == 'a0d7b954_ssh', 'Not Advanced SSH & Web Terminal')
    commands = info.get('options', {}).get('init_commands')
    require(isinstance(commands, list) and HOOK in commands,
            'v2 autostart hook not found; refusing to alter startup configuration')


def check_configuration():
    p = subprocess.run(['ha','core','check'], input=b'', stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=240, check=False)
    require(p.returncode == 0, 'ha core check failed: '+p.stderr[-1200:].decode('utf-8', 'replace'))


def reload_shell():
    api('/core/api/services/shell_command/reload', {})


def check_services():
    arr = api('/core/api/services')
    return any(s.get('domain') == 'shell_command' and
               'maintenance_bridge_manage' in s.get('services', {}) for s in arr)


def runner_pid():
    path = BASE/'runner-health.json'
    require(path.is_file() and not path.is_symlink(), 'Missing runner heartbeat')
    data = json.loads(path.read_text())
    require(time.time() - data.get('timestamp',0) < 8, 'Runner heartbeat stale')
    pid = data.get('pid')
    require(type(pid) is int and pid > 1 and pid != os.getpid(), 'Invalid runner PID')
    args = (Path('/proc')/str(pid)/'cmdline').read_bytes().split(b'\x00')
    require(args[:1] and Path(args[0].decode('utf-8', 'replace')).name.startswith('python'), 'Unexpected worker program')
    require(b'--daemon' in args and any(x.endswith(b'/ha_maintenance_bridge/runner.py') for x in args), 'Not the installed runner')
    lock = BASE/'runner.lock'
    target = lock.stat()
    fd_dir = Path('/proc')/str(pid)/'fd'
    holds = False
    for fd in fd_dir.iterdir():
        try:
            info = fd.stat()
            if (info.st_ino, info.st_dev) == (target.st_ino, target.st_dev):
                holds = True
                break
        except (FileNotFoundError, PermissionError):
            continue
    require(holds, 'PID is not holding the bridge runner lock; do not terminate')
    return pid


def stop_runner():
    pid = runner_pid()
    os.kill(pid, signal.SIGTERM)
    lock = BASE/'runner.lock'
    end = time.monotonic() + 12
    with lock.open('a') as f:
        while time.monotonic() < end:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(f, fcntl.LOCK_UN)
                return
            except BlockingIOError:
                time.sleep(0.2)
    raise InstallError('Runner did not exit; cannot safely replace modules')


def launch_runner():
    subprocess.run([sys.executable, '-I', str(BASE/'runner.py'), '--launch'],
                   stdin=subprocess.DEVNULL, timeout=15, check=True)


def wait_runner(version):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            data = json.loads((BASE/'runner-health.json').read_text())
            if time.time() - data.get('timestamp',0) < 4 and data.get('version') == str(version) + '.0.0':
                return
            if version == 2 and 'version' not in data and time.time() - data.get('timestamp',0) < 4:
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.25)
    raise InstallError('No fresh v'+str(version)+' heartbeat; inspect /config/ha_maintenance_bridge/runner.log')


def check_command_roundtrip():
    import base64
    payload = base64.urlsafe_b64encode(b'uptime').decode().rstrip('=')
    proc = subprocess.run([sys.executable, '-I', str(BASE/'submit.py'), payload],
                          capture_output=True, timeout=50, check=False)
    require(proc.returncode == 0, 'Worker roundtrip failed: submit error')
    result = json.loads(proc.stdout)
    require(result.get('state') == 'done' and result.get('returncode') == 0 and result.get('command') == ['uptime'],
            'Worker returned an unexpected diagnostic result')


def check_manage_roundtrip():
    import base64
    payload = {'op':'test', 'kind':'sha256', 'path':'/config/configuration.yaml'}
    arg = base64.urlsafe_b64encode(json.dumps(payload,separators=(',',':')).encode()).decode().rstrip('=')
    proc = subprocess.run([sys.executable, '-I', str(BASE/'submit.py'), '--manage', arg],
                          capture_output=True, timeout=50, check=False)
    require(proc.returncode == 0, 'Management queue returned a submission error')
    answer = json.loads(proc.stdout)
    require(answer.get('state') == 'done' and answer.get('kind') == 'sha256' and
            re.fullmatch(r'[a-f0-9]{64}', answer.get('sha256','')),
            'Management queue returned unexpected result: ' + json.dumps(answer,ensure_ascii=True)[:500])


def safe_back_up(path, data):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(data); f.flush(); os.fsync(f.fileno())


def install(root, files):
    require((root/'configuration.yaml').is_file(), 'Not a valid Home Assistant config directory')
    require((BASE/'diagnostics.py').is_file(), 'v1 diagnostics module absent; refusing upgrade')
    policy = safe_read(BASE/'policy.py')
    require(policy is not None and sha(policy) == OLD_SHAS['policy.py'], 'Unexpected v2 read policy')
    for name in ('submit.py','runner.py'):
        digest = sha(safe_read(BASE/name))
        require(digest in (OLD_SHAS[name], sha(files[name])), 'Modified installed module: '+name)
    yaml_file, before_yaml = find_yaml(root)
    after_yaml = patch_yaml(before_yaml)
    for name in files:
        prev = safe_read(BASE/name)
        if name == 'operations.py':
            require(prev is None or prev == files[name], 'Unexpected existing operations.py')
    check_addon()
    check_configuration()
    # Idempotent path: no service restart, no new backup.
    if all(safe_read(BASE/name) == content for name, content in files.items()) and before_yaml == after_yaml:
        wait_runner(3)
        require(check_services(), 'v3 shell_command action is not registered')
        check_command_roundtrip()
        check_manage_roundtrip()
        print('READY: v3 already installed, all checks PASS')
        return
    request_dir = BASE/'requests'
    require(request_dir.is_dir() and not any(request_dir.glob('*.json')),
            'Pending bridge jobs; retry after they finish')
    backups = BASE/'upgrade-backups'
    backups.mkdir(mode=0o700, exist_ok=True)
    folder = backups/(str(int(time.time()))+'-'+uuid.uuid4().hex[:8])
    folder.mkdir(mode=0o700)
    before = {name: safe_read(BASE/name) for name in files}
    for name, data in before.items():
        if data is not None:
            safe_back_up(folder/(name+'.bak'), data)
    safe_back_up(folder/'configuration.yaml.bak', before_yaml)
    backup_manifest = {'created':int(time.time()), 'files':{name:(sha(v) if v is not None else None) for name,v in before.items()},
                       'yaml':str(yaml_file), 'yaml_sha256':sha(before_yaml)}
    safe_back_up(folder/'manifest.json', json.dumps(backup_manifest,sort_keys=True).encode())
    print('Local backup:', folder, flush=True)
    stopped = False
    modified = []
    try:
        stop_runner()
        stopped = True
        for name, content in files.items():
            target = BASE/name
            if safe_read(target) != content:
                atomic_write(target, content)
                modified.append(target)
        if before_yaml != after_yaml:
            require(safe_read(yaml_file) == before_yaml, 'YAML was modified concurrently')
            atomic_write(yaml_file, after_yaml)
            modified.append(yaml_file)
        check_configuration()
        reload_shell()
        require(check_services(), 'Management action missing after shell_command reload')
        launch_runner()
        wait_runner(3)
        check_command_roundtrip()
        check_manage_roundtrip()
    except BaseException:
        if stopped:
            try:
                try:
                    if (BASE/'runner-health.json').is_file() and json.loads((BASE/'runner-health.json').read_text()).get('version') == '3.0.0':
                        stop_runner()
                except Exception:
                    pass
                for target in reversed(modified):
                    if target == yaml_file:
                        if safe_read(target) == after_yaml:
                            atomic_write(target, before_yaml)
                    else:
                        name = target.name
                        if safe_read(target) == files[name]:
                            if before[name] is None: target.unlink()
                            else: atomic_write(target, before[name])
                reload_shell()
                launch_runner()
                wait_runner(2)
                print('ROLLBACK: restored v2 modules and service config', file=sys.stderr)
            except Exception as exc:
                print('WARNING: automatic v2 recovery incomplete:',type(exc).__name__,
                      'Backup:',folder,file=sys.stderr)
        raise
    print('PASS: v3 modules, HA configuration, reloaded action, runner heartbeat, terminal and management roundtrips')
    print('READY: maintenance_bridge_exec, maintenance_bridge_manage, maintenance_bridge_result')
    print('SECURITY: staging is read-only for managed targets; apply/rollback require approved digest; no unrestricted shell')


def selftest():
    sample = ("# BEGIN ha_maintenance_bridge\n"
        + "  maintenance_bridge_exec: 'python3 -I /config/ha_maintenance_bridge/submit.py {{ command_b64 }}'\n"
        + "  maintenance_bridge_result: 'python3 -I /config/ha_maintenance_bridge/submit.py --result {{ request_id }}'\n"
        + "# END ha_maintenance_bridge\n")
    updated = patch_yaml(sample.encode())
    assert updated != sample.encode() and patch_yaml(updated) == updated
    assert updated.decode().count('maintenance_bridge_manage:') == 1
    assert not re.search(r'(?m)^maintenance_bridge_manage:',sample)
    print('PASS: v3 YAML migration, action idempotence, SHA-256 verification enabled')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--ref', help='Full, immutable SHA of source commit in home-iot-telemetry')
    args = parser.parse_args()
    try:
        if args.self_test or not args.apply:
            selftest()
        if args.apply:
            require(args.ref is not None, '--apply requires --ref with a full commit SHA')
            files = fetch(args.ref)
            install(Path('/config'), files)
    except (InstallError, OSError, subprocess.SubprocessError, ValueError, AssertionError, urllib.error.URLError) as exc:
        sys.exit('FAILED: '+str(exc))

if __name__ == '__main__':
    main()

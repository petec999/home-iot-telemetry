#!/usr/bin/env python3
"""HA Maintenance Bridge v3 runner, launched in Advanced SSH & Web Terminal.

No listening sockets. Requests originate from HA shell_command. All writes are
managed by operations.py; the diagnostic shell command policy stays enforced.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy import validate, Denied
import operations

BASE = Path('/config/ha_maintenance_bridge')
REQ = BASE / 'requests'
RES = BASE / 'results'
ID = re.compile(r'[a-f0-9]{32}\Z')
VERSION = '3.0.0'


def atomic(path, data):
    temp = path.with_name('.' + path.name + '.' + str(os.getpid()))
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, ensure_ascii=True, separators=(',', ':'))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def execute(command, timeout):
    checked = validate(' '.join(shlex.quote(x) for x in command))
    if checked['command'] != command or checked['timeout'] != timeout:
        raise Denied('Diagnostic policy mismatch')
    if command[0] == 'ha':
        argv = ['bash', '-lc', 'ha ' + command[1] + ' ' + command[2]]
    else:
        argv = command
    try:
        proc = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=timeout, check=False)
        return {'returncode': proc.returncode,
                'stdout': proc.stdout[:32000].decode('utf-8', 'replace'),
                'stderr': proc.stderr[:8000].decode('utf-8', 'replace'),
                'truncated': len(proc.stdout) > 32000 or len(proc.stderr) > 8000}
    except subprocess.TimeoutExpired:
        return {'returncode': 124, 'stdout': '', 'stderr': 'Command timed out', 'truncated': False}
    except FileNotFoundError:
        return {'returncode': 127, 'stdout': '', 'stderr': 'Command not found in SSH addon', 'truncated': False}


def run_one(path):
    rid = path.stem
    if not ID.fullmatch(rid):
        return
    target = RES / (rid + '.json')
    if target.exists():
        path.unlink(missing_ok=True)
        return
    try:
        if path.is_symlink() or path.stat().st_size > 21000:
            raise Denied('Invalid queue entry')
        request = json.loads(path.read_bytes())
        if request.get('id') != rid or type(request.get('created')) not in (float, int) or abs(time.time()-request['created']) > 240:
            raise Denied('Stale or modified request')
        if request.get('kind') == 'command':
            argv, timeout = request['command'], request['timeout']
            if not isinstance(argv, list) or not all(isinstance(s, str) for s in argv):
                raise Denied('Invalid command argv')
            answer = execute(argv, timeout)
            answer.update(command=argv)
        elif request.get('kind') == 'manage':
            answer = operations.handle(request['payload'])
        else:
            raise Denied('Unsupported queue request kind')
        answer.update(request_id=rid, state=answer.get('state', 'done'))
    except Exception as exc:
        answer = {'state': 'rejected', 'request_id': rid, 'error': str(exc)[:800]}
    atomic(target, answer)
    path.unlink(missing_ok=True)


def daemon():
    REQ.mkdir(mode=0o755, parents=True, exist_ok=True)
    RES.mkdir(mode=0o755, parents=True, exist_ok=True)
    operations.PLANS.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (BASE / 'runner.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        print('Maintenance Bridge v3 runner started', flush=True)
        while True:
            for path in sorted(REQ.glob('*.json'))[:32]:
                run_one(path)
            atomic(BASE / 'runner-health.json', {'running': True, 'version': VERSION,
                                                  'timestamp': time.time(), 'pid': os.getpid()})
            for p in list(RES.glob('*.json'))[:500]:
                try:
                    if time.time() - p.stat().st_mtime > 86400:
                        p.unlink()
                except FileNotFoundError:
                    pass
            time.sleep(1)


def launch():
    log = BASE / 'runner.log'
    with log.open('ab') as stream:
        subprocess.Popen([sys.executable, '-I', str(Path(__file__).resolve()), '--daemon'],
                         stdin=subprocess.DEVNULL, stdout=stream, stderr=stream,
                         close_fds=True, start_new_session=True)
    print('v3 runner launch requested')


if __name__ == '__main__':
    if sys.argv[1:] == ['--daemon']:
        daemon()
    elif sys.argv[1:] == ['--launch']:
        launch()
    else:
        raise SystemExit('Specify --daemon or --launch')

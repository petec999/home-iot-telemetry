#!/usr/bin/env python3
"""HA Core -> trusted SSH add-on: bounded request queue, no arbitrary shell."""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy import validate

BASE = Path('/config/ha_maintenance_bridge')
REQ = BASE / 'requests'
RES = BASE / 'results'
ID = re.compile(r'[a-f0-9]{32}\Z')
B64 = re.compile(r'[A-Za-z0-9_-]+={0,2}\Z')


def atomic(path, data):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, ensure_ascii=True, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def result(rid):
    if not isinstance(rid, str) or not ID.fullmatch(rid):
        raise ValueError('Invalid request ID')
    p = RES / (rid + '.json')
    if p.is_file():
        if p.is_symlink() or p.stat().st_size > 66000:
            raise ValueError('Invalid or oversized result')
        return json.loads(p.read_bytes())
    return {'request_id': rid, 'state': 'pending' if (REQ / (rid + '.json')).is_file() else 'not_found'}


def decode64(encoded, max_encoded):
    if not isinstance(encoded, str) or not (1 <= len(encoded) <= max_encoded) or B64.fullmatch(encoded) is None:
        raise ValueError('Invalid request encoding')
    try:
        raw = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4))
        return raw.decode('utf-8')
    except (ValueError, UnicodeDecodeError, base64.binascii.Error) as exc:
        raise ValueError('Invalid UTF-8 request') from exc


def send(record):
    if not REQ.is_dir() or not RES.is_dir():
        raise RuntimeError('Bridge queue not installed')
    if len(list(REQ.glob('*.json'))) >= 30:
        raise RuntimeError('Bridge queue is full')
    rid = uuid.uuid4().hex
    atomic(REQ / (rid + '.json'), {'id': rid, 'created': time.time(), **record})
    deadline = time.monotonic() + 38
    while time.monotonic() < deadline:
        found = result(rid)
        if found['state'] != 'pending':
            print(json.dumps(found, ensure_ascii=True))
            return
        time.sleep(0.25)
    print(json.dumps({'request_id': rid, 'state': 'pending'}))


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--result':
        print(json.dumps(result(sys.argv[2]), ensure_ascii=True))
        return
    if len(sys.argv) == 3 and sys.argv[1] == '--manage':
        raw = decode64(sys.argv[2], 24576)
        if len(raw.encode()) > 18000:
            raise ValueError('Management payload exceeds size limit')
        payload = json.loads(raw)
        if not isinstance(payload, dict) or not isinstance(payload.get('op'), str):
            raise ValueError('Invalid management operation')
        send({'kind': 'manage', 'payload': payload})
        return
    if len(sys.argv) == 2:
        command = decode64(sys.argv[1], 1024)
        validated = validate(command)
        send({'kind': 'command', 'command': validated['command'], 'timeout': validated['timeout']})
        return
    raise ValueError('Usage: submit.py <command_b64> | --manage <payload_b64> | --result <request_id>')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps({'state': 'rejected', 'error': str(exc)}, ensure_ascii=True))
        sys.exit(1)

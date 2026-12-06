#!/usr/bin/env python3
"""Verify/stage pinned Viomi sources; never install, restart HA or contact the robot."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import urllib.request

RAW = 'https://raw.githubusercontent.com/petec999/home-iot-telemetry/'
LIMIT = 4 * 1024 * 1024
HEX = re.compile(r'[0-9a-f]{40}\Z')
SAFE_TESTS = ('audit-map-sections.py', 'audit-wall-readback.py')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def blob(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()


def entries(m):
    require(m.get('schema') == 1 and m.get('classification') == 'development-checkpoint', 'Unknown manifest schema/classification')
    require(bool(HEX.fullmatch(m['source_commit'])), 'Invalid source commit')
    require(m.get('offline_self_tests') == list(SAFE_TESTS), 'Unexpected test allowlist')
    seen = set()
    for item in m['files']:
        ref, path, sha = (item[k] for k in ('ref', 'path', 'blob'))
        p = PurePosixPath(path)
        require(bool(HEX.fullmatch(ref)) and bool(HEX.fullmatch(sha)), 'Invalid pin')
        require(p.as_posix() == path and p.parts[0] == 'home_assistant' and '..' not in p.parts and '\\' not in path and p.suffix in ('.py', '.md'), 'Invalid source path')
        require((ref, path) not in seen, 'Duplicate file pin')
        seen.add((ref, path))
        yield item
    require(bool(seen), 'Empty manifest')
    for name in SAFE_TESTS:
        require((m['source_commit'], 'home_assistant/viomi/' + name) in seen, 'Missing offline test')


def target(root, item):
    p = root / item['ref'] / item['path']
    for part in (p, *p.parents):
        require(not part.is_symlink(), 'Symlink not allowed: ' + str(part))
        if part == root:
            break
    return p


def checked(data, item):
    require(len(data) <= LIMIT, 'Source too large')
    require(blob(data) == item['blob'], 'Hash mismatch: ' + item['path'])
    if item['path'].endswith('.py'):
        compile(data, item['path'], 'exec', dont_inherit=True)
    return data


def read(path):
    require(path.is_file() and not path.is_symlink(), 'Missing/invalid source: ' + str(path))
    with path.open('rb') as f:
        return f.read(LIMIT + 1)


def fetch(item):
    with urllib.request.urlopen(RAW + item['ref'] + '/' + item['path'], timeout=30) as f:
        return f.read(LIMIT + 1)


def stage(root, m, downloader=fetch):
    items = list(entries(m))
    for item in items:
        p = target(root, item)
        if p.exists():
            checked(read(p), item)
            continue
        data = checked(downloader(item), item)
        p.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.viomi-', dir=p.parent)
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.link(tmp, p)  # never overwrite an existing source
        finally:
            os.unlink(tmp)
    return verify(root, m)


def verify(root, m):
    items = list(entries(m))
    for item in items:
        checked(read(target(root, item)), item)
    return len(items)


def offline_tests(root, m):
    verify(root, m)
    folder = root / m['source_commit'] / 'home_assistant/viomi'
    with tempfile.TemporaryDirectory(prefix='viomi-test-') as tmp:
        for name in SAFE_TESTS:
            subprocess.run([sys.executable, '-I', '-B', str(folder / name), '--self-test'], cwd=tmp, env={'PATH': os.defpath, 'HOME': tmp}, timeout=60, check=True)
    print('PASS: two offline parser self-tests (not hardware tests)')


def selftest():
    ref = 'a' * 40
    data = b'print(1)\n'
    m = {'schema': 1, 'classification': 'development-checkpoint', 'source_commit': ref, 'offline_self_tests': list(SAFE_TESTS), 'files': [{'ref': ref, 'path': 'home_assistant/viomi/' + n, 'blob': blob(data)} for n in SAFE_TESTS]}
    assert blob(b'test content\n') == 'd670460b4b4aece5915caf5c68d12f560a9fe3e4'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'stage'
        assert stage(root, m, lambda _: data) == 2
        assert stage(root, m, lambda _: (_ for _ in ()).throw(AssertionError('unexpected fetch'))) == 2
        for bad in (b'changed\n', b'\x00'):
            try:
                checked(bad, m['files'][0])
            except ValueError:
                pass
            else:
                raise AssertionError('Accepted tampered data')
        p = target(root, m['files'][0])
        p.write_bytes(b'changed\n')
        try:
            verify(root, m)
        except ValueError:
            pass
        else:
            raise AssertionError('Accepted tampered file')
        for bad in ('home_assistant/../escape.py', '/etc/test.py', 'home_assistant/viomi//test.py'):
            item = dict(m['files'][0], path=bad)
            try:
                list(entries(dict(m, files=[item])))
            except ValueError:
                pass
            else:
                raise AssertionError('Accepted unsafe path')
        p.unlink()
        p.symlink_to('/dev/null')
        try:
            target(root, m['files'][0])
        except ValueError:
            pass
        else:
            raise AssertionError('Accepted symlink')
    print('PASS: checkpoint integrity, staging, tamper detection and path guards')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest', type=Path, default=Path(__file__).with_name('manifest.json'))
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--stage', type=Path)
    g.add_argument('--verify', type=Path)
    g.add_argument('--offline-tests', type=Path)
    g.add_argument('--self-test', action='store_true')
    a = p.parse_args()
    if a.self_test:
        selftest()
        return
    m = json.loads(a.manifest.read_text(encoding='utf-8'))
    if a.offline_tests:
        offline_tests(a.offline_tests.absolute(), m)
    else:
        n = stage(a.stage.absolute(), m) if a.stage else verify(a.verify.absolute(), m)
        print(f'PASS: {n} pinned files, exact Git blob hashes and Python compilation. No HA/device change.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, SyntaxError, subprocess.SubprocessError) as e:
        raise SystemExit('ERROR: ' + str(e)) from None

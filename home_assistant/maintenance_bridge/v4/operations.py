"""HA Maintenance Bridge v3: reviewable, bounded, reversible file changes.

Runs only inside the trusted Advanced SSH add-on. Never executes supplied shell.
All apply/rollback calls require an explicit plan digest and approval marker.
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

CONFIG = Path('/config')
BASE = CONFIG / 'ha_maintenance_bridge'
PLANS = BASE / 'plans'
WRITE_FOLDERS = (
    '/config/custom_components', '/config/www', '/config/packages',
    '/config/python_scripts', '/config/projects',
    '/config/viomi-map-manager', '/config/viomi-tools',
)
WRITE_EXACT = {'/config/configuration.yaml', '/config/automations.yaml', '/config/scripts.yaml'}
BLOCKED_COMPONENTS = {
    '.storage', '.git', '.ssh', '.gnupg', '.config', '.cache', '.secrets', '.venv',
    'ssl', 'secrets', 'credentials', 'keys', 'tokens', 'auth', 'private',
    'backups', 'backup', 'evidence', 'floor-control', 'maps', 'map-backups',
    'node_modules', '__pycache__', 'ha_maintenance_bridge',
}
BLOCKED_WORDS = ('secret', 'password', 'credential', 'token', 'private', 'auth', 'passwd')
ALLOWED_EXTENSIONS = {'.py', '.js', '.css', '.json', '.yaml', '.yml', '.md', '.txt', '.html'}
MAX_INLINE = 12 * 1024
MAX_FILE = 512 * 1024
MAX_FILES = 12
MAX_RESULT_TEXT = 8000
ID = re.compile(r'[a-f0-9]{32}\Z')
SHA = re.compile(r'[a-f0-9]{64}\Z')
REPO_PATH = re.compile(r'[a-zA-Z0-9_.\-/]{1,250}\Z')
COMMIT = re.compile(r'[a-f0-9]{40}\Z')
SAFE_TEXT = re.compile(r'[\x20-\x7e\n\r\t\u00a0-\uffff]*\Z')

class Denied(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Denied(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()


def safe_target(raw, *, for_write=True):
    require(isinstance(raw, str) and raw.startswith(str(CONFIG) + '/'), 'Path must be inside /config')
    require(len(raw) <= 350 and '\x00' not in raw and not any(ord(c) < 32 for c in raw), 'Invalid path')
    parts = Path(raw).parts
    require('..' not in parts and '.' not in parts, 'Path traversal rejected')
    require(not raw.endswith('/'), 'Directory is not a file')
    require(not any(p.lower() in BLOCKED_COMPONENTS for p in parts), 'Protected directory')
    require(not any(word in p.lower() for p in parts[len(CONFIG.parts):] for word in BLOCKED_WORDS), 'Protected name')
    require(Path(raw).suffix.lower() in ALLOWED_EXTENSIONS, 'File type is not approved')
    require(raw in WRITE_EXACT or any(raw.startswith(prefix + '/') for prefix in WRITE_FOLDERS), 'File outside approved working directories')

    home = CONFIG.resolve(strict=False)
    require(home != Path('/'), 'Unsafe /config mount')
    candidate = Path(raw)
    resolved = candidate.resolve(strict=False)
    require(resolved.is_relative_to(home), 'Resolved path escapes /config')
    # /config itself may be a symlink into /homeassistant. Forbid other symlinks.
    cursor = CONFIG
    for component in parts[len(CONFIG.parts):]:
        cursor = cursor / component
        require(not cursor.is_symlink(), 'Symlinks below /config are not allowed')
    parent = candidate.parent
    # HA OS Advanced SSH exposes /config as a symlink to /homeassistant.
    # The canonical-root check above already validates that mount.  Only the
    # configured /config root may be a symlink, never a child directory.
    require(parent.is_dir() and (parent == CONFIG or not parent.is_symlink()),
            'Parent directory must exist and be real')
    if candidate.exists():
        info = candidate.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'Target is not a plain file')
        require(info.st_size <= MAX_FILE, 'Existing file exceeds size limit')
    return candidate


def safe_data(raw):
    require(isinstance(raw, bytes) and len(raw) <= MAX_FILE, 'File too large')
    require(not b'\x00' in raw, 'Binary content not supported')
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise Denied('Only UTF-8 files are supported') from exc
    require(bool(SAFE_TEXT.fullmatch(text)), 'Control characters rejected')
    return text


def read_current(target):
    if not target.exists():
        return None
    # No symlink follow, no hard-linked existing file.
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(target, flags)
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= MAX_FILE, 'Unsafe current file')
        data = f.read(MAX_FILE + 1)
    require(len(data) <= MAX_FILE, 'Existing file too large')
    return data


def atomic_write(target, data, *, mode=None, uid=None, gid=None):
    safe_target(str(target))
    old = read_current(target)
    if mode is None:
        st = target.stat() if old is not None else None
        mode = stat.S_IMODE(st.st_mode) if st is not None else 0o644
        uid = st.st_uid if st is not None else None
        gid = st.st_gid if st is not None else None
    fd, tmp_name = tempfile.mkstemp(prefix='.ha-mb3-', dir=target.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), mode)
            if uid is not None and gid is not None:
                os.fchown(f.fileno(), uid, gid)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        safe_target(str(target))
        if read_current(target) != old:
            raise Denied('Concurrent file modification')
        if old is None:
            os.link(tmp, target, follow_symlinks=False)
        else:
            os.replace(tmp, target)
        dirfd = os.open(target.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try: os.fsync(dirfd)
        finally: os.close(dirfd)
    finally:
        tmp.unlink(missing_ok=True)


def secure_write(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def source_bytes(source):
    require(isinstance(source, dict) and 'type' in source, 'Source object required')
    if source['type'] == 'inline':
        require(set(source) == {'type', 'content_b64'}, 'Unsupported inline source keys')
        encoded = source.get('content_b64')
        require(isinstance(encoded, str) and len(encoded) <= (MAX_INLINE * 4 // 3 + 32), 'Inline text limit')
        require(re.fullmatch(r'[A-Za-z0-9_-]*={0,2}', encoded) is not None, 'Invalid base64')
        try:
            raw = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4))
        except (ValueError, base64.binascii.Error) as exc:
            raise Denied('Invalid base64 text') from exc
        require(len(raw) <= MAX_INLINE, 'Inline text too long')
        return raw, 'inline'
    if source['type'] == 'github':
        require(set(source) == {'type', 'repo', 'commit', 'path', 'sha256'}, 'Unsupported GitHub source keys')
        require(source['repo'] in {'petec999/home-iot-telemetry', 'petec999/viomi-v8-local-map-manager'}, 'GitHub repository not allowlisted')
        commit, path = source['commit'], source['path']
        require(isinstance(commit, str) and COMMIT.fullmatch(commit) is not None, 'Full commit SHA required')
        require(isinstance(path, str) and REPO_PATH.fullmatch(path) is not None and '..' not in Path(path).parts and not path.startswith('/'), 'Invalid GitHub path')
        require(isinstance(source['sha256'], str) and SHA.fullmatch(source['sha256']) is not None, 'Expected SHA-256 required')
        import urllib.parse
        safe = '/'.join(urllib.parse.quote(p, safe='') for p in path.split('/'))
        url = f'https://raw.githubusercontent.com/{source["repo"]}/{commit}/{safe}'
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = urllib.request.build_opener(NoRedirect())
        with opener.open(url, timeout=30) as resp:
            require(resp.status == 200 and resp.geturl() == url, 'Unexpected source response')
            raw = resp.read(MAX_FILE + 1)
        require(len(raw) <= MAX_FILE, 'Remote file too large')
        require(sha(raw) == source['sha256'], 'GitHub SHA-256 mismatch')
        return raw, source['repo'] + '@' + commit[:12] + ':' + path
    raise Denied('Unsupported source type')


def syntax_check(path, data):
    text = safe_data(data)
    suffix = Path(path).suffix.lower()
    if suffix == '.py':
        compile(text, path, 'exec')
        return 'python syntax PASS'
    if suffix == '.json':
        json.loads(text)
        return 'JSON parse PASS'
    if suffix in ('.yaml', '.yml'):
        try:
            import yaml
        except ImportError:
            return 'YAML parser unavailable; HA config check will be required after apply'
        # Home Assistant uses !include, !secret and other custom YAML tags.
        # Parse shape without following/expanding tags; Core validates semantics.
        class HomeAssistantSyntaxLoader(yaml.SafeLoader):
            pass
        def custom_tag(loader, suffix, node):
            if isinstance(node, yaml.ScalarNode):
                return loader.construct_scalar(node)
            if isinstance(node, yaml.SequenceNode):
                return loader.construct_sequence(node)
            return loader.construct_mapping(node)
        HomeAssistantSyntaxLoader.add_multi_constructor('!', custom_tag)
        yaml.load(text, Loader=HomeAssistantSyntaxLoader)
        return 'YAML syntax PASS (HA tags left unresolved)'
    if suffix == '.js':
        import shutil
        node = shutil.which('node')
        if node:
            with tempfile.NamedTemporaryFile(mode='wb', suffix='.js', delete=False) as t:
                t.write(data)
                candidate = t.name
            try:
                p = subprocess.run([node, '--check', candidate], stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
                require(p.returncode == 0, 'JS syntax validation failed')
                return 'Node syntax PASS'
            finally:
                os.unlink(candidate)
        return 'Node unavailable; JS syntax not checked'
    return 'UTF-8/text PASS'


def stage(req):
    require(set(req) <= {'op', 'files', 'note'} and req.get('op') == 'stage', 'Invalid stage request')
    files = req.get('files')
    require(isinstance(files, list) and 1 <= len(files) <= MAX_FILES, 'Specify 1-12 files')
    note = req.get('note', '')
    require(isinstance(note, str) and len(note) <= 200, 'Invalid note')
    prepared = []
    seen = set()
    for index, item in enumerate(files):
        require(isinstance(item, dict) and set(item) == {'path', 'source', 'expected_sha256'}, 'Each file needs path, source and expected SHA-256')
        target = safe_target(item['path'])
        require(str(target) not in seen, 'Duplicate file path')
        seen.add(str(target))
        current = read_current(target)
        before = sha(current) if current is not None else None
        expected = item['expected_sha256']
        require(expected is None or (isinstance(expected, str) and SHA.fullmatch(expected) is not None), 'Expected SHA-256 is invalid')
        require(expected == before, 'Existing file hash mismatch (or new file expected)')
        updated, provenance = source_bytes(item['source'])
        test = syntax_check(str(target), updated)
        prepared.append({'path': str(target), 'old_sha256': before, 'new_sha256': sha(updated),
                         'old_bytes': len(current) if current is not None else None,
                         'new_bytes': len(updated), 'source': provenance, 'syntax': test,
                         'content': updated})
    plan_id = uuid.uuid4().hex
    root = PLANS / plan_id
    root.mkdir(mode=0o700, parents=False)
    try:
        manifest = {'id': plan_id, 'version': 3, 'created': int(time.time()), 'note': note,
                    'state': 'staged', 'files': [{k: v for k, v in p.items() if k != 'content'} for p in prepared]}
        manifest['digest'] = sha(canonical_json({k: v for k, v in manifest.items() if k != 'digest'}))
        for i, p in enumerate(prepared):
            secure_write(root / f'new-{i}.bin', p['content'])
        secure_write(root / 'manifest.json', canonical_json(manifest))
    except BaseException:
        import shutil
        shutil.rmtree(root)
        raise
    return summary(manifest)


def open_manifest(plan_id):
    require(isinstance(plan_id, str) and ID.fullmatch(plan_id) is not None, 'Invalid plan id')
    folder = PLANS / plan_id
    require(folder.is_dir() and not folder.is_symlink(), 'Unknown or unsafe plan')
    manifest_path = folder / 'manifest.json'
    require(manifest_path.is_file() and not manifest_path.is_symlink(), 'Missing manifest')
    manifest_raw = manifest_path.read_bytes()
    require(len(manifest_raw) < 12000, 'Manifest too large')
    manifest = json.loads(manifest_raw)
    require(manifest.get('id') == plan_id and manifest.get('version') == 3, 'Plan identity mismatch')
    return folder, manifest


def save_manifest(folder, manifest):
    fd, tempname = tempfile.mkstemp(prefix='.manifest-', dir=folder)
    temp = Path(tempname)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(canonical_json(manifest)); f.flush(); os.fsync(f.fileno())
        os.replace(temp, folder / 'manifest.json')
    finally:
        temp.unlink(missing_ok=True)


def summary(manifest):
    return {'state': manifest['state'], 'plan_id': manifest['id'], 'digest': manifest['digest'],
            'note': manifest['note'], 'created': manifest['created'], 'files': manifest['files'],
            'approval_to_apply': 'APPLY:' + manifest['digest'][:12] if manifest['state'] == 'staged' else None,
            'approval_to_rollback': 'ROLLBACK:' + manifest['digest'][:12] if manifest['state'] == 'applied' else None,
            'message': 'Staging does not change installed project files; apply requires explicit approval.'}


def verify_plan(folder, manifest):
    for i, f in enumerate(manifest['files']):
        target = safe_target(f['path'])
        source = folder / f'new-{i}.bin'
        require(source.is_file() and not source.is_symlink() and source.stat().st_size <= MAX_FILE, 'Missing or unsafe staged file')
        contents = source.read_bytes()
        require(sha(contents) == f['new_sha256'], 'Staged content changed')
        syntax_check(str(target), contents)
        current = read_current(target)
        require((sha(current) if current is not None else None) == f['old_sha256'], 'Target changed since staging')


def check_config():
    cmd = ['bash', '-lc', 'ha core check']
    done = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=210, check=False)
    return done.returncode, done.stdout[-1800:].decode('utf-8', 'replace'), done.stderr[-1800:].decode('utf-8', 'replace')


def apply(req):
    require(set(req) == {'op', 'plan_id', 'digest', 'approval'} and req['op'] == 'apply', 'Invalid apply request')
    folder, m = open_manifest(req['plan_id'])
    require(m['state'] == 'staged', 'Plan has already been applied or rolled back')
    require(req['digest'] == m['digest'] and req['approval'] == 'APPLY:' + m['digest'][:12], 'Plan approval mismatch')
    verify_plan(folder, m)
    backup = folder / 'backup'
    backup.mkdir(mode=0o700, exist_ok=False)
    for i, f in enumerate(m['files']):
        target = safe_target(f['path'])
        current = read_current(target)
        info = target.stat() if current is not None else None
        if current is not None:
            secure_write(backup / f'{i}.bin', current)
        f['old_mode'] = stat.S_IMODE(info.st_mode) if info is not None else None
        f['old_uid'] = info.st_uid if info is not None else None
        f['old_gid'] = info.st_gid if info is not None else None
    changed = []
    try:
        for i, f in enumerate(m['files']):
            target = safe_target(f['path'])
            before = read_current(target)
            require((sha(before) if before is not None else None) == f['old_sha256'], 'File changed during apply')
            new = (folder / f'new-{i}.bin').read_bytes()
            atomic_write(target, new)
            changed.append(i)
            require(sha(read_current(target)) == f['new_sha256'], 'Post-write digest mismatch')
        if any(Path(f['path']).suffix.lower() in ('.yaml', '.yml') for f in m['files']):
            code, out, err = check_config()
            require(code == 0, 'Home Assistant configuration check failed; reverted changes')
        m['state'] = 'applied'
        m['applied'] = int(time.time())
        save_manifest(folder, m)
        return summary(m)
    except BaseException:
        for i in reversed(changed):
            try:
                f = m['files'][i]
                target = safe_target(f['path'])
                actual = read_current(target)
                if actual is None or sha(actual) != f['new_sha256']:
                    continue  # Concurrent edits: never clobber unknown content.
                if f['old_sha256'] is None:
                    target.unlink()
                else:
                    atomic_write(target, (backup / f'{i}.bin').read_bytes(),
                                 mode=f['old_mode'], uid=f['old_uid'], gid=f['old_gid'])
            except Exception:
                pass
        m['state'] = 'failed'
        save_manifest(folder, m)
        raise


def rollback(req):
    require(set(req) == {'op', 'plan_id', 'digest', 'approval'} and req['op'] == 'rollback', 'Invalid rollback request')
    folder, m = open_manifest(req['plan_id'])
    require(m['state'] == 'applied', 'Only applied plans can be rolled back')
    require(req['digest'] == m['digest'] and req['approval'] == 'ROLLBACK:' + m['digest'][:12], 'Rollback approval mismatch')
    for i, f in enumerate(m['files']):
        target = safe_target(f['path'])
        current = read_current(target)
        require(current is not None and sha(current) == f['new_sha256'], 'File has changed after apply; rollback aborted')
        if f['old_sha256'] is not None:
            backup = folder / 'backup' / f'{i}.bin'
            require(backup.is_file() and sha(backup.read_bytes()) == f['old_sha256'], 'Backup checksum mismatch')
    reverted = []
    try:
        for i, f in enumerate(m['files']):
            target = safe_target(f['path'])
            if f['old_sha256'] is None:
                target.unlink()
            else:
                backup = folder / 'backup' / f'{i}.bin'
                atomic_write(target, backup.read_bytes(), mode=f['old_mode'], uid=f['old_uid'], gid=f['old_gid'])
            reverted.append(i)
        if any(Path(f['path']).suffix.lower() in ('.yaml', '.yml') for f in m['files']):
            code, out, err = check_config()
            require(code == 0, 'Home Assistant configuration check failed during rollback')
        m['state'] = 'rolled_back'
        m['rolled_back'] = int(time.time())
        save_manifest(folder, m)
        return summary(m)
    except BaseException:
        recovered = True
        for i in reversed(reverted):
            f = m['files'][i]
            try:
                target = safe_target(f['path'])
                current = read_current(target)
                if (sha(current) if current is not None else None) != f['old_sha256']:
                    recovered = False
                    continue
                atomic_write(target, (folder / f'new-{i}.bin').read_bytes())
            except Exception:
                recovered = False
        if not recovered:
            m['state'] = 'recovery_needed'
            save_manifest(folder, m)
        raise


def file_preview(req):
    require(set(req) <= {'op','path','max_lines','start_line'} and req.get('op') == 'read', 'Invalid read request')
    target = safe_target(req.get('path'), for_write=False)
    raw = read_current(target)
    require(raw is not None, 'File not found')
    text = safe_data(raw)
    start = req.get('start_line', 1)
    count = req.get('max_lines', 80)
    require(type(start) is int and 1 <= start <= 100000 and type(count) is int and 1 <= count <= 100, 'Invalid line range')
    lines = text.splitlines()
    selected = []
    for i in range(start - 1, min(len(lines), start - 1 + count)):
        line = lines[i]
        if re.search(r'(?i)(password|passwd|secret|token|api[_-]?key|authorization|credential)', line):
            line = '[redacted sensitive line]'
        selected.append({'line': i + 1, 'text': line[:350]})
    return {'state': 'done', 'path': str(target), 'sha256': sha(raw), 'total_lines': len(lines),
            'lines': selected, 'truncated': len(lines) > start - 1 + len(selected)}


def test(req):
    require(set(req) <= {'op', 'path', 'kind'} and req.get('op') == 'test', 'Invalid test request')
    kind = req.get('kind')
    if kind == 'ha_core_check':
        require(set(req) == {'op','kind'}, 'Invalid HA check arguments')
        code, stdout, stderr = check_config()
        return {'state': 'done', 'kind': kind, 'returncode': code, 'stdout': stdout, 'stderr': stderr}
    require(kind in ('syntax', 'sha256'), 'Unsupported test kind')
    target = safe_target(req.get('path'), for_write=False)
    contents = read_current(target)
    require(contents is not None, 'Test target does not exist')
    verdict = syntax_check(str(target), contents) if kind == 'syntax' else 'sha256 calculated'
    return {'state': 'done', 'kind': kind, 'path': str(target), 'sha256': sha(contents), 'result': verdict}


def handle(req):
    require(isinstance(req, dict) and isinstance(req.get('op'), str), 'Invalid management request')
    op = req['op']
    if op == 'stage': return stage(req)
    if op == 'inspect':
        require(set(req) == {'op', 'plan_id'}, 'Invalid inspect request')
        return summary(open_manifest(req['plan_id'])[1])
    if op == 'apply': return apply(req)
    if op == 'rollback': return rollback(req)
    if op == 'read': return file_preview(req)
    if op == 'test': return test(req)
    if op in ('prepare_exec','inspect_exec','run_exec'):
        import approved_execution
        return approved_execution.handle(req)
    raise Denied('Unknown or disallowed operation')

"""One-shot, explicitly approved terminal/Python jobs for HA Maintenance Bridge v4.

This component is deliberately NOT a network listener or unrestricted shell action.
Users review immutable staged commands/scripts and authorize EACH exact execution.
Scripts execute under the privileges of the Advanced SSH & Web Terminal add-on;
that execution is powerful and is not sandboxed. Never call run_exec without the
user's explicit per-job permission, regardless of the digest approval marker.
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import re
import selectors
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

BASE = Path('/config/ha_maintenance_bridge')
JOBS = BASE / 'exec-plans'
SHA = re.compile(r'[a-f0-9]{64}\Z')
ID = re.compile(r'[a-f0-9]{32}\Z')
B64 = re.compile(r'[A-Za-z0-9_-]+={0,2}\Z')
NAME = re.compile(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,80}\.py\Z')
MAX_SCRIPT = 128 * 1024
MAX_INLINE = 8 * 1024  # HA management action caps whole encoded request at 18 KiB.
MAX_TOTAL = 512 * 1024
MAX_ARGS = 32
MAX_SECONDS = 300
VALID_AGE = 24 * 3600

class Denied(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Denied(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pack(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()


def clean_text(value, maxlen, field):
    require(isinstance(value, str) and 1 <= len(value) <= maxlen, f'Invalid {field}')
    require('\x00' not in value and all(c in ('\n','\t') or ord(c) >= 32 for c in value), f'Control character in {field}')
    return value


def sanitize_argv(argv):
    require(isinstance(argv, list) and 1 <= len(argv) <= MAX_ARGS, 'Invalid argv length')
    require(all(isinstance(x, str) and 1 <= len(x) <= 1024 and '\x00' not in x and not any(ord(ch)<32 for ch in x) for x in argv), 'Invalid argv value')
    require(sum(len(x) for x in argv) <= 12000, 'Arguments too long')
    return list(argv)


def source_data(src):
    """Pinned GitHub or inline Python source. Existing v3 source guard is reused."""
    import operations
    require(isinstance(src,dict), 'Source object required')
    if src.get('type') == 'inline':
        require(set(src) == {'type','content_b64'}, 'Invalid inline source')
        encoded = src['content_b64']
        require(isinstance(encoded,str) and 1 <= len(encoded) <= (MAX_INLINE * 4 // 3 + 16) and B64.fullmatch(encoded), 'Invalid inline payload')
        try:
            raw = base64.urlsafe_b64decode(encoded + '='*(-len(encoded)%4))
        except (ValueError, base64.binascii.Error) as ex:
            raise Denied('Invalid inline Base64') from ex
        require(len(raw)<=MAX_INLINE, 'Inline script too large; use pinned GitHub source')
        provenance='inline'
    else:
        raw, provenance = operations.source_bytes(src)
    require(0 < len(raw) <= MAX_SCRIPT, 'Python source too large')
    try:
        decoded=raw.decode('utf-8')
    except UnicodeDecodeError as ex:
        raise Denied('Python source must be UTF-8') from ex
    require(b'\x00' not in raw, 'Binary source not supported')
    compile(decoded, provenance, 'exec')
    return raw, provenance


def secure_write(path, data):
    fd=os.open(path, os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_NOFOLLOW',0), 0o600)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def save_manifest(folder, manifest):
    fd, tempname = tempfile.mkstemp(prefix='.manifest-', dir=folder)
    tmp=Path(tempname)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),0o600)
            f.write(pack(manifest));f.flush();os.fsync(f.fileno())
        os.replace(tmp,folder/'manifest.json')
    finally:
        tmp.unlink(missing_ok=True)


def open_manifest(rid):
    require(isinstance(rid,str) and ID.fullmatch(rid), 'Invalid execution ID')
    folder=JOBS/rid
    require(folder.is_dir() and not folder.is_symlink(), 'Unknown or unsafe execution plan')
    path=folder/'manifest.json'
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 20000, 'Invalid plan metadata')
    m=json.loads(path.read_bytes())
    require(m.get('id')==rid and m.get('version')==4, 'Invalid execution plan version')
    expected=sha(pack({k:v for k,v in m.items() if k not in ('digest','state','run_started','run_finished','result')}))
    require(expected==m.get('digest'), 'Execution plan digest mismatch')
    return folder,m


def summary(m):
    response={k:m.get(k) for k in ('id','digest','state','kind','reason','created','timeout','ha_api_access','argv','command','script_files')}
    response['approval_to_run']='EXECUTE:'+m['digest'][:16] if m['state']=='prepared' else None
    if m.get('result') is not None:
        response['result']=m['result']
    response['warning']='Approved jobs run as the SSH add-on user (typically root). This is NOT a sandbox. No automatic rollback of script side effects.'
    return response


def workdir_value(raw):
    # A specific CWD is included in the audited plan. No hidden defaults beyond /config.
    require(isinstance(raw,str) and raw.startswith('/') and len(raw)<=240 and '..' not in Path(raw).parts and '\x00' not in raw, 'Invalid cwd')
    require(raw in ('/config','/media','/share','/tmp') or raw.startswith(('/config/','/media/','/share/','/tmp/')), 'CWD outside normal HA working directories')
    candidate=Path(raw)
    require(candidate.is_dir() and candidate.resolve().is_dir(), 'Working directory does not exist')
    return raw


def prepare(req):
    require(isinstance(req,dict) and set(req) <= {'op','kind','reason','timeout','ha_api_access','cwd','argv','command','entry','source','modules'} and req.get('op')=='prepare_exec', 'Invalid execution plan fields')
    kind=req.get('kind')
    require(kind in ('python','argv','shell'), 'Use python, argv or shell mode')
    reason=clean_text(req.get('reason'),240,'reason')
    timeout=req.get('timeout',60)
    require(type(timeout) is int and 1<=timeout<=MAX_SECONDS, 'Execution timeout exceeds limit')
    ha_api=req.get('ha_api_access',False)
    require(type(ha_api) is bool, 'Invalid ha_api_access setting')
    cwd=workdir_value(req.get('cwd','/config'))
    files=[]
    argv=[]
    shell_command=None
    if kind=='python':
        require('command' not in req and 'argv' not in req, 'Python mode cannot include arbitrary command/argv')
        entry=req.get('entry','job.py')
        require(isinstance(entry,str) and NAME.fullmatch(entry) and not entry.startswith('.'), 'Invalid Python entry filename')
        raw,src=source_data(req.get('source'))
        files.append({'name':entry,'sha256':sha(raw),'bytes':len(raw),'source':src,'data':raw})
        modules=req.get('modules',[])
        require(isinstance(modules,list) and len(modules)<=10, 'Too many Python dependencies')
        for item in modules:
            require(isinstance(item,dict) and set(item)=={'name','source'}, 'Invalid module entry')
            name=item['name']
            require(isinstance(name,str) and NAME.fullmatch(name) and not name.startswith('.') and name not in {f['name'] for f in files}, 'Invalid/duplicate dependency name')
            data,provenance=source_data(item['source'])
            files.append({'name':name,'sha256':sha(data),'bytes':len(data),'source':provenance,'data':data})
        require(sum(f['bytes'] for f in files)<=MAX_TOTAL, 'Python bundle too large')
        argv=sanitize_argv(['python3',entry]+req.get('argv',[]))
    elif kind=='argv':
        require(not any(k in req for k in ('entry','source','modules','command')), 'Invalid argv-mode fields')
        argv=sanitize_argv(req.get('argv'))
    else:
        require(not any(k in req for k in ('entry','source','modules','argv')), 'Invalid shell-mode fields')
        shell_command=clean_text(req.get('command'),12000,'shell command')
    JOBS.mkdir(parents=True,mode=0o700,exist_ok=True)
    require(JOBS.is_dir() and not JOBS.is_symlink(), 'Unsafe execution plan directory')
    rid=uuid.uuid4().hex
    folder=JOBS/rid
    folder.mkdir(mode=0o700)
    try:
        file_meta=[]
        for f in files:
            secure_write(folder/f['name'], f['data'])
            file_meta.append({k:f[k] for k in ('name','sha256','bytes','source')})
        m={
            'version':4,'id':rid,'created':int(time.time()),'state':'prepared',
            'kind':kind,'reason':reason,'timeout':timeout,'ha_api_access':ha_api,
            'cwd':cwd,'argv':argv,'command':shell_command,'script_files':file_meta,
        }
        m['digest']=sha(pack({k:v for k,v in m.items() if k not in ('digest','state')}))
        secure_write(folder/'manifest.json',pack(m))
        return summary(m)
    except BaseException:
        for p in folder.iterdir():p.unlink()
        folder.rmdir()
        raise


def environment(ha_api):
    # No secrets in plan output. Opt-in HA API token for jobs that require it.
    env={k:os.environ[k] for k in ('PATH','LANG','TZ','TERM','HOME') if k in os.environ}
    env.setdefault('PATH','/usr/local/bin:/usr/bin:/bin')
    env.setdefault('LANG','C.UTF-8')
    env['PYTHONDONTWRITEBYTECODE']='1'
    if ha_api and os.environ.get('SUPERVISOR_TOKEN'):
        env['SUPERVISOR_TOKEN']=os.environ['SUPERVISOR_TOKEN']
    return env


def bounded_communicate(proc, timeout):
    """Drain subprocess pipes without unbounded Python memory consumption."""
    maxes={'stdout':32000, 'stderr':8000}
    buffers={name:bytearray() for name in maxes}
    truncated=False
    timed_out=False
    kill_deadline=None
    with selectors.DefaultSelector() as selector:
        for name, stream in (('stdout',proc.stdout),('stderr',proc.stderr)):
            os.set_blocking(stream.fileno(),False)
            selector.register(stream,selectors.EVENT_READ,name)
        deadline=time.monotonic()+timeout
        while selector.get_map() or proc.poll() is None:
            remaining=deadline-time.monotonic()
            if remaining<=0 and not timed_out:
                timed_out=True
                kill_deadline=time.monotonic()+3
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            if timed_out and time.monotonic()>kill_deadline:
                # A detached descendant may keep a pipe open despite group kill.
                for key in list(selector.get_map().values()):
                    selector.unregister(key.fileobj)
                    key.fileobj.close()
                break
            for key,_ in selector.select(timeout=max(0,min(.25,remaining)) if not timed_out else .05):
                chunk=os.read(key.fileobj.fileno(),32768)
                if not chunk:
                    selector.unregister(key.fileobj)
                    key.fileobj.close()
                    continue
                name=key.data
                room=maxes[name]-len(buffers[name])
                if room>0:buffers[name].extend(chunk[:room])
                if len(chunk)>room:truncated=True
            if timed_out and proc.poll() is not None and not selector.get_map():break
        rc=proc.wait(timeout=10)
    return {'returncode':124 if timed_out else rc,
            'stdout':buffers['stdout'].decode('utf-8','replace'),
            'stderr':('Command timed out\n' if timed_out else '')+buffers['stderr'].decode('utf-8','replace'),
            'truncated':truncated or timed_out}


def execute(req):
    require(isinstance(req,dict) and set(req)=={'op','execution_id','digest','approval'} and req.get('op')=='run_exec', 'Invalid execute request')
    folder,m=open_manifest(req['execution_id'])
    require(m['state']=='prepared', 'Execution is not pending (already executed or canceled)')
    require(time.time()-m['created'] <= VALID_AGE and m['created'] <= time.time()+60,'Execution plan expired')
    require(req['digest']==m['digest'] and req['approval']=='EXECUTE:'+m['digest'][:16], 'Approval or execution digest mismatch')
    # Verify plan code is untouched, even if something edited a staged file.
    for file in m['script_files']:
        name=file['name']
        require(NAME.fullmatch(name) is not None,'Invalid stored script name')
        candidate=folder/name
        require(candidate.is_file() and not candidate.is_symlink() and candidate.stat().st_nlink==1 and candidate.stat().st_size==file['bytes'] and sha(candidate.read_bytes())==file['sha256'], 'Staged script content modified')
    # Serialize job-state transitions; approval is single-use, no reboot replay.
    lock=folder/'execute.lock'
    with lock.open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        folder,m=open_manifest(req['execution_id'])
        require(m['state']=='prepared', 'Already executed')
        m['state']='running';m['run_started']=int(time.time())
        save_manifest(folder,m)
        argv = ['bash','-lc',m['command']] if m['kind']=='shell' else list(m['argv'])
        if m['kind']=='python':
            argv[1]=str(folder/argv[1])
        try:
            proc=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  cwd=folder if m['kind']=='python' else m['cwd'],env=environment(m['ha_api_access']),
                                  close_fds=True,start_new_session=True)
            answer=bounded_communicate(proc,m['timeout'])
        except FileNotFoundError:
            answer={'returncode':127,'stdout':'','stderr':'Executable not found','truncated':False}
        m['state']='done' if answer['returncode']==0 else 'failed'
        m['run_finished']=int(time.time())
        m['result']=answer
        save_manifest(folder,m)
        result=summary(m)
        return result


def handle(req):
    op=req.get('op') if isinstance(req,dict) else None
    if op=='prepare_exec':return prepare(req)
    if op=='inspect_exec':
        require(set(req)=={'op','execution_id'},'Invalid inspection request')
        return summary(open_manifest(req['execution_id'])[1])
    if op=='run_exec':return execute(req)
    raise Denied('Unknown execution operation')

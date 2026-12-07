#!/usr/bin/env python3
"""HA Maintenance Bridge v2 — bounded terminal diagnostics via existing HA MCP.

Install once from the Advanced SSH & Web Terminal app (with SUPERVISOR_TOKEN).
No new listening port, no SSH exposure. Read-only commands are explicitly vetted.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

VERSION = "2.0.0"
BASE = Path('/config/ha_maintenance_bridge')
HOOK = 'python3 -I /config/ha_maintenance_bridge/runner.py --launch'
ACTION_EXEC = "maintenance_bridge_exec: 'python3 -I /config/ha_maintenance_bridge/submit.py {{ command_b64 }}'"
ACTION_RESULT = "maintenance_bridge_result: 'python3 -I /config/ha_maintenance_bridge/submit.py --result {{ request_id }}'"
START = '# BEGIN ha_maintenance_bridge'
END = '# END ha_maintenance_bridge'
ADDON_SLUG = 'a0d7b954_ssh'

POLICY = r'''"""Strict command policy. No shell, no interpolation, no destructive commands."""
import os
import re
import shlex
from pathlib import Path

HA = {('core','info'),('core','stats'),('core','check'),
      ('supervisor','info'),('host','info'),('os','info'),
      ('addons','list'),('backups','list'),('network','info'),
      ('resolution','info')}
LIMIT = 384

class Denied(ValueError):
    pass

def safe_path(p):
    roots=('/config','/media','/share')
    if not any(p==root or p.startswith(root+'/') for root in roots):
        raise Denied('Allowed paths begin /config, /media or /share')
    raw=Path(p)
    if not raw.is_absolute() or '..' in raw.parts or any(q in ('.storage','.ssh','.gnupg','.git','ssl','secrets.yaml','secrets.yml','auth','credentials','tokens') for q in raw.parts):
        raise Denied('Protected path')
    if any(q.lower().endswith(('.key','.pem','.p12','.pfx','.db','.sqlite')) for q in raw.parts):
        raise Denied('Protected file type')
    # Add-on mounts may be symlinks (e.g. /config -> /homeassistant).
    # Compare canonical targets against canonical roots, never raw root strings.
    resolved=raw.resolve(strict=False)
    canonical_roots=[Path(root).resolve(strict=False) for root in roots]
    if any(root==Path('/') for root in canonical_roots) or not any(resolved==root or resolved.is_relative_to(root) for root in canonical_roots):
        raise Denied('Path escapes allowed folders')
    if '.storage' in resolved.parts or '.ssh' in resolved.parts or 'secrets.yaml' in resolved.parts:
        raise Denied('Protected resolved path')
    return str(raw)

def validate(command):
    if not isinstance(command,str) or not 1<=len(command)<=LIMIT or any(ord(c)<32 or ord(c)==127 for c in command):
        raise Denied('Invalid command text')
    try:
        v=shlex.split(command,posix=True)
    except ValueError as exc:
        raise Denied('Command parse error') from exc
    if not v or len(v)>8:
        raise Denied('Too many arguments')
    if v[0]=='ha' and len(v)==3 and tuple(v[1:]) in HA:
        return {'command':v,'timeout':180 if v[1:]==['core','check'] else 45}
    if v==['uptime'] or v==['date'] or v==['date','-Iseconds'] or v==['df','-h'] or v==['df','-h','/config'] or v==['df','-h','/media']:
        return {'command':v,'timeout':15}
    if v==['ps','-eo','pid,comm']:
        return {'command':v,'timeout':15}
    if v[0]=='ls' and 2<=len(v)<=3 and (len(v)==2 or v[1] in ('-l','-a','-la','-al','-lh','-lah')):
        safe_path(v[-1]); return {'command':v,'timeout':20}
    if v[0] in ('stat','sha256sum') and len(v)==2:
        safe_path(v[1]); return {'command':v,'timeout':20}
    if v[0]=='du' and len(v)==3 and v[1]=='-sh':
        safe_path(v[2]); return {'command':v,'timeout':30}
    if v[0]=='git' and len(v)>=5 and v[1]=='-C':
        root=safe_path(v[2])
        if not root.startswith(('/config/projects/','/config/viomi-', '/config/ha_maintenance_bridge/')):
            raise Denied('Git repo is outside project directories')
        if v[3:]==['status','--short'] or v[3:]==['diff','--stat'] or v[3:]==['log','-5','--oneline']:
            return {'command':v,'timeout':30}
    raise Denied('Command not in diagnostic allowlist')
'''

SUBMIT = r'''#!/usr/bin/env python3
"""HA Core-side queue entrypoint, called by templated shell_command actions."""
import base64, json, os, re, sys, tempfile, time, uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from policy import validate, Denied
BASE=Path('/config/ha_maintenance_bridge')
REQ=BASE/'requests'; RES=BASE/'results'
ID=re.compile(r'[a-f0-9]{32}\Z')

def atomic(path, data):
    fd=os.open(path, os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,ensure_ascii=True,separators=(',',':'))
            f.flush();os.fsync(f.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise

def result(rid):
    if not ID.fullmatch(rid): raise ValueError('Invalid request ID')
    p=RES/(rid+'.json')
    if p.is_file():
        if p.stat().st_size>66000: raise ValueError('Oversized result')
        with p.open() as f: return json.load(f)
    return {'request_id':rid,'state':'pending' if (REQ/(rid+'.json')).is_file() else 'not_found'}

def main():
    if len(sys.argv)==3 and sys.argv[1]=='--result':
        print(json.dumps(result(sys.argv[2]),ensure_ascii=True));return
    if len(sys.argv)!=2 or not re.fullmatch(r'[A-Za-z0-9_-]{1,1024}',sys.argv[1]):
        raise ValueError('Invalid command encoding')
    value=sys.argv[1]
    try:
        cmd=base64.urlsafe_b64decode(value+'='*(-len(value)%4)).decode('utf-8')
    except (ValueError,UnicodeDecodeError) as exc:
        raise ValueError('Invalid command encoding') from exc
    task=validate(cmd)
    if not (REQ.is_dir() and RES.is_dir()): raise RuntimeError('Worker not installed')
    if len(list(REQ.glob('*.json')))>30: raise RuntimeError('Request queue is full')
    rid=uuid.uuid4().hex
    atomic(REQ/(rid+'.json'),{'id':rid,'created':time.time(),'command':task['command'],'timeout':task['timeout']})
    until=time.monotonic()+42
    while time.monotonic()<until:
        found=result(rid)
        if found['state']!='pending':
            print(json.dumps(found,ensure_ascii=True));return
        time.sleep(0.25)
    print(json.dumps({'request_id':rid,'state':'pending'},ensure_ascii=True))

if __name__=='__main__':
    try: main()
    except Exception as e:
        print(json.dumps({'state':'rejected','error':str(e)},ensure_ascii=True))
        sys.exit(1)
'''

RUNNER = r'''#!/usr/bin/env python3
"""Read-only process in Advanced SSH & Web Terminal app, no listening socket."""
import fcntl, json, os, re, signal, subprocess, sys, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from policy import validate, Denied
BASE=Path('/config/ha_maintenance_bridge')
REQ=BASE/'requests'; RES=BASE/'results'
ID=re.compile(r'[a-f0-9]{32}\Z')
STOP=False

def atomic(path, data):
    tmp=path.with_name('.'+path.name+'.'+str(os.getpid()))
    fd=os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,ensure_ascii=True,separators=(',',':'));f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def execute(command,timeout):
    check=validate(' '.join(__import__('shlex').quote(x) for x in command))
    if check['command']!=command or check['timeout']!=timeout: raise Denied('Policy mismatch')
    # The addon initializes SUPERVISOR_TOKEN in a login shell. ha commands are fixed allowlist entries.
    if command[0]=='ha':
        argv=['bash','-lc','ha '+command[1]+' '+command[2]]
    else:
        argv=command
    try:
        r=subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                         timeout=timeout,check=False)
        out=r.stdout[:32000].decode('utf-8',errors='replace')
        err=r.stderr[:8000].decode('utf-8',errors='replace')
        return {'returncode':r.returncode,'stdout':out,'stderr':err,
                'truncated':len(r.stdout)>32000 or len(r.stderr)>8000}
    except subprocess.TimeoutExpired:
        return {'returncode':124,'stdout':'','stderr':'Command timed out','truncated':False}
    except FileNotFoundError:
        return {'returncode':127,'stdout':'','stderr':'Command not found in SSH addon','truncated':False}

def run_one(path):
    rid=path.stem
    if not ID.fullmatch(rid):return
    target=RES/(rid+'.json')
    if target.exists():path.unlink(missing_ok=True);return
    try:
        if path.is_symlink() or path.stat().st_size>3000:raise ValueError('Invalid queue entry')
        req=json.loads(path.read_text(encoding='utf-8'))
        if req.get('id')!=rid or not isinstance(req.get('created'),(float,int)) or abs(time.time()-req['created'])>240:
            raise ValueError('Stale or modified request')
        argv=req['command'];timeout=req['timeout']
        if not isinstance(argv,list) or not all(isinstance(s,str) for s in argv):
            raise ValueError('Invalid argv')
        result=execute(argv,timeout)
        result.update(request_id=rid,state='done',command=argv)
    except Exception as exc:
        result={'request_id':rid,'state':'rejected','error':str(exc)}
    atomic(target,result)
    path.unlink(missing_ok=True)

def daemon():
    REQ.mkdir(parents=True,exist_ok=True)
    RES.mkdir(parents=True,exist_ok=True)
    lock=BASE/'runner.lock'
    with lock.open('a') as f:
        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        print('Maintenance Bridge v2 runner started',flush=True)
        while True:
            for path in sorted(REQ.glob('*.json'))[:32]:
                run_one(path)
            # Health marker: non-sensitive; always replace atomically.
            atomic(BASE/'runner-health.json',{'running':True,'timestamp':time.time(),'pid':os.getpid()})
            # Bound historical output retention; do not delete newer files or queued work.
            for path in list(RES.glob('*.json'))[:500]:
                try:
                    if time.time()-path.stat().st_mtime>86400:path.unlink()
                except FileNotFoundError:pass
            time.sleep(1)

def launch():
    log=BASE/'runner.log'
    with log.open('ab') as stream:
        subprocess.Popen([sys.executable,'-I',str(Path(__file__).resolve()),'--daemon'],
                         stdin=subprocess.DEVNULL,stdout=stream,stderr=stream,close_fds=True,
                         start_new_session=True)
    print('Worker launch requested')

if __name__=='__main__':
    if sys.argv[1:]==['--daemon']: daemon()
    elif sys.argv[1:]==['--launch']: launch()
    else: raise SystemExit('Specify --daemon or --launch')
'''

FILES = {'policy.py': POLICY,'submit.py':SUBMIT,'runner.py':RUNNER}

class InstallError(RuntimeError): pass

def load_json(url, payload=None):
    token=os.environ.get('SUPERVISOR_TOKEN')
    if not token: raise InstallError('SUPERVISOR_TOKEN unavailable: run in Advanced SSH & Web Terminal')
    body=json.dumps(payload).encode() if payload is not None else None
    headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
    req=urllib.request.Request(url,method='POST' if body is not None else 'GET',headers=headers,data=body)
    try:
        with urllib.request.urlopen(req,timeout=30) as resp:
            if resp.status>=400:raise InstallError('Supervisor HTTP '+str(resp.status))
            raw=resp.read(256000)
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise InstallError('Supervisor HTTP '+str(e.code)) from None

def read_file(path):
    if path.is_symlink():raise InstallError('Symlink '+str(path))
    try:s=path.stat()
    except FileNotFoundError:return None
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size>2*1024*1024:
        raise InstallError('Unsafe file '+str(path))
    return path.read_bytes()

def atomic_write(path,new):
    before=read_file(path)
    oldstat=path.stat() if before is not None else None
    with tempfile.NamedTemporaryFile(prefix='.maintenance-v2-',dir=path.parent,delete=False) as t:
        tmp=Path(t.name)
        t.write(new);t.flush();os.fsync(t.fileno())
        if oldstat is not None:
            os.fchmod(t.fileno(),stat.S_IMODE(oldstat.st_mode))
            try:os.fchown(t.fileno(),oldstat.st_uid,oldstat.st_gid)
            except PermissionError:raise InstallError('Cannot preserve file owner')
        else:os.fchmod(t.fileno(),0o644)
    try:
        if read_file(path)!=before:raise InstallError('Concurrent file modification '+str(path))
        if before is None:
            os.link(tmp,path)
        else:
            os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def locate_block(root):
    candidates=[]
    # Only scan YAML, not secrets or large application data; don't follow symlinks.
    skip={'.storage','.git','custom_components','www','media','deps','tts','backups','backup','viomi-map-manager','ha_maintenance_bridge'}
    for folder, dirs, names in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if d not in skip and not d.startswith('.') and not (Path(folder)/d).is_symlink()]
        if len(candidates)>1:break
        for name in names:
            if not name.endswith(('.yaml','.yml')) or name.startswith(('secret','backup','.')):continue
            p=Path(folder)/name
            if p.is_symlink():continue
            content=read_file(p)
            if content and START.encode() in content:
                candidates.append((p,content))
    if len(candidates)!=1:
        raise InstallError('Expected exactly one installed v1 managed YAML block, found '+str(len(candidates)))
    return candidates[0]

def patched_yaml(content,remove=False):
    raw=content.decode('utf-8')
    lines=raw.splitlines(keepends=True)
    starts=[i for i,line in enumerate(lines) if line.lstrip().startswith(START)]
    ends=[i for i,line in enumerate(lines) if line.lstrip().startswith(END)]
    if len(starts)!=1 or len(ends)!=1 or not starts[0]<ends[0]:raise InstallError('Invalid bridge markers')
    a,b=starts[0],ends[0]
    block=''.join(lines[a+1:b])
    core={
     'maintenance_bridge_probe':'probe', 'maintenance_bridge_storage':'storage',
     'maintenance_bridge_components':'components', 'maintenance_bridge_processes':'processes',
     'maintenance_bridge_viomi':'viomi',
    }
    for k,arg in core.items():
        expected=f"{k}: 'python3 -I /config/ha_maintenance_bridge/diagnostics.py {arg}'"
        if len(re.findall(r'^\s*'+k+r':',block,flags=re.M))!=1 or expected not in block:
            raise InstallError('v1 marker content differs: '+k)
    prefix=re.match(r'(\s*)maintenance_bridge_probe:',next(x for x in lines[a+1:b] if 'maintenance_bridge_probe:' in x)).group(1)
    nl='\r\n' if '\r\n' in raw else '\n'
    additions=[prefix+ACTION_EXEC+nl,prefix+ACTION_RESULT+nl]
    have=[ACTION_EXEC in block,ACTION_RESULT in block]
    if any(have) and not all(have):raise InstallError('Incomplete existing v2 block')
    if all(have):return content if not remove else ''.join(lines[:b-2]+lines[b:]).encode()
    if remove:return content
    return ''.join(lines[:b]+additions+lines[b:]).encode('utf-8')

def modify_options(remove=False):
    base='http://supervisor/addons/self'
    resp=load_json(base+'/info')
    info=resp.get('data',{})
    if info.get('slug')!=ADDON_SLUG:raise InstallError('Wrong addon: run this script in Advanced SSH & Web Terminal')
    opts=info.get('options')
    if not isinstance(opts,dict) or not isinstance(opts.get('init_commands'),list):
        raise InstallError('No init_commands in SSH addon')
    cmds=opts['init_commands']
    if not all(isinstance(c,str) for c in cmds):raise InstallError('Unexpected init_commands values')
    new=[c for c in cmds if c!=HOOK] if remove else cmds+([] if HOOK in cmds else [HOOK])
    changed=new!=cmds
    if changed:
        result=load_json(base+'/options',{'options':{**opts,'init_commands':new}})
        if result.get('result')!='ok':raise InstallError('Addon options update not confirmed')
    verify=load_json(base+'/info').get('data',{}).get('options',{}).get('init_commands')
    if not isinstance(verify,list) or (HOOK in verify)==remove:raise InstallError('Addon autostart not persisted')
    return changed

def reload_shell():
    res=load_json('http://supervisor/core/api/services/shell_command/reload',{})
    return res

def install(root):
    if not (root/'configuration.yaml').is_file():raise InstallError('Not HA /config')
    if not (BASE/'diagnostics.py').is_file():raise InstallError('v1 diagnostics missing; do not overwrite')
    p, before=locate_block(root)
    after=patched_yaml(before)
    BASE.mkdir(mode=0o755,exist_ok=True)
    created=[]
    options_changed=False
    try:
        for name,src in FILES.items():
            file=BASE/name
            prev=read_file(file)
            if prev is not None and prev!=src.encode():raise InstallError('Existing modified file: '+str(file))
            if prev is None:
                atomic_write(file,src.encode());created.append(file)
        for folder in ('requests','results'):
            d=BASE/folder
            if d.is_symlink():raise InstallError('Unsafe queue directory')
            d.mkdir(mode=0o755,exist_ok=True)
        if before!=after:
            atomic_write(p,after);created.append(p)
        r=subprocess.run(['ha','core','check'],stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=240,check=False)
        if r.returncode!=0:raise InstallError('ha core check failed: '+r.stderr[-1000:].decode(errors='replace'))
        reload_shell()
        options_changed=modify_options()
        subprocess.run([sys.executable,'-I',str(BASE/'runner.py'),'--launch'],timeout=20,check=True)
        deadline=time.monotonic()+10
        health=BASE/'runner-health.json'
        while time.monotonic()<deadline:
            if health.exists() and time.time()-json.loads(health.read_text()).get('timestamp',0)<4:break
            time.sleep(.25)
        else:raise InstallError('Worker did not report health; inspect /config/ha_maintenance_bridge/runner.log')
    except BaseException:
        # Undo only the addon hook we installed, before removing its runtime.
        if options_changed:
            try:modify_options(remove=True)
            except Exception:print('WARNING: verify SSH addon init_commands manually',file=sys.stderr)
        # Never blindly revert already running addon settings or overwrite concurrent edits.
        for file in reversed(created):
            try:
                if file==p and read_file(p)==after:atomic_write(p,before)
                elif file!=p and file.is_file() and file.name in FILES and read_file(file)==FILES[file.name].encode():file.unlink()
            except Exception:pass
        try:reload_shell()
        except Exception:pass
        raise
    print('PASS: ha core check, shell_command reload, addon autostart, runner heartbeat')
    print('READY: shell_command.maintenance_bridge_exec (command_b64) and maintenance_bridge_result (request_id)')
    print('DEFAULT: only read-only, allowlisted commands; no arbitrary root shell')

def selftest():
    with tempfile.TemporaryDirectory() as d:
        import importlib.util
        policy_path=Path(d)/'policy.py';policy_path.write_text(POLICY)
        spec=importlib.util.spec_from_file_location('policy',policy_path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        for cmd in ('ha core info','ha supervisor info','ls -la /config','df -h /config','uptime', 'sha256sum /config/custom_components/xiaomi_viomi/manifest.json'):
            assert module.validate(cmd)['command']
        # Simulate the real HA add-on where /config is mounted as a symlink.
        from unittest.mock import patch
        original_resolve=Path.resolve
        def resolve_mounted(path, strict=False):
            value=str(path)
            if value=='/config' or value.startswith('/config/'):
                return Path('/homeassistant'+value[len('/config'):])
            return original_resolve(path,strict=strict)
        with patch.object(Path,'resolve',resolve_mounted):
            assert module.validate('ls -la /config')['command']==['ls','-la','/config']
            assert module.validate('sha256sum /config/custom_components/xiaomi_viomi/manifest.json')['command']
            for path in ('/config/../etc','/config/.storage','/config/secrets.yaml','/configuration'):
                try:module.validate('ls -la '+path)
                except module.Denied:pass
                else:raise AssertionError('unsafe allowed under mounted root: '+path)
        for cmd in ('rm -rf /','bash -c "id"','cat /config/secrets.yaml','ls -la /config/.storage','ha core restart','ha addons install X','ls -la /etc','sha256sum /config/.storage/auth','ha core info; reboot','python3 -c "print(2)"'):
            try:module.validate(cmd)
            except module.Denied:pass
            else:raise AssertionError('unsafe allowed: '+cmd)
        for src in FILES.values():compile(src,'<runtime>','exec')
        core=("# BEGIN ha_maintenance_bridge actions\n"+
              "  maintenance_bridge_probe: 'python3 -I /config/ha_maintenance_bridge/diagnostics.py probe'\n"+
              "  maintenance_bridge_storage: 'python3 -I /config/ha_maintenance_bridge/diagnostics.py storage'\n"+
              "  maintenance_bridge_components: 'python3 -I /config/ha_maintenance_bridge/diagnostics.py components'\n"+
              "  maintenance_bridge_processes: 'python3 -I /config/ha_maintenance_bridge/diagnostics.py processes'\n"+
              "  maintenance_bridge_viomi: 'python3 -I /config/ha_maintenance_bridge/diagnostics.py viomi'\n"+
              "# END ha_maintenance_bridge\n")
        upgraded=patched_yaml(core.encode())
        assert upgraded!=core.encode() and patched_yaml(upgraded)==upgraded
        assert patched_yaml(upgraded,remove=True)==core.encode()
        assert b'{{ command_b64 }}' in upgraded
    print('PASS: policy, syntax, YAML idempotence & rollback markers')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--self-test',action='store_true')
    args=p.parse_args()
    if args.self_test or not args.apply:selftest()
    if args.apply:
        root=Path('/config') if Path('/config/configuration.yaml').is_file() else Path('/homeassistant')
        try:install(root)
        except (InstallError,OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired) as e:
            sys.exit('FAILED: '+str(e))

if __name__=='__main__': main()

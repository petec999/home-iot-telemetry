#!/usr/bin/env python3
"""Upgrade HA Maintenance Bridge v3 -> v4 with consent-scoped Python/terminal jobs.

Run once from Advanced SSH & Web Terminal. Fetches exactly pinned GitHub files,
validates SHA-256, backs up/restarts only the bridge, tests through its queue.
The installer performs one harmless, documented `python3 -c print(...)` smoke
job. It neither opens any network ports nor changes HA/WireGuard configuration.
"""
from __future__ import annotations

import argparse
import base64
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

BASE=Path('/config/ha_maintenance_bridge')
REPO='petec999/home-iot-telemetry'
SUBDIR='home_assistant/maintenance_bridge/v4'
OLD={
    'operations.py':'025cd1105e4c3f083eb369867d2dc31b59c7643d2e743edf53c4330523a58db1',
    'runner.py':'744a95e9bb6fd894e45b82c8061c5261ca567b174ce636ec451d5cf367518c5c',
    'submit.py':'415fb7335c579a529eeb03a1042ad06c08f446be1509291bd89375acf1e5de03',
    'policy.py':'2a43e6969d4afd45c20fdbab6bad168d269d077b4c3313fa30a452bff3011cba',
}
NEW={
    'operations.py':'55acdce804432f9baa543af5eace665ffc418eed0cae37ced67a4287dd5569fe',
    'runner.py':'5123f84fdab426c3b5e97f56a917d9600177ce81ff572c76bf5ec17e8b088334',
    'approved_execution.py':'28c5990273fcf43f3fb7b87c4ee8540d72dbe0b2ae22516950ad5010c8d561c7',
}
class InstallError(RuntimeError):pass

def require(ok,message):
    if not ok:raise InstallError(message)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def read_regular(path):
    require(not path.is_symlink(),'Symlink in bridge runtime: '+str(path))
    try:st=path.lstat()
    except FileNotFoundError:return None
    require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size<1024*1024,'Unsafe local file '+str(path))
    return path.read_bytes()

def atomic_replace(path, raw):
    old=read_regular(path)
    st=path.stat() if old is not None else None
    fd,name=tempfile.mkstemp(prefix='.ha-v4-upgrade-',dir=path.parent)
    temp=Path(name)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode) if st is not None else 0o644)
            if st is not None:os.fchown(f.fileno(),st.st_uid,st.st_gid)
            f.write(raw);f.flush();os.fsync(f.fileno())
        require(read_regular(path)==old,'Concurrent runtime change')
        if old is None:os.link(temp,path,follow_symlinks=False)
        else:os.replace(temp,path)
        root_fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(root_fd)
        finally:os.close(root_fd)
    finally:temp.unlink(missing_ok=True)

def download(ref):
    require(isinstance(ref,str) and re.fullmatch(r'[a-f0-9]{40}',ref), 'Full 40-digit Git commit SHA is mandatory')
    result={}
    for name,expected in NEW.items():
        url=f'https://raw.githubusercontent.com/{REPO}/{ref}/{SUBDIR}/{name}'
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        req=urllib.request.Request(url,headers={'User-Agent':'HA-Maintenance-Bridge-v4/1'})
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=30) as resp:
            require(resp.status==200 and resp.geturl()==url,'Unexpected GitHub response')
            raw=resp.read(256*1024+1)
        require(0<len(raw)<=256*1024 and sha(raw)==expected,'Downloaded file SHA-256 mismatch: '+name)
        compile(raw,name,'exec')
        result[name]=raw
    return result

def runner_pid(version=None):
    path=BASE/'runner-health.json'
    require(path.is_file() and not path.is_symlink(),'Missing runner heartbeat')
    data=json.loads(path.read_text())
    require(time.time()-data.get('timestamp',0)<8,'Runner heartbeat not fresh')
    if version:require(data.get('version')==version,'Unexpected runner version')
    pid=data.get('pid')
    require(type(pid) is int and pid>1 and pid!=os.getpid(),'Invalid runner PID')
    proc=Path('/proc')/str(pid)
    args=(proc/'cmdline').read_bytes().split(b'\x00')
    require(args and Path(args[0].decode('utf-8','replace')).name.startswith('python'), 'Worker executable mismatch')
    require(b'--daemon' in args and any(x.endswith(b'/ha_maintenance_bridge/runner.py') for x in args), 'Not this bridge runner')
    target=(BASE/'runner.lock').stat()
    holds=False
    for fd in (proc/'fd').iterdir():
        try:
            st=fd.stat()
            if (st.st_dev,st.st_ino)==(target.st_dev,target.st_ino):holds=True;break
        except (FileNotFoundError,PermissionError):continue
    require(holds,'PID does not own bridge runner.lock')
    return pid

def stop_runner(version):
    pid=runner_pid(version)
    os.kill(pid,signal.SIGTERM)
    end=time.monotonic()+15
    with (BASE/'runner.lock').open('a') as f:
        while time.monotonic()<end:
            try:
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                fcntl.flock(f,fcntl.LOCK_UN)
                return
            except BlockingIOError:time.sleep(.2)
    raise InstallError('Runner did not exit; cannot safely replace modules')

def start_runner(version):
    proc=subprocess.run([sys.executable,'-I',str(BASE/'runner.py'),'--launch'],stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15,check=False)
    require(proc.returncode==0,'Runner launch failed: '+proc.stderr.decode('utf-8','replace')[:200])
    end=time.monotonic()+15
    while time.monotonic()<end:
        try:runner_pid(version);return
        except (OSError,ValueError,InstallError):time.sleep(.25)
    raise InstallError('Runner v'+version+' not healthy; see runner.log')

def send_manage(payload):
    encoded=base64.urlsafe_b64encode(json.dumps(payload,separators=(',',':'),ensure_ascii=True).encode()).decode().rstrip('=')
    proc=subprocess.run([sys.executable,'-I',str(BASE/'submit.py'),'--manage',encoded],
                        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=55,check=False)
    require(proc.returncode==0,'Bridge queue refused test: '+proc.stderr.decode('utf-8','replace')[:200])
    response=json.loads(proc.stdout.decode())
    if response.get('state')=='pending':
        rid=response['request_id']
        end=time.monotonic()+25
        while time.monotonic()<end:
            proc=subprocess.run([sys.executable,'-I',str(BASE/'submit.py'),'--result',rid],capture_output=True,timeout=10)
            require(proc.returncode==0,'Cannot retrieve pending queue result')
            response=json.loads(proc.stdout)
            if response.get('state') not in ('pending','not_found'):break
            time.sleep(.5)
    return response

def smoke_tests():
    # First prove new behavior without executing a job; then perform an explicitly
    # documented harmless print-only one-shot job as part of this installer.
    source={'type':'inline','content_b64':base64.urlsafe_b64encode(b'print(314159)\n').decode().rstrip('=')}
    planned=send_manage({'op':'prepare_exec','kind':'python','reason':'Installer smoke test: print integer only',
                        'source':source,'timeout':10})
    require(planned.get('state')=='prepared' and planned.get('approval_to_run','').startswith('EXECUTE:'),
            'v4 plan queue did not return prepared: '+json.dumps(planned)[:400])
    prepared=send_manage({'op':'inspect_exec','execution_id':planned['id']})
    require(prepared.get('state')=='prepared' and prepared['digest']==planned['digest'],'Execution inspect failed')
    result=send_manage({'op':'run_exec','execution_id':planned['id'],
                       'digest':planned['digest'],'approval':planned['approval_to_run']})
    require(result.get('state')=='done' and result.get('result',{}).get('returncode')==0 and
            result['result'].get('stdout')=='314159\n',
            'v4 execution roundtrip failed: '+json.dumps(result,ensure_ascii=True)[:500])
    replay=send_manage({'op':'run_exec','execution_id':planned['id'],
                        'digest':planned['digest'],'approval':planned['approval_to_run']})
    require(replay.get('state')=='rejected' and 'not pending' in replay.get('error','').lower(),
            'Repeated execution was not rejected')
    # Legacy v3 read/test functionality must remain available.
    legacy=send_manage({'op':'test','kind':'sha256','path':'/config/configuration.yaml'})
    require(legacy.get('state')=='done' and re.fullmatch(r'[a-f0-9]{64}',legacy.get('sha256','')),
            'Legacy management SHA-256 test failed')
    print('PASS: Python one-shot, inspect, approval, terminal runner, replay refusal, legacy SHA-256')

def install(ref):
    require(os.environ.get('SUPERVISOR_TOKEN'),'Run inside Advanced SSH & Web Terminal with Supervisor token')
    require(BASE.is_dir() and not BASE.is_symlink(),'Missing installed HA Maintenance Bridge')
    require((BASE/'requests').is_dir() and not any((BASE/'requests').glob('*.json')),
            'Bridge has pending requests; refusing concurrent upgrade')
    for filename in ('submit.py','policy.py'):
        require(sha(read_regular(BASE/filename) or b'')==OLD[filename], 'Unexpected installed '+filename)
    files=download(ref)
    old_sources={name:read_regular(BASE/name) for name in NEW}
    for name,expected in OLD.items():
        if name in NEW:
            data=old_sources[name]
            require((data is not None and sha(data)==expected) or data==files[name],
                    'Local v3 source differs from expected: '+name)
    require(old_sources['approved_execution.py'] in (None,files['approved_execution.py']),
            'Unexpected approved_execution.py exists; cannot overwrite')
    already=all(old_sources[name]==data for name,data in files.items())
    if already:
        runner_pid('4.0.0')
        smoke_tests()
        print('READY: v4 already installed; verified')
        return
    runner_pid('3.0.0')
    folder=BASE/'upgrade-backups'/(str(int(time.time()))+'-'+uuid.uuid4().hex[:8]+'-v4')
    folder.mkdir(mode=0o700,parents=True)
    for name,data in old_sources.items():
        if data is not None:
            with (folder/(name+'.bak')).open('xb') as f:
                os.fchmod(f.fileno(),0o600);f.write(data);f.flush();os.fsync(f.fileno())
    manifest={'v':4,'created':int(time.time()),'before':{name:(sha(v) if v is not None else None) for name,v in old_sources.items()},
              'after':NEW,'ref':ref}
    with (folder/'manifest.json').open('x') as f:
        json.dump(manifest,f,sort_keys=True)
    print('Backup:',folder,flush=True)
    stopped=False;updated=[]
    try:
        stop_runner('3.0.0');stopped=True
        for name,data in files.items():
            target=BASE/name
            if read_regular(target)!=data:
                atomic_replace(target,data);updated.append(name)
        start_runner('4.0.0')
        smoke_tests()
    except BaseException:
        if stopped:
            try:
                try:stop_runner('4.0.0')
                except (InstallError,OSError,ValueError):pass
                for name in reversed(updated):
                    target=BASE/name
                    if read_regular(target)==files[name]:
                        prev=old_sources[name]
                        if prev is None:target.unlink()
                        else:atomic_replace(target,prev)
                start_runner('3.0.0')
                print('ROLLBACK: restored v3 bridge modules and restarted v3 runner',file=sys.stderr)
            except BaseException as ex:
                print('WARNING: automatic rollback incomplete, use backup',folder,type(ex).__name__,file=sys.stderr)
        raise
    print('READY: Maintenance Bridge v4 — approval-scoped Python, argv and shell operations')
    print('No HA Core restart, no WireGuard changes, no new listening ports')

def selftest():
    require(len(NEW)==3 and all(re.fullmatch(r'[a-f0-9]{64}',v) for v in NEW.values()),'Invalid expected SHA-256')
    require(all(x.endswith('.py') and '/' not in x for x in NEW),'Unsafe target module')
    require('operations.py' in OLD and 'runner.py' in OLD,'Missing predecessor')
    print('PASS: v4 installer manifests, hash pinning and rollback preflight')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test',action='store_true')
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--ref',help='Full immutable GitHub commit SHA')
    args=parser.parse_args()
    try:
        if args.self_test or not args.apply:selftest()
        if args.apply:
            require(args.ref is not None,'--apply requires --ref')
            install(args.ref)
    except (InstallError,ValueError,OSError,subprocess.SubprocessError,urllib.error.URLError) as ex:
        sys.exit('FAILED: '+str(ex))

if __name__=='__main__':main()

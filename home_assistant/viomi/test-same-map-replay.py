#!/usr/bin/env python3
"""Viomi V8 0017: same-map replay only; deliberately no cross-floor restore."""
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import tarfile
import tempfile
import time
from datetime import datetime, timezone

CAP=Path('/tmp/viomi-capture.py')
ROOT=Path('/config/viomi-map-manager/evidence')
ARCHIVE=ROOT/'parter-20261205T162018833828Z-native.zip'
MARKER='mnt/UDISK/config/memory_map_specail.ini'
LOG='mnt/UDISK/log/'
NAMES=('carto_slam.data','resume_data.info','scheme_data.info1796383779','customer_map_list_path.plan')
EXPECTED={MARKER,*[LOG+n for n in NAMES]}
MANAGER='/etc/init.d/robotManager'
LINK='/etc/rc.d/S90robotManager'
GUARD=r'''
for p in /proc/[0-9]*/comm; do
    [ -r "$p" ] || continue
    n=$(cat "$p" 2>/dev/null) || continue
    case "$n" in Monitor|RobotApp|AuxCtrl|everest-server|upgrade|log-server)
        echo "Aktywny proces: $n" >&2; exit 31;;
    esac
done
'''

def require(ok,msg):
    if not ok:
        raise RuntimeError(msg)

def remote(r,t,script,limit=16384,timeout=30):
    return r.c.execute(t.command,script.encode('ascii'),limit,timeout)

def boot(r,t):
    v=remote(r,t,'cat /proc/sys/kernel/random/boot_id\n').decode().strip()
    require(bool(re.fullmatch(r'[0-9a-f-]{36}',v)),'Nieprawidlowy boot ID')
    return v

def status(r,t):
    return remote(r,t,'if [ -L '+LINK+' ]; then echo enabled; else echo disabled; fi\n').strip()

def quiet(r,t):
    remote(r,t,'set -eu\n[ ! -e '+LINK+' ] && [ ! -L '+LINK+' ]\n'+GUARD+'\necho QUIET\n')

def await_boot(m,r,old,enabled):
    deadline=time.monotonic()+300
    while time.monotonic()<deadline:
        time.sleep(5)
        try:
            t=m.ssh_transport(r)
            if boot(r,t)==old or status(r,t)!=enabled:
                continue
            if enabled==b'disabled':
                quiet(r,t)
                time.sleep(8)
                quiet(r,t)
            else:
                m.docked()
            return t
        except (ValueError,RuntimeError,OSError,TimeoutError,subprocess.SubprocessError):
            continue
    raise RuntimeError('Brak potwierdzenia oczekiwanego rozruchu')

def restart(t):
    # SSH may disconnect normally during reboot. New boot_id is required later.
    try:
        subprocess.run(t.command,input=b'sync; reboot\n',timeout=30,check=False)
    except subprocess.TimeoutExpired:
        pass

def make_tar(files):
    require(set(files)==EXPECTED,'Archiwum zawiera inny zestaw plikow')
    require(files[MARKER]==b'','Niezgodny marker; nic nie zmieniono')
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w',format=tarfile.USTAR_FORMAT) as z:
        for n in NAMES:
            b=files[LOG+n]
            require(0<len(b)<=8*1024*1024,'Niewlasciwy rozmiar pliku mapy')
            f=tarfile.TarInfo(n)
            f.size=len(b)
            f.mode=0o600
            z.addfile(f,io.BytesIO(b))
    return buf.getvalue()

def replay_script(stage, directory='/mnt/UDISK/log', guard=GUARD):
    # Only fixed names; stage is generated locally. No untrusted archive paths.
    require(bool(re.fullmatch(r'\.viomi-replay-[0-9a-f]{24}',stage)),'Nieprawidlowy katalog etapowy')
    return 'set -eu\numask 077\ncd '+shlex.quote(directory)+'\n'+guard+'\n'+r'''
s='''+shlex.quote(stage)+r'''
mkdir "$s"
cleanup() {
    for f in '''+' '.join(NAMES)+r'''; do
        rm -f "$s/$f" "$s/new-$f"
    done
    rmdir "$s"
}
trap cleanup EXIT
tar -xf - -C "$s"
# Before changing ANY destination: compare every incoming byte to the live file.
for f in '''+' '.join(NAMES)+r'''; do
    [ -f "$f" ] && [ ! -L "$f" ]
    [ -f "$s/$f" ] && [ ! -L "$s/$f" ]
    cmp "$f" "$s/$f" >/dev/null
    cp -p "$f" "$s/new-$f"
    cat "$s/$f" > "$s/new-$f"
    cmp "$s/$f" "$s/new-$f" >/dev/null
done
'''+guard+r'''
# Same content only. Each rename stays within the same filesystem.
for f in '''+' '.join(NAMES)+r'''; do
    cmp "$f" "$s/$f" >/dev/null
    printf 'BEFORE '; ls -lid "$f"
    mv -f "$s/new-$f" "$f"
    cmp "$f" "$s/$f" >/dev/null
    printf 'REPLAYED '; ls -lid "$f"
done
sync
echo REPLAY_OK
'''

def selftest():
    data={MARKER:b'',**{LOG+n:('test:'+n).encode() for n in NAMES}}
    tar=make_tar(data)
    stage='.viomi-replay-'+'a'*24
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)
        for n in NAMES:
            (path/n).write_bytes(data[LOG+n])
            (path/n).chmod(0o640)
        old={n:(path/n).stat().st_ino for n in NAMES}
        cmd=['sh','-c',replay_script(stage,d,guard='')]
        p=subprocess.run(cmd,input=tar,capture_output=True,check=True)
        require(b'REPLAY_OK' in p.stdout,'Self-test replay failed')
        require(not (path/stage).exists(),'Self-test cleanup failed')
        for n in NAMES:
            require((path/n).read_bytes()==data[LOG+n],'Self-test bytes changed')
            require((path/n).stat().st_mode&0o777==0o640,'Self-test permissions changed')
            require((path/n).stat().st_ino!=old[n],'Self-test rename missing')
        (path/NAMES[-1]).write_bytes(b'different')
        old={n:(path/n).stat().st_ino for n in NAMES}
        p=subprocess.run(cmd,input=tar,capture_output=True)
        require(p.returncode!=0,'Self-test mismatch accepted')
        require(all((path/n).stat().st_ino==old[n] for n in NAMES),'Self-test partial write on mismatch')
    print('PASS: offline replay, identyczne bajty, uprawnienia, odrzucenie roznej mapy',flush=True)

def main():
    os.umask(0o077)
    selftest()
    spec=importlib.util.spec_from_file_location('cap',CAP)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    with tempfile.TemporaryDirectory() as d:
        r=m.load_modules(Path(d))
        saved,files=r.c.read_bundle(ARCHIVE)
        require(saved['floor_label_user_supplied']=='parter','Inna kondygnacja')
        require(saved['analysis']['candidate_validation']['map_id']==1796383779,'Inne ID mapy')
        payload=make_tar(files)
        m.docked()
        t=m.ssh_transport(r)
        require(status(r,t)==b'enabled','robotManager nie jest wlaczony')
        live,livefiles=r.c.collect(t,'parter')
        require(live['files']==saved['files'] and live['inventory']==saved['inventory'],'Mapa zmienila sie; test przerwany przed zapisem')
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup=ROOT/('parter-'+stamp+'-before-replay.zip')
        r.c.save_bundle(backup,live,livefiles)
        require(r.c.read_bundle(backup)[0]['files']==saved['files'],'Kopia awaryjna niezgodna')
        m.docked()
        old=boot(r,t)
        replayed=False
        normal=False
        try:
            print('Kopia awaryjna:',backup,flush=True)
            print('Wylaczam autostart robotManager i restartuje do trybu serwisowego.',flush=True)
            remote(r,t,'set -eu\n'+MANAGER+' disable\n[ ! -e '+LINK+' ] && [ ! -L '+LINK+' ]\nsync\n')
            restart(t)
            t=await_boot(m,r,old,b'disabled')
            quiet(r,t)
            maintenance,_=r.c.collect(t,'parter')
            require(maintenance['files']==saved['files'] and maintenance['inventory']==saved['inventory'],'Mapa zmienila sie w trybie serwisowym')
            quiet(r,t)
            stage='.viomi-replay-'+secrets.token_hex(12)
            script='set -eu\n[ ! -e '+LINK+' ] && [ ! -L '+LINK+' ]\n'+replay_script(stage)
            result=r.c.execute(t.command[:-1]+['sh -c '+shlex.quote(script)],payload,16384,90)
            print(result.decode('ascii','replace'),flush=True)
            require(b'REPLAY_OK\n' in result,'Brak potwierdzenia zapisu')
            quiet(r,t)
            restored,_=r.c.collect(t,'parter')
            require(restored['files']==saved['files'] and restored['inventory']==saved['inventory'],'Weryfikacja plikow po zapisie nieudana')
            replayed=True
        finally:
            # Even if the replay failed, try to return to stock startup.
            # No different map has been allowed into this transaction.
            print('Przywracam autostart robotManager.',flush=True)
            deadline=time.monotonic()+120
            while time.monotonic()<deadline:
                try:
                    t=m.ssh_transport(r)
                    prior=boot(r,t)
                    remote(r,t,'set -eu\n'+MANAGER+' enable\n[ -L '+LINK+' ]\nsync\n')
                    restart(t)
                    t=await_boot(m,r,prior,b'enabled')
                    normal=True
                    break
                except (ValueError,RuntimeError,OSError,TimeoutError,subprocess.SubprocessError):
                    time.sleep(5)
            if not normal:
                print('UWAGA: nie potwierdzono powrotu robota. Uzyj polecenia awaryjnego enable/reboot.',flush=True)
        require(normal and replayed,'Test nie zostal zakonczony')
        after,afterfiles=r.c.collect(t,'parter')
        require(after['files']==saved['files'] and after['inventory']==saved['inventory'],'Pliki po normalnym rozruchu roznia sie')
        m.docked()
        out=ROOT/('parter-'+stamp+'-after-replay.zip')
        r.c.save_bundle(out,after,afterfiles)
        print('SUCCESS: ta sama mapa przywrocona i zweryfikowana po normalnym rozruchu.',flush=True)
        print('Nie jest to jeszcze test roznych map ani fizycznej relokalizacji.',flush=True)
        print('ARCHIWUM:',out,flush=True)

if __name__=='__main__':
    main()

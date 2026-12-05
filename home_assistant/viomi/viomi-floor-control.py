#!/usr/bin/env python3
"""Viomi 0017 floor archive and recoverable switch. No automatic cleaning."""
import argparse, fcntl, importlib.util, io, json, os, re
import secrets, shlex, subprocess, tarfile, tempfile, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path('/config/viomi-map-manager/floor-control')
CAP=Path('/config/viomi-map-manager/viomi-native-ssh-capture.py')
ORIGINAL=Path('/config/viomi-map-manager/evidence/parter-20261205T163955846548Z-after-replay.zip')
MARKER='mnt/UDISK/config/memory_map_specail.ini'
PREFIX='mnt/UDISK/log/'
FIXED={'carto_slam.data','resume_data.info','customer_map_list_path.plan'}
SCHEME=re.compile(r'scheme_data\.info[0-9]{1,10}\Z')
HINTS={'mnt/UDISK/config/'+x for x in ('followWall-icp-params.ini','map_builder.lua','sparse_pose_graph.lua')}
DIRS={'mnt/UDISK/log':'present','mnt/UDISK/config':'present','data/log':'missing','data/config':'missing'}
FLOORS=('parter','pietro')
MANAGER='/etc/init.d/robotManager'
LINK='/etc/rc.d/S90robotManager'
GUARD=r'''for l in /etc/rc.d/S*robotManager; do
  [ ! -e "$l" ] && [ ! -L "$l" ] || exit 31
done
for p in /proc/[0-9]*/comm; do
  [ -r "$p" ] || continue
  n=$(cat "$p" 2>/dev/null) || continue
  case "$n" in Monitor|RobotApp|AuxCtrl|everest-server|upgrade|log-server) exit 32;; esac
done
'''


def require(ok,msg):
    if not ok: raise ValueError(msg)


def module(path):
    spec=importlib.util.spec_from_file_location('viomi_cap',path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def safe_name(n):
    return n in FIXED or bool(SCHEME.fullmatch(n))


def file_names(files):
    require(files.get(MARKER)==b'', 'Brak znanego pustego markera; nic nie zmieniono')
    names=set()
    for p,b in files.items():
        if p==MARKER: continue
        require(p.startswith(PREFIX) and safe_name(p[len(PREFIX):]),'Nieznany plik mapy: '+p)
        require(0<len(b)<=8*1024*1024,'Niewlasciwy rozmiar: '+p)
        names.add(p[len(PREFIX):])
    return names


def inventory(manifest,files):
    names=file_names(files); inv=manifest['inventory']
    require(inv['directories']==DIRS and not inv.get('unrepresentable_candidate_counts'),'Inny uklad systemu plikow')
    expected={MARKER,*HINTS,*[PREFIX+n for n in names]}
    require(set(inv['candidates'])==expected and all(v=='regular' for v in inv['candidates'].values()),'Nieznany zestaw plikow lub typ pliku; potrzebna analiza')
    return names


def validate(manifest,files,floor=None):
    names=inventory(manifest,files)
    a=manifest['analysis']; v=a.get('candidate_validation') or {}
    require(manifest['transport']=='authorized-ssh' or manifest['transport']=='local-copy','Nieznane pochodzenie kopii')
    require(floor is None or manifest['floor_label_user_supplied']==floor,'Niezgodna etykieta kondygnacji')
    require(a['structure_status']=='candidate_parsed' and a['selected_candidate_root']=='mnt/UDISK','Dekoder odrzucil mape')
    require(v.get('simulation_eligible') and v.get('scheme_matches_finished_grid') and not v.get('simulation_review_flags'),'Niezgodna mapa i SLAM')
    mid=v.get('map_id');require(type(mid) is int and 0<mid<=0xffffffff,'Nieprawidlowy ID mapy')
    require(names==FIXED|{'scheme_data.info'+str(mid)},'Zestaw plikow inny niz przetestowany na parterze')
    return {'id':mid,'grid':v['finished_grid']['cells_sha256'],'rooms':v['room_count']}


def stamp(): return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')

def syncdir(p):
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)


def atomic_json(path,obj):
    fd,tmp=tempfile.mkstemp(prefix='.journal-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f: json.dump(obj,f,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path);syncdir(path.parent)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def read_saved(r,root,floor):
    p=root/(floor+'.zip'); a,b=r.c.read_bundle(p);validate(a,b,floor)
    require(a['transport']=='authorized-ssh','Kopia nie pochodzi z SSH robota')
    return a,b


def save_floor(r,root,floor,a,b):
    v=validate(a,b,floor)
    require(a['transport']=='authorized-ssh','Kopia nie pochodzi z SSH robota')
    p=root/(floor+'.zip')
    require(not p.exists() and not p.is_symlink(),'Kopia kondygnacji juz istnieje; nie nadpisuje')
    r.c.save_bundle(p,a,b)
    print('ZAPIS:',p,'ID:',v['id'],'pokoje:',v['rooms'],flush=True)


def make_tar(files):
    names=file_names(files); buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w',format=tarfile.USTAR_FORMAT) as z:
        for n in sorted(names):
            b=files[PREFIX+n]; i=tarfile.TarInfo(n);i.size=len(b);i.mode=0o644;z.addfile(i,io.BytesIO(b))
    return buf.getvalue()


def transfer_script(current,target,stage,base='/mnt/UDISK',guard=GUARD,fault_after=None):
    require(all(safe_name(x) for x in current|target),'Nieznana nazwa')
    require(bool(re.fullmatch(r'\.viomi-txn-[a-f0-9]{24}',stage)),'Nieprawidlowy staging')
    require(FIXED<=target and len(target-FIXED)==1,'Niepelny cel')
    # No wildcard deletion. Extra scheme files are moved out of the live log.
    # Stage is outside log but on the same filesystem; remains after interruption.
    q=shlex.quote; lines=['set -eu','umask 077','cd '+q(base),guard,'[ -d log ] && [ ! -L log ]',
        's='+q(stage),'mkdir "$s"','mkdir "$s/in" "$s/old"','tar -xf - -C "$s/in"']
    for n in sorted(current|target):
        lines+=['[ ! -L log/'+n+' ]']
        if n in current: lines+=['[ -f log/'+n+' ]']
        else: lines+=['[ ! -e log/'+n+' ]']
        if n in target: lines+=['[ -f "$s/in/'+n+'" ] && [ ! -L "$s/in/'+n+'" ]','chmod 644 "$s/in/'+n+'"']
    # Write list last. Verify all bytes through a separate SSH capture before boot.
    lines += [guard,'sync']
    order=sorted(target-{'customer_map_list_path.plan'})+['customer_map_list_path.plan']
    actions=[]
    for n in order:
        if n in current: actions+=['cp -p log/'+n+' "$s/old/'+n+'"']
        actions+=['mv -f "$s/in/'+n+'" log/'+n]
    for n in sorted(current-target): actions+=['mv log/'+n+' "$s/old/'+n+'"']
    for i,action in enumerate(actions,1):
        lines.append(action)
        if fault_after==i: lines.append('exit 91')
    lines+=['sync','echo TRANSFER_OK']
    return '\n'.join(lines)+'\n'


def remote(r,t,script,limit=16384,timeout=30):
    return r.c.execute(t.command,script.encode('ascii'),limit,timeout)


def boot(r,t):
    b=remote(r,t,'cat /proc/sys/kernel/random/boot_id\n').decode().strip()
    require(bool(re.fullmatch(r'[0-9a-f-]{36}',b)),'Nieznany boot ID');return b


def enabled(r,t):
    return remote(r,t,'if [ -L '+LINK+' ]; then echo yes; else echo no; fi\n').strip()==b'yes'


def quiet(r,t): remote(r,t,'set -eu\n'+GUARD+'\necho QUIET\n')


def docked(m,after=0,need_map=True,off_dock=False):
    token=os.environ.get('SUPERVISOR_TOKEN') or os.environ.get('HA_TOKEN')
    require(bool(token),'Brak API HA')
    base='http://supervisor/core/api' if os.environ.get('SUPERVISOR_TOKEN') else 'http://homeassistant:8123/api'
    headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
    opener=urllib.request.build_opener(m.NoRedirect())
    require(m.ENTITY=='vacuum.viomi_v8_local','Nieznana encja Viomi')
    template="""{% set e = states.vacuum.viomi_v8_local %}
{{ dict(now=as_timestamp(now()), reported=as_timestamp(e.last_reported,0),
state=e.state, firmware=e.attributes.get('firmware'),
has_map=e.attributes.get('has_map'), charging=e.attributes.get('charging'),
error_code=e.attributes.get('error_code')) | to_json }}"""
    def post(path,data,timeout):
        req=urllib.request.Request(base+path,data=json.dumps(data).encode('utf-8'),
                                   headers=headers,method='POST')
        with opener.open(req,timeout=timeout) as f:
            return f.read(256*1024)
    def read_state():
        return json.loads(post('/template',{'template':template},15))
    before=read_state()
    require(abs(before['now']-time.time())<10,'Roznica zegarow HA/terminala przekracza 10 s')
    # The coordinator may debounce requests. Require an actual new HA report,
    # not last_updated (which is unchanged when all attributes are equal).
    for attempt in range(3):
        post('/services/homeassistant/update_entity',{'entity_id':m.ENTITY},45)
        for wait in range(5):
            d=read_state()
            require(d['firmware']=='3.5.3_0017','Brak potwierdzenia firmware 0017')
            if off_dock:
                require(d['state']=='idle' and d['charging']=='off' and
                        d['error_code'] in (0,2103,2104,2105,2110),
                        'Na pietrze robot musi zakonczyc sprzatanie: idle, bez ladowania i bledu')
            else:
                require(d['state']=='docked','Robot musi pozostawac w bazie')
            if need_map:
                require(d['has_map'] in ('on',True,1),'Brak mapy w HA')
            if (d['reported']>before['reported'] and
                d['reported']>=max(after-2,before['now']-2,d['now']-150) and
                d['reported']<=d['now']+2):
                print('PASS: swiezy raport HA, %s; wiek %.1f s' % (d['state'],d['now']-d['reported']),flush=True)
                return
            time.sleep(2)
    raise RuntimeError('Brak nowego raportu HA: przed=%s, po=%s, teraz=%s' %
                       (before['reported'],d['reported'],d['now']))


def reboot(t):
    try: subprocess.run(t.command,input=b'sync; reboot\n',timeout=30,check=False)
    except subprocess.TimeoutExpired: pass


def wait_boot(m,r,old,want_enabled,after):
    deadline=time.monotonic()+300
    while time.monotonic()<deadline:
        time.sleep(5)
        try:
            t=m.ssh_transport(r)
            if boot(r,t)==old or enabled(r,t)!=want_enabled: continue
            if want_enabled: docked(m,after=after)
            else: quiet(r,t);time.sleep(8);quiet(r,t)
            return t
        except (ValueError,RuntimeError,OSError,TimeoutError,subprocess.SubprocessError): continue
    raise RuntimeError('Brak potwierdzenia rozruchu; dziennik zachowany')


def isolate(m,r,t):
    if not enabled(r,t):
        try:
            quiet(r,t);time.sleep(3);quiet(r,t);return t
        except (ValueError,RuntimeError,TimeoutError,subprocess.SubprocessError):
            # Autostart might have been disabled just before interruption.
            docked(m,need_map=False);old=boot(r,t);reboot(t)
            return wait_boot(m,r,old,False,0)
    docked(m,need_map=False)
    old=boot(r,t)
    remote(r,t,'set -eu\n'+MANAGER+' disable\n[ ! -L '+LINK+' ]\nsync\n')
    print('Restart serwisowy',flush=True);reboot(t)
    return wait_boot(m,r,old,False,0)


def verify_same(a,b):
    require(a['files']==b['files'] and a['inventory']==b['inventory'],'Zawartosc/inwentarz nie zgadza sie z archiwum')


def check_partial(c,live,lb,j):
    names=inventory(live,lb)
    require(names<=set(j['allowed_names']),'Pojawil sie nieznany plik')
    for p,h in c.hashfiles(lb).items():
        require(h==j['source_hashes'].get(p) or h==j['target_hashes'].get(p),
                'Plik nie jest ani wersja z kopii awaryjnej, ani wersja docelowa: '+p)
    return names

def complete(m,r,root,j,target,a,b):
    t=m.ssh_transport(r)
    # If already booted with complete target (e.g. power loss after enable),
    # verify it without rewriting. Otherwise isolate before touching any map.
    if enabled(r,t):
        docked(m,need_map=False)
        live,lb=r.c.collect(t,target)
        if live['files']==a['files'] and live['inventory']==a['inventory']:
            docked(m); print('Cel juz zapisany i uruchomiony',flush=True);return
        check_partial(r.c,live,lb,j)
    t=isolate(m,r,t);quiet(r,t)
    live,lb=r.c.collect(t,target); current=check_partial(r.c,live,lb,j); names=inventory(a,b)
    require(names<=set(j['allowed_names']),'Nieznana mapa docelowa')
    if live['files']!=a['files'] or live['inventory']!=a['inventory']:
        stage='.viomi-txn-'+secrets.token_hex(12)
        j['stages'].append(stage);atomic_json(root/'pending.json',j)
        script=transfer_script(current,names,stage)
        out=r.c.execute(t.command[:-1]+['sh -c '+shlex.quote(script)],make_tar(b),16384,90)
        require(out.strip().endswith(b'TRANSFER_OK'),'Brak potwierdzenia zapisu')
    quiet(r,t); checked,_=r.c.collect(t,target);verify_same(checked,a)
    j['phase']='verified_before_boot';atomic_json(root/'pending.json',j)
    old=boot(r,t);at=time.time()
    remote(r,t,'set -eu\n'+MANAGER+' enable\n[ -L '+LINK+' ]\nsync\n')
    reboot(t);t=wait_boot(m,r,old,True,at)
    checked,_=r.c.collect(t,target);verify_same(checked,a);docked(m,after=at)


def run_switch(m,r,root,floor,recover=False,emergency=False):
    jp=root/'pending.json';a,b=read_saved(r,root,floor)
    if recover:
        require(jp.is_file(),'Nie ma przerwanej operacji')
        j=json.loads(jp.read_text());require(j['format']==1 and floor in j['floors'],'Nieznany dziennik lub kondygnacja')
        require(bool(re.fullmatch(r'rollback-[0-9]{8}T[0-9]{12}Z\.zip',j['backup'])),'Nieznana kopia awaryjna')
        old,ob=r.c.read_bundle(root/j['backup']);inventory(old,ob)
        require(r.c.hashfiles(ob)==j['source_hashes'],'Kopia awaryjna zmienila sie od poczatku operacji')
        # Rollback to exact pre-switch archive rather than an older floor snapshot.
        if floor==j['previous_floor']:
            a,b=old,ob;validate(a,b,floor)
        else:
            require(r.c.hashfiles(b)==j['target_hashes'],'Kopia celu zmienila sie od poczatku operacji')
        j['requested_floor']=floor;atomic_json(jp,j)
    else:
        require(not jp.exists(),'Jest przerwana operacja; uzyj recover')
        t=m.ssh_transport(r);require(enabled(r,t),'Robot jest w trybie serwisowym; potrzebna diagnostyka')
        docked(m,need_map=False);live,lb=r.c.collect(t,floor)
        names=inventory(live,lb);v=live['analysis'].get('candidate_validation') or {}
        previous=None
        # Identify current map by both ID and grid, not the physical label.
        for f in FLOORS:
            if not (root/(f+'.zip')).exists():continue
            sa,sb=read_saved(r,root,f); sv=validate(sa,sb,f)
            if v.get('map_id')==sv['id'] and (v.get('finished_grid') or {}).get('cells_sha256')==sv['grid']:
                previous=f
        require(previous is not None or (emergency and floor=='parter'),'Obecna mapa nie pasuje do zarejestrowanych kopii; nic nie zmieniono')
        if previous==floor and not emergency:
            verify_same(live,a);print('Mapa tej kondygnacji juz aktywna; bez zmian');return
        if previous is not None:
            before=live
            live,lb=r.c.collect(t,previous);validate(live,lb,previous);verify_same(live,before)
        # Emergency recovery retains the unknown/blank source for analysis, but
        # does not offer booting an unvalidated or partially reset map as rollback.
        names=inventory(live,lb)
        require(live['files']==r.c.hashfiles(lb),'Nieprawidlowa kopia z robota')
        if emergency and previous==floor: previous=None
        bp='rollback-'+stamp()+'.zip';r.c.save_bundle(root/bp,live,lb)
        j={'format':1,'phase':'prepared','floors':([previous,floor] if previous is not None else [floor]),'previous_floor':previous,'target_floor':floor,
           'requested_floor':floor,'backup':bp,'allowed_names':sorted(names|file_names(b)),
           'source_hashes':r.c.hashfiles(lb),'target_hashes':r.c.hashfiles(b),'stages':[]}
        atomic_json(jp,j)
    complete(m,r,root,j,floor,a,b)
    # Record success before clearing pending; interrupted cleanup is idempotent.
    j['phase']='complete';j['active_floor']=floor;atomic_json(root/'last-switch.json',j)
    jp.unlink();syncdir(root)
    print('SUCCESS: pliki mapy zgodne po rozruchu; sprawdz fizyczna lokalizacje przed sprzataniem.',flush=True)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('prepare','save-pietro','status','switch','recover','restore-parter'))
    p.add_argument('--floor',choices=FLOORS);p.add_argument('--physical-floor',choices=FLOORS)
    args=p.parse_args()
    require(not ROOT.is_symlink(),'Nieprawidlowy katalog');ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    ROOT.chmod(0o700)
    with (ROOT/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        m=module(CAP)
        with tempfile.TemporaryDirectory() as d:
            r=m.load_modules(Path(d))
            if args.action=='status':
                for f in FLOORS:
                    if (ROOT/(f+'.zip')).exists():
                        a,b=read_saved(r,ROOT,f);print(f,validate(a,b,f))
                    else:print(f,'brak kopii')
                print('Dziennik przerwanej operacji:',(ROOT/'pending.json').exists());return
            if args.action in ('switch','recover','restore-parter'):
                floor='parter' if args.action=='restore-parter' else args.floor
                require(floor and args.physical_floor==floor,'Potwierdz fizyczna kondygnacje --physical-floor')
                run_switch(m,r,ROOT,floor,args.action=='recover',args.action=='restore-parter');return
            require(not (ROOT/'pending.json').exists(),'Najpierw odzyskaj przerwana operacje')
            floor='parter' if args.action=='prepare' else 'pietro'
            require(args.physical_floor==floor,'Potwierdz fizyczna kondygnacje --physical-floor '+floor)
            # Read-only upstairs capture, with the physical floor confirmed by operator.
            # Never weaken the docked guard for switch/restore/recover here.
            off_dock=floor=='pietro'
            docked(m,off_dock=off_dock);t=m.ssh_transport(r)
            if off_dock:
                require(enabled(r,t),'Robot jest w trybie serwisowym')
                time.sleep(8)
                docked(m,off_dock=True)
            a,b=r.c.collect(t,floor);docked(m,off_dock=off_dock)
            v=validate(a,b,floor)
            if floor=='parter':
                old,ob=r.c.read_bundle(ORIGINAL);validate(old,ob,'parter');verify_same(a,old)
            else:
                old,ob=read_saved(r,ROOT,'parter');ov=validate(old,ob,'parter')
                require(v['id']!=ov['id'] and v['grid']!=ov['grid'],'To nie jest odrebna mapa pietra')
            save_floor(r,ROOT,floor,a,b)
            print('SUCCESS: zarchiwizowano; nie zmieniono robota.',flush=True)

if __name__=='__main__':
    try:main()
    except (ValueError,RuntimeError,OSError,TimeoutError,subprocess.SubprocessError) as e:
        raise SystemExit('ERROR: '+str(e)+'; jesli operacja przerwana, NIE wlaczaj recznie robotManager przed odzyskaniem.') from None

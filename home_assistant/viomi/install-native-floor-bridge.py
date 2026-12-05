#!/usr/bin/env python3
"""Install a local HA-to-Viomi floor bridge. All device writes require explicit UI action."""
import argparse, fcntl, importlib.util, json, os, re, secrets, shlex
import shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path
from datetime import datetime, timezone

BASE=Path('/config/viomi-map-manager')
ROOT=BASE/'floor-control'
SELF=BASE/'floor-bridge.py'
CONTROL=BASE/'floor-bridge-control.py'
CAP=BASE/'viomi-native-ssh-capture.py'
HOSTS=Path('/config/.viomi-ssh/known_hosts')
CARD=Path('/config/www/viomi/viomi-room-map.js')
RESOURCE='/local/viomi/viomi-room-map.js'
REQ='input_text.viomi_floor_request'
STAT='input_text.viomi_floor_status'
URL='http://supervisor/core/api'
CONTROL_URL='https://raw.githubusercontent.com/petec999/home-iot-telemetry/8e196a5440bbdd20d903e12f1e6fc264166ce739/home_assistant/viomi/viomi-floor-control.py'
CAP_URL='https://raw.githubusercontent.com/petec999/home-iot-telemetry/f96b53f22972b30f2975e1a38722c4bf61fd5bdb/home_assistant/viomi/viomi-native-ssh-capture.py'
HELPER='https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py'
MARK='// VIOMI_NATIVE_FLOOR_BRIDGE_V1'
HOOK="bash -lc 'python3 /config/viomi-map-manager/floor-bridge.py --launch'"
UI="\n// VIOMI_NATIVE_FLOOR_BRIDGE_V1\n(()=>{\nconst p=ViomiRoomMap.prototype,baseRender=p.renderRooms,baseMaps=p.renderRobotMaps,baseInit=p.initProfiles;\nconst REQ=\"input_text.viomi_floor_request\",STATUS=\"input_text.viomi_floor_status\";\nconst titles={parter:\"Parter\",pietro:\"Piętro\"};\nfunction legacy(c){return c.cfg?.entity===\"vacuum.viomi_v8_local\";}\nfunction status(c){\n  try{const x=JSON.parse(c._hass?.states?.[STATUS]?.state||\"{}\");\n    return x&&x.v===1&&Number.isFinite(x.t)?x:null;\n  }catch(e){return null;}\n}\nfunction healthy(s,now=Date.now()/1000){return !!s&&s.t<=now+10&&now-s.t<75;}\nfunction eligible(s,floor,v,now=Date.now()/1000){\n  if(!healthy(s,now)||s.b||s.p||!s[floor===\"parter\"?\"g\":\"u\"])return false;\n  const a=v?.attributes||{},b=a.battery_level;\n  return typeof b===\"number\"&&b>=30&&(floor===\"parter\"?v.state===\"docked\":v.state===\"idle\"&&a.charging===\"off\")&&\n      (s.a===floor||!!s.a||floor===\"parter\"&&s.c===2);\n}\nasync function request(c,op,floor){\n  if(c._nativeSending)return;\n  c._nativeSending=true;c._nativeAckUntil=Date.now()+15000;c.mapReview=true;c.renderRooms();\n  try{\n    const id=Date.now().toString(36)+Math.random().toString(36).slice(2,10);\n    await c._hass.callService(\"input_text\",\"set_value\",{entity_id:REQ,value:JSON.stringify({op,f:floor||\"\",id,t:Math.floor(Date.now()/1000)})});\n    c._nativeRequestId=id;\n  }catch(e){c._nativeAckUntil=0;c._nativeError=\"Nie zlecono operacji: \"+(e?.message||\"sprawdź HA\");}\n  finally{c._nativeSending=false;c.renderRooms();}\n}\np.initProfiles=function(){\n  baseInit.call(this);\n  if(!legacy(this))return;\n  const b=document.createElement(\"button\");b.type=\"button\";b.textContent=\"Zapisz bieżącą mapę jako piętro\";\n  b.hidden=true;this.refreshMapsBtn.parentElement.append(b);this._nativeSave=b;\n  const title=this.switchGround.closest(\".profile\")?.querySelector(\"strong\");\n  if(title)title.textContent=\"Mapy kondygnacji · kopie w HA (SSH)\";\n  this.switchGround.onclick=()=>this._nativeChoose(\"parter\");\n  this.switchUpper.onclick=()=>this._nativeChoose(\"pietro\");\n  this.refreshMapsBtn.onclick=()=>request(this,\"refresh\",\"\");\n  this.confirmMapBtn.onclick=()=>{\n    const s=status(this);\n    if(!healthy(s)||s.b||s.p||!s.a||!this.loaded)return;\n    if(window.confirm(\"Czy widoczna mapa i fizyczne położenie odkurzacza odpowiadają kondygnacji \"+titles[s.a]+\"?\"))request(this,\"confirm\",s.a);\n  };\n  b.onclick=()=>{\n    const s=status(this);\n    if(!healthy(s)||s.b||s.p||s.c!==1||s.u||!this.loaded)return;\n    if(window.confirm(\"Czy aktualny obraz na pewno przedstawia piętro? Zapiszemy osobną natywną kopię z robota. Nie zmienimy mapy parteru.\"))request(this,\"save\",\"pietro\");\n  };\n};\np._nativeChoose=function(floor){\n  const s=status(this);\n  if(!eligible(s,floor,this.vac)||this._nativeSending)return;\n  let msg=\"Robot fizycznie znajduje się na kondygnacji \"+titles[floor]+\"? Załadować jej mapę? Sprzątanie nie zostanie uruchomione.\";\n  if(!s.a)msg+=\" Bieżąca mapa jest nierozpoznana. Przed przywróceniem parteru zachowamy jej kopię dowodową, ale nie ma potwierdzenia, że piętro da się z niej przywrócić. Kontynuować?\";\n  if(!window.confirm(msg))return;\n  this.selected?.clear();this.zone=null;this.drag=null;this.savedZoneId=null;this.moveId=null;this.editMode=false;\n  request(this,s.a?\"switch\":\"restore\",floor);\n};\np.renderRooms=function(){\n  if(legacy(this)){\n    const s=status(this);\n    if(s&&s.k&&s.k===this._nativeRequestId)this._nativeAckUntil=0;\n    this.mapReview=!healthy(s)||!!s?.b||!!s?.p||!s?.a||s?.r!==0||!!this._nativeSending||Date.now()<(this._nativeAckUntil||0);\n    if(s?.a&&s.r===0&&!this.mapReview&&this.floor!==s.a){this.floor=s.a;this.refreshProfileContext(false);this.editorKey=\"\";}\n  }\n  return baseRender.call(this);\n};\np.renderRobotMaps=function(){\n  if(!legacy(this))return baseMaps.call(this);\n  if(!this.switchGround||!this._nativeSave)return;\n  const s=status(this),ok=healthy(s),v=this.vac,at=v?.attributes||{};\n  const waiting=!!this._nativeSending||Date.now()<(this._nativeAckUntil||0);\n  for(const [f,b,k] of [[\"parter\",this.switchGround,\"g\"],[\"pietro\",this.switchUpper,\"u\"]]){\n    b.textContent=titles[f]+(s?.[k]?(s.a===f?\" · w robocie\":\" · zapisana\"):\" · brak kopii\");\n    b.setAttribute(\"aria-pressed\",String(s?.a===f));\n    b.disabled=waiting||!eligible(s,f,v);\n  }\n  this.refreshMapsBtn.textContent=\"Sprawdź i zapisz stan mapy\";\n  this.refreshMapsBtn.disabled=!ok||!!s.b||!!s.p||waiting||![\"docked\",\"idle\"].includes(v?.state);\n  this.mapList.textContent=!ok?\"Obsługa SSH niedostępna lub uruchamiana.\":(s.i?\"ID mapy w robocie: \"+s.i+\" · \":\"\")+ \"Parter: \"+(s.g?\"kopia OK\":\"brak\")+\" · Piętro: \"+(s.u?\"kopia OK\":\"brak\");\n  this._nativeSave.hidden=!ok||s.c!==1||!!s.u||!!s.p;\n  this._nativeSave.disabled=waiting||!!s?.b||!this.loaded||![\"docked\",\"idle\"].includes(v?.state);\n  this.confirmMapBtn.hidden=!ok||!s.a||s.r!==1||!!s.p;\n  this.confirmMapBtn.disabled=waiting||!!s?.b||!this.loaded||![\"docked\",\"idle\"].includes(v?.state);\n  this.recoverMapBtn.hidden=true;\n  this.bindFloorBtn.disabled=true;\n  this.mapNoticeEl.textContent=this._nativeError||(waiting?\"Przyjmowanie zlecenia…\":!ok?\"Brak aktywnego mostka SSH. Nie uruchamiaj sprzątania z niesprawdzoną mapą.\":s.p?\"Przerwana transakcja. Nie uruchamiaj robota; odzyskanie przez Floor Control.\":s.b?\"Operacja SSH w toku – nie uruchamiaj robota.\":s.m||\"\");\n  if(ok&&!s.b&&!s.p&&typeof at.battery_level===\"number\"&&at.battery_level<30)\n    this.mapNoticeEl.textContent+=\" · Ładowanie: \"+at.battery_level+\"%; zmiana mapy od 30%.\";\n  if(ok&&!s.b&&!s.p&&s.u&&v?.state===\"docked\")\n    this.mapNoticeEl.textContent+=\" · Aby wgrać piętro, najpierw przenieś robota na piętro.\";\n};\n})();\n"

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def token():
    t=os.environ.get('SUPERVISOR_TOKEN')
    require(bool(t),'Brak SUPERVISOR_TOKEN; uruchom w terminalu HA')
    return t

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def request(url,body=None,raw=False):
    req=urllib.request.Request(url,data=None if body is None else json.dumps(body).encode(),
        headers={'Authorization':'Bearer '+token(),'Content-Type':'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=45) as f:
            b=f.read(8*1024*1024)
        return b.decode().strip() if raw else json.loads(b)
    except urllib.error.HTTPError as e:
        raise RuntimeError('API HTTP '+str(e.code)) from None

def api(path,body=None,raw=False):return request(URL+path,body,raw)

def atomic(path,data,mode=0o600):
    require(not path.is_symlink(),'Nieprawidlowa sciezka: '+str(path))
    fd,tmp=tempfile.mkstemp(prefix='.viomi-bridge-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,mode);os.replace(tmp,path)
        fd2=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd2)
        finally:os.close(fd2)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def module(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def fetch(url):
    with urllib.request.urlopen(url,timeout=35) as f:b=f.read(256*1024)
    compile(b,url,'exec')
    return b

def set_text(e,value):
    require(len(value)<=255,'Za dlugi stan mostka')
    api('/services/input_text/set_value',{'entity_id':e,'value':value})

def get_text(e):return api('/states/'+e)['state']

def state():
    t="""{% set v=states.vacuum.viomi_v8_local %}{{dict(state=v.state,battery=v.attributes.get('battery_level'),charging=v.attributes.get('charging'),reported=as_timestamp(v.last_reported,0),now=as_timestamp(now()),firmware=v.attributes.get('firmware'))|to_json}}"""
    return json.loads(api('/template',{'template':t},raw=True))

def parse_request(raw,now,old):
    try:x=json.loads(raw)
    except (ValueError,TypeError):return None
    if not isinstance(x,dict) or set(x)!={'op','f','id','t'}:return None
    if not isinstance(x['id'],str) or not re.fullmatch('[a-z0-9]{8,40}',x['id']) or x['id']==old:return None
    if type(x['t']) is not int or not now-35<=x['t']<=now+10:return None
    if x['op']=='refresh' and x['f']=='':return x
    if x['op']=='save' and x['f']=='pietro':return x
    if x['op']=='restore' and x['f']=='parter':return x
    if x['op'] in ('switch','confirm') and x['f'] in ('parter','pietro'):return x
    return None

def pack(s):
    out=dict(s);out['v']=1;out['t']=int(time.time())
    out['m']=str(out.get('m',''))[:100]
    raw=json.dumps(out,ensure_ascii=False,separators=(',',':'))
    while len(raw)>255 and out['m']:
        out['m']=out['m'][:-10];raw=json.dumps(out,ensure_ascii=False,separators=(',',':'))
    require(len(raw)<=255,'Status za dlugi')
    return raw

def patch_card(old):
    if MARK in old:
        require(old.endswith(UI),'Inna wersja mostka na karcie; nie nadpisuje')
        return old
    require(all(x in old for x in ('class ViomiRoomMap extends HTMLElement','renderRobotMaps(){','this.switchGround','this.confirmMapBtn','this.refreshProfileContext')),
            'Nieznana karta Viomi')
    return old+'\n'+UI

def wall_guard():
    for path in Path('/config/.storage').glob('xiaomi_viomi.temporary_walls.*'):
        x=json.loads(path.read_text())
        require(isinstance(x.get('data'),dict) and 'tx' in x['data'],'Nieznany dziennik blokad')
        require(x['data']['tx'] is None,'Trwa transakcja wirtualnych scian')

def pin_hosts(m,r):
    # Reuse an already trusted host key, never disable host verification.
    if not HOSTS.exists():
        entries=[]
        for path in dict.fromkeys((Path.home()/'.ssh/known_hosts',Path('/root/.ssh/known_hosts'),Path('/data/.ssh/known_hosts'))):
            if path.is_file():
                q=subprocess.run(['ssh-keygen','-F',m.HOST,'-f',str(path)],capture_output=True,text=True)
                entries.extend(l for l in q.stdout.splitlines() if l.strip() and not l.startswith('#'))
        require(bool(entries),'Brak zaufanego klucza hosta Viomi w known_hosts')
        atomic(HOSTS,('\n'.join(dict.fromkeys(entries))+'\n').encode())
    require(HOSTS.is_file() and not HOSTS.is_symlink(),'Nieprawidlowy known_hosts')

def transport(m,r):
    require(m.KEY.is_file() and not m.KEY.is_symlink() and m.KEY.stat().st_mode&0o077==0,'Nieprawidlowy klucz SSH')
    require(HOSTS.is_file() and not HOSTS.is_symlink(),'Brak known_hosts')
    cmd=['ssh','-F','/dev/null','-T','-i',str(m.KEY),'-o','IdentitiesOnly=yes',
         '-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(HOSTS),
         '-o','GlobalKnownHostsFile=/dev/null','-o','ConnectTimeout=8',
         '-o','HostKeyAlgorithms=+ssh-rsa','-o','PubkeyAcceptedAlgorithms=+ssh-rsa',
         '-o','MACs=+hmac-sha1','root@'+m.HOST,'sh -s']
    result=r.c.execute(cmd,b'set -eu\nid -u\ncat /sys/class/net/wlan0/address\n',1024,20)
    require(result.decode('ascii').splitlines()==['0',m.MAC],'Niezgodna tozsamosc robota')
    return r.c.Transport(cmd,timeout=90,kind='authorized-ssh')

class Bridge:
    def __init__(self,fc,m,r):
        self.fc,self.m,self.r=fc,m,r
        self.original_guard=fc.docked
        self.current=None
        self.candidate=None
        self.last_capture=None
        self.target=None
        self.s={'g':0,'u':0,'a':'','i':0,'c':0,'b':0,'p':0,'r':1,'k':'','m':'Sprawdzam kopie.'}
        m.ssh_transport=lambda _:transport(m,r)
    def archives(self):
        for floor,k in [('parter','g'),('pietro','u')]:
            self.s[k]=0
            if (ROOT/(floor+'.zip')).exists():
                a,b=self.fc.read_saved(self.r,ROOT,floor)
                self.s[k]=self.fc.validate(a,b,floor)['id']
        self.s['p']=int((ROOT/'pending.json').exists())
    def publish(self,message=None):
        if message is not None:self.s['m']=message
        self.s['p']=int((ROOT/'pending.json').exists())
        set_text(STAT,pack(self.s))
    def stationary(self,need_map=False):
        a=state()
        require(a['state'] in ('docked','idle'),'Robot musi stac w bazie lub idle')
        self.original_guard(self.m,need_map=need_map,off_dock=a['state']=='idle')
        return state()
    def capture(self):
        self.stationary()
        a,b=self.r.c.collect(self.m.ssh_transport(self.r),'pietro')
        self.stationary()
        # The evidence label is only a candidate, not an assignment.
        if self.last_capture!=a['files']:
            evidence=BASE/'evidence';evidence.mkdir(mode=0o700,exist_ok=True)
            out=evidence/('candidate-'+self.fc.stamp()+'-native.zip')
            self.r.c.save_bundle(out,a,b)
            self.fc.verify_same(self.r.c.read_bundle(out)[0],a)
            self.last_capture=a['files']
            print('Kopia kandydacka (nie przypisana):',out,flush=True)
        self.current=(a,b);self.candidate=None
        self.s.update(a='',i=0,c=0,r=1)
        v=a['analysis'].get('candidate_validation') or {}
        self.s['i']=v.get('map_id') or 0
        try:v=self.fc.validate(a,b)
        except (ValueError,RuntimeError):
            try:self.fc.inventory(a,b);self.s['c']=2
            except (ValueError,RuntimeError):pass
            self.s['m']='Niepelna mapa; zapisano dowody. Brak potwierdzonej mapy pietra.'
            return
        for floor,k in [('parter','g'),('pietro','u')]:
            if self.s[k]:
                sa,sb=self.fc.read_saved(self.r,ROOT,floor)
                sv=self.fc.validate(sa,sb,floor)
                if v['id']==sv['id'] and v['grid']==sv['grid']:
                    self.s['a']=floor
                    self.s['m']='Mapa rozpoznana; potwierdz obraz i polozenie przed sprzataniem.'
                    return
        if self.s['g'] and not self.s['u'] and v['id']!=self.s['g']:
            ga,gb=self.fc.read_saved(self.r,ROOT,'parter')
            if v['grid']!=self.fc.validate(ga,gb,'parter')['grid']:
                self.candidate=(v,a['files'])
                self.s['c']=1
                self.s['m']='Odrębna mapa; zapisz jako pietro tylko po sprawdzeniu obrazu.'
                return
        self.s['c']=2
        self.s['m']='Mapa nierozpoznana. Kopia dowodowa zachowana; potrzebna weryfikacja.'
    def guard(self,m,after=0,need_map=True,off_dock=False):
        self.original_guard(m,after=after,need_map=need_map,off_dock=self.target=='pietro')
        a=state()
        require(type(a['battery']) in (int,float) and a['battery']>=30,'Bateria ponizej 30%; nie zmieniam mapy')
        require(a['firmware']=='3.5.3_0017','Inny firmware')
        if self.target=='parter':require(a['state']=='docked','Parter: robot musi byc w bazie')
        else:require(a['state']=='idle' and a['charging']=='off','Pietro: robot musi stac poza baza')
    def job(self,x):
        self.archives()
        require(not self.s['p'],'Przerwana operacja: odzyskaj przez Floor Control')
        with (ROOT/'lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            op,f=x['op'],x['f']
            if op=='refresh':
                self.capture();return
            if op=='save':
                require(self.candidate is not None and not self.s['u'],'Brak osobnej mapy pietra do zapisania')
                expect=self.candidate
                self.capture()
                require(self.candidate==expect,'Mapa zmienila sie; sprawdz jeszcze raz')
                a,b=self.current
                self.fc.save_floor(self.r,ROOT,'pietro',a,b)
                self.archives();self.capture();return
            if op=='confirm':
                prev=self.s['a'];require(prev==f,'Kondygnacja nie jest rozpoznana')
                self.capture()
                require(self.s['a']==f,'Mapa zmienila sie')
                self.s['r']=0;self.s['m']='Mapa '+f+' potwierdzona.'
                return
            require(op in ('switch','restore'),'Nieznana operacja')
            require(self.s['g' if f=='parter' else 'u'],'Brak kopii kondygnacji')
            self.target=f
            try:
                self.guard(self.m,need_map=False)
                wall_guard()
                self.capture()
                self.guard(self.m,need_map=False)
                if self.s['a']==f:
                    self.s['m']='Wlasciwa mapa jest juz w robocie. Potwierdz obraz.'
                    return
                emergency=op=='restore' and f=='parter' and not self.s['a'] and self.s['c']==2
                require(bool(self.s['a']) or emergency,'Najpierw zapisz/zweryfikuj biezaca mape; nie nadpisuje nierozpoznanej')
                self.fc.docked=self.guard
                self.fc.run_switch(self.m,self.r,ROOT,f,emergency=emergency)
                self.archives();self.capture()
                require(self.s['a']==f,'Niepotwierdzona mapa po przelaczeniu')
            finally:
                self.fc.docked=self.original_guard;self.target=None
    def loop(self):
        self.archives()
        self.publish('Mostek aktywny; odczyt mapy.')
        # Never replay restored requests after a restart.
        try:
            old=json.loads(get_text(REQ));last=old.get('id','') if isinstance(old,dict) else ''
        except (ValueError,RuntimeError):last=''
        try:
            if not self.s['p']:
                self.s['b']=1;self.publish('Odczyt mapy po SSH...')
                self.job({'op':'refresh','f':''})
        except Exception as e:
            self.s['m']=str(e)[:100];print('Odczyt:',str(e),flush=True)
        finally:
            self.s['b']=0
            try:self.publish()
            except Exception:pass
        heartbeat=0
        while True:
            try:
                now=time.time()
                raw=get_text(REQ);x=parse_request(raw,now,last)
                if x:
                    last=x['id'];self.s['k']=last;self.s['b']=1
                    self.publish('Operacja '+x['op']+'; nie uruchamiaj robota.')
                    try:self.job(x)
                    except Exception as e:
                        self.s['r']=1;self.s['m']=str(e)[:100];print('Operacja:',str(e),flush=True)
                    finally:
                        self.s['b']=0;self.publish();heartbeat=now
                elif now-heartbeat>=15:
                    self.publish();heartbeat=now
            except Exception as e:
                print('HA API:',type(e).__name__,flush=True)
                time.sleep(8)
            time.sleep(3)

def launch():
    token();require(SELF.is_file(),'Nie zainstalowano mostka')
    f=(BASE/'bridge.log').open('ab')
    subprocess.Popen([sys.executable,str(SELF),'--worker'],stdin=subprocess.DEVNULL,
                     stdout=f,stderr=f,start_new_session=True,close_fds=True)
    f.close()

def worker():
    token()
    with (BASE/'bridge.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        # The add-on may start before Core. Do not lose the bridge on that race.
        while True:
            try:
                get_text(REQ);get_text(STAT)
                fc=module(CONTROL,'fc');m=module(CAP,'cap')
                with tempfile.TemporaryDirectory() as d:
                    r=m.load_modules(Path(d));Bridge(fc,m,r).loop()
            except Exception as e:
                print('Mostek: ponawiam po bledzie',type(e).__name__,flush=True)
                time.sleep(15)

def selftest():
    n=12345678;x={'op':'switch','f':'parter','id':'abcdef123456','t':n}
    assert parse_request(json.dumps(x),n,'')==x
    assert parse_request(json.dumps(x),n,x['id']) is None
    assert parse_request(json.dumps(x),n+100,'') is None
    assert parse_request(json.dumps({**x,'f':'../etc'}),n,'') is None
    assert parse_request(json.dumps({**x,'op':'reboot'}),n,'') is None
    assert parse_request(json.dumps({**x,'op':'restore','f':'parter'}),n,'')
    assert parse_request(json.dumps({**x,'op':'restore','f':'pietro'}),n,'') is None
    assert parse_request(json.dumps({**x,'extra':1}),n,'') is None
    assert parse_request(json.dumps({**x,'op':'save','f':'pietro'}),n,'')
    s={'g':4294967295,'u':4294967295,'a':'pietro','i':4294967295,'c':1,'b':1,'p':1,'r':1,'k':'a'*25,'m':'ż'*200}
    assert len(pack(s))<=255 and json.loads(pack(s))['g']==s['g']
    print('PASS: request allowlist, freshness, duplicate rejection, status size',flush=True)

def install():
    selftest();token()
    require(BASE.is_dir() and ROOT.is_dir(),'Brak Floor Control')
    require(not (ROOT/'pending.json').exists(),'Najpierw odzyskaj przerwana operacje')
    require((ROOT/'parter.zip').is_file(),'Brak kopii parteru')
    require(CARD.is_file() and not CARD.is_symlink(),'Brak karty Viomi')
    old=CARD.read_text(encoding='utf-8');new=patch_card(old)
    if shutil.which('node'):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'card.js';p.write_text(new,encoding='utf-8');subprocess.run(['node','--check',str(p)],check=True)
    control=fetch(CONTROL_URL);cap=fetch(CAP_URL)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d);(p/'control.py').write_bytes(control);(p/'capture.py').write_bytes(cap)
        fc=module(p/'control.py','fc');m=module(p/'capture.py','cap')
        with tempfile.TemporaryDirectory() as q:
            r=m.load_modules(Path(q));a,b=fc.read_saved(r,ROOT,'parter');print('PASS: archiwum parteru',fc.validate(a,b,'parter')['id'])
            pin_hosts(m,r);transport(m,r);print('PASS: SSH i tozsamosc robota')
    helper_source=fetch(HELPER).decode('utf-8')
    # The pinned shared helper uses "name" for the command argument.
    # HA input_text/create also requires a payload field named "name".
    signature='    def call(self, name, **kwargs):'
    require(helper_source.count(signature)==1,'Nieoczekiwana sygnatura klienta WebSocket')
    helper_source=helper_source.replace(signature,'    def call(self, name, /, **kwargs):',1)
    scope={'__name__':'helper'};exec(compile(helper_source,HELPER,'exec'),scope)
    # Test the actual downloaded client without opening a network connection.
    client=scope['WS']
    from types import SimpleNamespace
    sent=[]
    fake=SimpleNamespace(seq=0,send=sent.append,
        recv=lambda:{'type':'result','id':1,'success':True,'result':{'id':'test'}})
    result=client.call(fake,'input_text/create',name='Test',min=0,max=255,mode='text')
    require(result=={'id':'test'} and sent==[{'type':'input_text/create','id':1,
            'name':'Test','min':0,'max':255,'mode':'text'}],
            'Test pola name klienta WebSocket nie przeszedl')
    print('PASS: WebSocket input_text/create z polem name',flush=True)
    ws=client('supervisor',80,'/core/websocket')
    try:
        require(ws.recv().get('type')=='auth_required','Blad WebSocket')
        ws.send({'type':'auth','access_token':token()})
        require(ws.recv().get('type')=='auth_ok','Blad autoryzacji')
        entries=ws.call('input_text/list')
        for entity,name in [(REQ,'Viomi Floor Request'),(STAT,'Viomi Floor Status')]:
            i=entity.split('.')[1]
            hits=[e for e in entries if e.get('id')==i]
            require(len(hits)<=1,'Kolizja helpera')
            if hits:
                require(hits[0].get('name')==name and hits[0].get('max')==255,'Inny helper '+i)
            else:
                r=ws.call('input_text/create',name=name,min=0,max=255,mode='text')
                require(r.get('id')==i,'Inny identyfikator helpera')
        res=[x for x in ws.call('lovelace/resources') if x.get('url','').split('?')[0]==RESOURCE]
        require(len(res)==1,'Brak zasobu karty Viomi')
        res=res[0]
        backup=BASE/('bridge-backup-'+str(time.time_ns()));backup.mkdir(mode=0o700)
        atomic(backup/'viomi-room-map.js',old.encode())
        atomic(backup/'resource.json',json.dumps(res,ensure_ascii=False).encode())
        atomic(CONTROL,control);atomic(CAP,cap)
        atomic(SELF,Path(__file__).read_bytes())
        # Keep every existing add-on option; append only our launch command.
        persistent=False
        try:
            info=request('http://supervisor/addons/self/info')['data']
            require(info.get('slug')=='a0d7b954_ssh','Inny dodatek terminala')
            options=info['options'];cmds=options.get('init_commands')
            require(isinstance(cmds,list) and all(isinstance(c,str) for c in cmds),'Brak init_commands')
            if HOOK not in cmds:
                changed={**options,'init_commands':cmds+[HOOK]}
                v=request('http://supervisor/addons/self/options',{'options':changed})
                require(v.get('result')=='ok','Opcje dodatku niepotwierdzone')
            actual=request('http://supervisor/addons/self/info')['data']['options']['init_commands']
            persistent=HOOK in actual
        except Exception as e:
            print('NOTICE: nie potwierdzono autostartu dodatku:',type(e).__name__,flush=True)
        print('Autostart dodatku:',persistent,flush=True)
        for _ in range(10):
            try:get_text(REQ);get_text(STAT);break
            except Exception:time.sleep(1)
        else:raise RuntimeError('Helpery niedostepne')
        launched=int(time.time());launch()
        for _ in range(25):
            try:
                report=json.loads(get_text(STAT))
                if report.get('v')==1 and report.get('g') and report.get('t',0)>=launched-1:break
            except Exception:pass
            time.sleep(1)
        else:raise RuntimeError('Brak potwierdzenia mostka; karta niezmieniona. Log: '+str(BASE/'bridge.log'))
        print('PASS: mostek odpowiada przez HA',flush=True)
        import hashlib
        version=RESOURCE+'?v=native-floors-'+hashlib.sha256(new.encode()).hexdigest()[:10]
        require(CARD.read_text(encoding='utf-8')==old,'Karta zmieniona rownoczesnie')
        try:
            if new!=old:atomic(CARD,new.encode(),CARD.stat().st_mode&0o777)
            ws.call('lovelace/resources/update',resource_id=res['id'],res_type='module',url=version)
            require(any(x.get('id')==res['id'] and x.get('url')==version for x in ws.call('lovelace/resources')),'Nie potwierdzono zasobu JS')
        except Exception:
            if CARD.read_text(encoding='utf-8')==new:atomic(CARD,old.encode(),CARD.stat().st_mode&0o777)
            try:ws.call('lovelace/resources/update',resource_id=res['id'],res_type='module',url=res['url'])
            except Exception:pass
            raise
        print('Backup UI:',backup)
        print('SUCCESS: przyciski podlaczone do mostka SSH. Ctrl+F5. Nie uruchomiono sprzatania ani zmiany mapy.')
        if not persistent:print('Autostart NIEPOTWIERDZONY: po restarcie dodatku uruchom python3 '+str(SELF)+' --launch')
    finally:ws.close()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    for a in ('apply','worker','launch','self-test'):g.add_argument('--'+a,action='store_true')
    a=p.parse_args()
    if a.self_test:selftest()
    elif a.worker:worker()
    elif a.launch:launch()
    else:install()

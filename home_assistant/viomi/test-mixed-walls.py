#!/usr/bin/env python3
"""Guarded mixed line/rectangle Viomi 0017 round trip. No cleaning commands.
Needs the previously installed /tmp/export-map.py and /tmp/audit-walls.py.
Default is read-only. Actual write needs --apply plus explicit TEST confirmation.
"""
import argparse, collections, contextlib, ctypes, io, datetime as dt, fcntl, json, math, os, struct, subprocess, sys, tempfile, time, unittest, urllib.request
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

EXPORT=Path('/tmp/export-map.py')
AUDIT=Path('/tmp/audit-walls.py')
VAC='vacuum.viomi_v8_local'
MAP='image.salon_mi_robot_vacuum_mop_p_live_map'
JOURNAL=Path('/config/viomi-map-backups/mixed-wall-test.json')
LIMIT=20

def decode(report):
    if type(report.get('map_id')) is not int or report['map_id']<=0 or report.get('restricted_section')!='present':
        raise ValueError('Missing nonzero map ID or restriction section')
    records=report.get('records')
    if not isinstance(records,list) or report.get('count')!=len(records) or len(records)>LIMIT:
        raise ValueError('Invalid restriction count')
    out=[]
    for r in records:
        head=r.get('header_words'); points=r.get('points')
        if (not isinstance(head,list) or len(head)!=3 or head[1:]!=[0,4] or type(head[0]) is not int or not 1<=head[0]<=2147483645 or r.get('opaque_tail_hex')!='00'*48):
            raise ValueError('Unknown restriction metadata: do not replay')
        if not isinstance(points,list) or len(points)!=4 or any(not isinstance(p,list) or len(p)!=2 for p in points):
            raise ValueError('Invalid restriction points')
        vals=[x for p in points for x in p]
        if any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>100 for x in vals):
            raise ValueError('Invalid restriction coordinates')
        p=[tuple(struct.unpack('<2f',struct.pack('<2f',*q))) for q in points]
        a,b,c,d=p
        if a==b and c==d and a!=c and r.get('geometry')=='line':
            kind=2
        elif a[0]!=c[0] and a[1]!=c[1] and b==(a[0],c[1]) and d==(c[0],a[1]) and r.get('geometry')=='area_or_other':
            kind=1
        elif a[0]!=c[0] and a[1]!=c[1] and b==(c[0],a[1]) and d==(a[0],c[1]) and r.get('geometry')=='area_or_other':
            # Same axis-aligned rectangle, but reverse winding; rotate start to b.
            kind=1; a,c=b,d
        else:
            raise ValueError('Unsupported geometry; no writes for nonrectangular areas')
        out.append((head[0],kind,struct.pack('<4f',*a,*c)))
    if len({r[0] for r in out})!=len(out):raise ValueError('Duplicate record IDs')
    return out

def signature(rows):
    result=collections.Counter()
    for _,kind,p in rows:
        x,y,X,Y=struct.unpack('<4f',p)
        if kind==1: q=(min(x,X),min(y,Y),max(x,X),max(y,Y))
        elif kind==2: q=tuple(v for point in sorted(((x,y),(X,Y))) for v in point)
        else: raise ValueError('Unsupported restriction type')
        result[(kind,q)]+=1
    return result

def encode(rows):
    if not 1<=len(rows)<=LIMIT:raise ValueError('Count outside tested range')
    return [len(rows),*[f'{i}_{kind}_'+'_'.join(format(x,'.9g') for x in struct.unpack('<4f',p)) for i,kind,p in rows]]

def add_duplicates(rows):
    if len(rows)>LIMIT-2:raise ValueError('Need two free restriction slots (maximum 20)')
    by_type={row[1]:row for row in rows}
    if set(by_type)!={1,2}:raise ValueError('Need at least one existing line AND one existing rectangle in Mi Home')
    nxt=max(r[0] for r in rows)+1
    if nxt+1>2147483645:raise ValueError('No safe record IDs available')
    return rows+[(nxt,2,by_type[2][2]),(nxt+1,1,by_type[1][2])]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def api(path,data=None):
    supervisor=os.environ.get('SUPERVISOR_TOKEN');token=supervisor or os.environ.get('HA_TOKEN')
    if not token:raise RuntimeError('No Home Assistant API permission')
    if supervisor:base='http://supervisor/core/api'
    else:base='http://'+os.environ.get('HA_WS_HOST','homeassistant')+':'+os.environ.get('HA_WS_PORT','8123')+'/api'
    req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=45) as f:return json.load(f)

def docked():
    s=api('/states/'+VAC)
    if s.get('state')!='docked' or s.get('attributes',{}).get('has_map') not in ('on',True,1):
        raise RuntimeError('Robot must remain docked with a map. Stop test.')

def fresh(export,tz):
    stamp=export.get('map_last_download')
    if not stamp:raise RuntimeError('Missing map timestamp')
    t=dt.datetime.fromisoformat(stamp.replace('Z','+00:00'));now=dt.datetime.now(dt.timezone.utc)
    options=[t] if t.tzinfo else [t.replace(tzinfo=ZoneInfo(tz)),t.replace(tzinfo=dt.timezone.utc)]
    valid=[x.astimezone(dt.timezone.utc) for x in options if -5<=(now-x.astimezone(dt.timezone.utc)).total_seconds()<=180]
    if not valid:raise RuntimeError('Cached map too old or timestamp not understood')
    return max(valid)

def snapshot(tz):
    def run(argv):return json.loads(subprocess.run(argv,check=True,capture_output=True,text=True,timeout=100).stdout)
    e=run([sys.executable,str(EXPORT),'--map-entity',MAP]);report=run([sys.executable,str(AUDIT),e['saved_to']])
    return {'export':e,'report':report,'timestamp':fresh(e,tz),'rows':decode(report)}

def same_map(a,b):
    x,y=a['report'],b['report']
    if x['map_id']!=y['map_id'] or not x.get('geometry_sha256') or x['geometry_sha256']!=y.get('geometry_sha256'):
        raise RuntimeError('Map ID or geometry changed. Do not write/restore.')

def same_original(a,b):
    same_map(a,b)
    if signature(a['rows'])!=signature(b['rows']) or collections.Counter(r['record_sha256'] for r in a['report']['records'])!=collections.Counter(r['record_sha256'] for r in b['report']['records']):
        raise RuntimeError('Restriction list or metadata changed. No write sent.')

def classify(previous,current,expected):
    if current['timestamp']<=previous['timestamp'] or current['report']['sha256']==previous['report']['sha256']:return 'stale'
    same_map(previous,current)
    actual=signature(current['rows'])
    if actual==signature(expected):return 'verified'
    if actual==signature(previous['rows']):return 'unchanged'
    raise RuntimeError('Unexpected restrictions. Keep docked, inspect Mi Home. Do not retry.')

def readback(tz,previous,expected):
    for _ in range(8):
        time.sleep(20);docked();current=snapshot(tz)
        if classify(previous,current,expected)=='verified':
            print('Verified:',len(current['rows']),'records; backup:',current['export']['saved_to'],flush=True)
            return current
    raise RuntimeError('No verified changed readback. Do not retry; inspect Mi Home.')

def journal(phase,original,extra,**kw):
    value={'phase':phase,'map_id':original['report']['map_id'],'original_backup':original['export']['saved_to'],
           'original_payload':encode(original['rows']),'test_payload':encode(extra),**kw}
    JOURNAL.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.mixed-wall-',dir=JOURNAL.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(value,f,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,JOURNAL)
        fd=os.open(JOURNAL.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def send(rows):
    docked();api('/services/vacuum/send_command',{'entity_id':VAC,'command':'set_wall','params':encode(rows)})

def perform(tz,original,extra):
    # Persist intent BEFORE each potentially uncertain network write. Never auto-retry.
    journal('add_pending',original,extra)
    send(extra)
    added=readback(tz,original,extra)
    journal('add_verified',original,extra,added_backup=added['export']['saved_to'])
    docked();current=snapshot(tz);same_original(added,current)
    if signature(current['rows'])!=signature(extra):raise RuntimeError('Restrictions changed before restore')
    journal('restore_pending',original,extra,added_backup=added['export']['saved_to'])
    send(original['rows'])
    restored=readback(tz,current,original['rows'])
    journal('complete',original,extra,restored_backup=restored['export']['saved_to'])
    print('PASS: line AND rectangle round trip, geometry and counts restored. Navigation enforcement not tested.',flush=True)

# Offline fixtures; lines from actual report (rounded strings recover original float32), rectangles synthetic.
def fixture(line=True,rect=True,reverse=False):
    rows=[]
    if line:
        for i,values in enumerate([(-.1528,.7778,2.8472,.7778)]*3+[(-.187,2.7308,2.813,2.7308)]*2,1):
            a=list(values[:2]);b=list(values[2:]);rows.append({'header_words':[i,0,4],'points':[a,a,b,b],'geometry':'line','opaque_tail_hex':'00'*48,'record_sha256':str(i)})
    if rect:
        points=[[1,4],[1,2],[3,2],[3,4]]
        if reverse:points=[points[0],points[3],points[2],points[1]]
        rows.append({'header_words':[6,0,4],'points':points,'geometry':'area_or_other','opaque_tail_hex':'00'*48,'record_sha256':'6'})
    return {'map_id':1796383779,'restricted_section':'present','records':rows,'count':len(rows),'geometry_sha256':'geom','sha256':'raw'}

class Tests(unittest.TestCase):
    def test_mixed(self):
        r=decode(fixture());self.assertEqual([x[1] for x in r],[2]*5+[1]);e=add_duplicates(r);self.assertEqual(len(e),8);self.assertEqual(sum(signature(e).values()),8)
    def test_rect_winding(self):self.assertEqual(signature(decode(fixture())),signature(decode(fixture(reverse=True))))
    def test_preserve_multiplicity(self):
        r=decode(fixture());self.assertEqual(sorted(signature(r).values()),[1,2,3]);self.assertEqual(sorted(signature(add_duplicates(r)).values()),[2,3,3])
    def test_c_scanf(self):
        # Same sscanf format as RobotApp at 0x431d9c.
        libc=ctypes.CDLL(None);fn=libc.sscanf;fn.restype=ctypes.c_int
        for row,encoded in zip(decode(fixture()),encode(decode(fixture()))[1:]):
            i,k=ctypes.c_int(),ctypes.c_int();v=[ctypes.c_float() for _ in range(4)]
            n=fn(encoded.encode(),b'%d_%d_%f_%f_%f_%f',ctypes.byref(i),ctypes.byref(k),*[ctypes.byref(x) for x in v]);self.assertEqual(n,6);self.assertEqual((i.value,k.value,struct.pack('<4f',*[x.value for x in v])),row)
    def test_requires_both(self):
        for a,b in [(False,True),(True,False),(False,False)]:
            with self.assertRaises(ValueError):add_duplicates(decode(fixture(a,b)))
    def test_capacity(self):
        r=decode(fixture());a=r+[(i,2,r[0][2]) for i in range(7,19)];self.assertEqual(len(add_duplicates(a)),20)
        with self.assertRaises(ValueError):add_duplicates(a+[(19,2,r[0][2])])
    def test_unknown_metadata(self):
        r=fixture();r['records'][0]['header_words'][1]=1
        with self.assertRaises(ValueError):decode(r)
    def test_opaque_tail(self):
        r=fixture();r['records'][0]['opaque_tail_hex']='01'*48
        with self.assertRaises(ValueError):decode(r)
    def test_nonrect(self):
        r=fixture();r['records'][-1]['points'][1]=[0,3]
        with self.assertRaises(ValueError):decode(r)
    def test_nan(self):
        r=fixture();r['records'][-1]['points'][0][0]=float('nan')
        with self.assertRaises(ValueError):decode(r)
    def test_no_section(self):
        r=fixture();r['restricted_section']='absent'
        with self.assertRaises(ValueError):decode(r)
    def test_duplicate_id(self):
        r=fixture();r['records'][-1]['header_words'][0]=1
        with self.assertRaises(ValueError):decode(r)
    def test_readback(self):
        r=fixture();rows=decode(r);extra=add_duplicates(rows);t=dt.datetime.now(dt.timezone.utc)
        a={'report':r,'rows':rows,'timestamp':t};b={'report':{**r,'sha256':'changed'},'rows':extra,'timestamp':t+dt.timedelta(seconds=1)}
        self.assertEqual(classify(a,b,extra),'verified');self.assertEqual(classify(a,{**b,'timestamp':t},extra),'stale');self.assertEqual(classify(a,{**b,'rows':rows},extra),'unchanged')
        with self.assertRaises(RuntimeError):classify(a,{**b,'rows':extra[:-1]},extra)
        with self.assertRaises(RuntimeError):classify(a,{**b,'report':{**b['report'],'geometry_sha256':'different'}},extra)
    def test_sequence_and_failures(self):
        rows=decode(fixture());extra=add_duplicates(rows)
        a={'rows':rows,'report':fixture(),'export':{'saved_to':'original.bin'}}
        # Distinguish the confirmed added list from the original.
        r=fixture();r['records'] += [{**r['records'][0],'record_sha256':'7'},{**r['records'][-1],'record_sha256':'8'}]
        b={'rows':extra,'report':r,'export':{'saved_to':'added.bin'}}
        c={'rows':rows,'report':fixture(),'export':{'saved_to':'restored.bin'}}
        def exercise(failure):
            phases=[];writes=[];backs=[]
            def j(phase,*args,**kw):phases.append(phase)
            def send_mock(payload):
                writes.append(payload)
                if failure=='first' and len(writes)==1:raise OSError('uncertain add')
                if failure=='restore' and len(writes)==2:raise OSError('uncertain restore')
            def back(tz,previous,expected):
                backs.append(expected)
                if failure=='readback' and len(backs)==1:raise RuntimeError('unverified add')
                return b if len(backs)==1 else c
            with patch(__name__+'.journal',j),patch(__name__+'.send',send_mock),patch(__name__+'.readback',back),patch(__name__+'.docked'),patch(__name__+'.snapshot',return_value=a if failure=='changed' else b):
                if failure:
                    with self.assertRaises((RuntimeError,OSError)):perform('UTC',a,extra)
                else:
                    with contextlib.redirect_stdout(io.StringIO()):perform('UTC',a,extra)
            self.assertEqual(len(writes),2 if failure in (None,'restore') else 1)
            self.assertEqual(phases[-1],{None:'complete','first':'add_pending','readback':'add_pending','changed':'add_verified','restore':'restore_pending'}[failure])
        for failure in (None,'first','readback','changed','restore'):
            with self.subTest(failure=failure):exercise(failure)
    def test_journal(self):
        rows=decode(fixture());extra=add_duplicates(rows)
        a={'rows':rows,'report':fixture(),'export':{'saved_to':'original.bin'}}
        with tempfile.TemporaryDirectory() as tmp:
            j=Path(tmp)/'journal.json'
            with patch(__name__+'.JOURNAL',j):
                journal('add_pending',a,extra)
                report=json.loads(j.read_text());self.assertEqual(report['phase'],'add_pending');self.assertEqual(report['original_payload'],encode(rows));self.assertEqual(report['test_payload'],encode(extra));self.assertEqual(j.stat().st_mode & 0o777,0o600)
                journal('complete',a,extra);self.assertEqual(json.loads(j.read_text())['phase'],'complete')
    def test_preflight_metadata(self):
        r=fixture();r2=fixture();r2['records'][0]['record_sha256']='different';a={'report':r,'rows':decode(r)};b={'report':r2,'rows':decode(r2)}
        with self.assertRaises(RuntimeError):same_original(a,b)

def selftest():
    run=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not run.wasSuccessful():raise RuntimeError('Offline self-test failed')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--self-test',action='store_true');args=p.parse_args()
    selftest()
    if args.self_test:return
    if not EXPORT.is_file() or not AUDIT.is_file():raise RuntimeError('Previous export/audit scripts missing')
    lock=None
    if args.apply:
        JOURNAL.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        lock=open(JOURNAL.with_suffix('.lock'),'a')
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('Another mixed-wall test is active') from None
    if args.apply and JOURNAL.exists() and json.loads(JOURNAL.read_text()).get('phase')!='complete':raise RuntimeError('Unfinished mixed test; inspect journal and Mi Home before any new write: '+str(JOURNAL))
    tz=api('/config')['time_zone'];docked();original=snapshot(tz)
    print('Backup:',original['export']['saved_to'],flush=True)
    print('Existing lines:',sum(k==2 for _,k,_ in original['rows']),'rectangles:',sum(k==1 for _,k,_ in original['rows']),flush=True)
    extra=add_duplicates(original['rows'])
    print('Plan:',len(original['rows']),'->',len(extra),'->',len(original['rows']),flush=True)
    if not args.apply:print('DRY RUN - no write sent');return
    print('Only duplicates of existing shapes. Do not start cleaning or edit map during test. On failure keep robot docked and inspect journal. No automatic retries.',flush=True)
    if input('Type TEST to perform the two verified writes: ').strip()!='TEST':print('Cancelled');return
    docked();latest=snapshot(tz);same_original(original,latest)
    perform(tz,latest,add_duplicates(latest['rows']))

if __name__=='__main__':
    try:main()
    except Exception as exc:raise SystemExit(str(exc)) from None

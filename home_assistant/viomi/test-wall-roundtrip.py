#!/usr/bin/env python3
"""Guarded, docked Viomi line-wall round trip using existing local export/audit.
No movement commands. Dry run by default. A deliberate duplicate provides
observable  N -> N+1 -> N evidence, without adding a new wall geometry.
Never retry an uncertain write or overwrite an unexpected readback.
"""
import argparse, collections, datetime, json, math, os, struct, subprocess, sys, time
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
EXPORT=Path('/tmp/export-map.py')
AUDIT=Path('/tmp/audit-walls.py')

def decode(report):
    if type(report.get('map_id')) is not int or report['map_id']<=0 or report.get('restricted_section')!='present':
        raise ValueError('Missing nonzero map ID or restriction section')
    rows=report.get('records')
    if not isinstance(rows,list) or report.get('count')!=len(rows) or not 1<=len(rows)<=20:
        raise ValueError('Invalid line list')
    result=[]
    for r in rows:
        p=r.get('points'); head=r.get('header_words')
        if (r.get('geometry')!='line' or not isinstance(p,list) or len(p)!=4
            or p[0]!=p[1] or p[2]!=p[3] or p[0]==p[2]):
            raise ValueError('Only existing line walls supported by this test')
        if not isinstance(head,list) or len(head)!=3 or head[1:]!=[0,4] or type(head[0]) is not int or head[0]<=0:
            raise ValueError('Unexpected wall metadata')
        if r.get('opaque_tail_hex')!='00'*48:
            raise ValueError('Unexpected opaque wall data')
        if any(not isinstance(q,list) or len(q)!=2 for q in p):
            raise ValueError('Invalid points')
        v=p[0]+p[2]
        if any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>100 for x in v):
            raise ValueError('Invalid coordinates')
        result.append((head[0],struct.pack('<4f',*v)))
    if len({i for i,_ in result})!=len(result):raise ValueError('Record IDs not unique')
    return result

def signature(rows):
    return collections.Counter(p for _,p in rows)

def encode(rows):
    if not 1<=len(rows)<=20:raise ValueError('Count outside safe buffer limit')
    return [len(rows),*[str(i)+'_2_'+'_'.join(format(x,'.9g') for x in struct.unpack('<4f',p)) for i,p in rows]]

def duplicate(rows):
    if len(rows)>=20:raise ValueError('No space for duplicate')
    return rows+[(max(i for i,_ in rows)+1,rows[0][1])]

def audit(path):
    r=subprocess.run([sys.executable,str(AUDIT),str(path)],check=True,capture_output=True,text=True,timeout=60)
    return json.loads(r.stdout)

def snapshot(entity):
    r=subprocess.run([sys.executable,str(EXPORT),'--map-entity',entity],check=True,capture_output=True,text=True,timeout=100)
    e=json.loads(r.stdout)
    return e,audit(e['saved_to'])

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def api(path,data=None):
    supervisor=os.environ.get('SUPERVISOR_TOKEN')
    token=supervisor or os.environ.get('HA_TOKEN')
    if not token:raise RuntimeError('No Home Assistant API permission')
    if supervisor:base='http://supervisor/core/api'
    else:base='http://'+os.environ.get('HA_WS_HOST','homeassistant')+':'+os.environ.get('HA_WS_PORT','8123')+'/api'
    req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=45) as f:return json.load(f)

def robot_idle(vac):
    s=api('/states/'+vac)
    if s.get('state')!='docked' or s.get('attributes',{}).get('has_map') not in ('on',True,1):
        raise RuntimeError('Robot must remain docked with a map. Stop test.')

def fresh(e,tz):
    stamp=e.get('map_last_download')
    if not stamp:raise RuntimeError('No download timestamp')
    t=datetime.datetime.fromisoformat(stamp.replace('Z','+00:00'))
    utc=datetime.timezone.utc
    if t.tzinfo is None:t=t.replace(tzinfo=ZoneInfo(tz))
    age=(datetime.datetime.now(utc)-t.astimezone(utc)).total_seconds()
    # A naive timestamp may be UTC in integration diagnostics.
    if not -5<=age<=180:
        t=datetime.datetime.fromisoformat(stamp.replace('Z','+00:00'))
        if t.tzinfo is not None or not -5<=(datetime.datetime.now(utc)-t.replace(tzinfo=utc)).total_seconds()<=180:
            raise RuntimeError('Cached map too old or timestamp not understood')
    return stamp

def unchanged(before,after):
    if before['map_id']!=after.get('map_id') or before.get('geometry_sha256')!=after.get('geometry_sha256'):
        raise RuntimeError('Map ID or geometry changed. Do not write.')

def send(vac,rows):
    # Call once; HTTP success does not prove that the wall list changed.
    api('/services/vacuum/send_command',{'entity_id':vac,'command':'set_wall','params':encode(rows)})

def readback(args,previous_e,previous,expected,tz):
    for _ in range(6):
        time.sleep(20)
        robot_idle(args.vacuum)
        e,b=snapshot(args.map_entity)
        stamp=fresh(e,tz)
        if stamp==previous_e.get('map_last_download') or b.get('sha256')==previous.get('sha256'):
            continue
        unchanged(previous,b)
        actual=signature(decode(b))
        if actual==signature(expected):
            print('Verified readback:',b['count'],'records; backup:',e['saved_to'],flush=True)
            return e,b
        if actual!=signature(decode(previous)):
            raise RuntimeError('Unexpected restriction list. Keep docked, inspect Mi Home. Do not retry.')
    raise RuntimeError('No verified changed readback. Do not retry; inspect Mi Home.')

def selftest():
    a=struct.pack('<4f',-.1528,.7778,2.8472,.7778)
    b=struct.pack('<4f',-.187,2.7308,2.813,2.7308)
    rows=[(1,a),(2,a),(3,a),(4,b),(5,b)]
    test=duplicate(rows)
    assert len(test)==6 and signature(test)[a]==4 and signature(test)[b]==2
    assert signature(test)!=signature(rows)
    assert signature(list(reversed(rows)))==signature(rows)
    for (_,p),v in zip(rows,encode(rows)[1:]):
        assert struct.pack('<4f',*map(float,v.split('_')[2:]))==p
    try:duplicate([(i,a) for i in range(20)])
    except ValueError:pass
    else:raise AssertionError('Limit not enforced')
    print('PASS: duplicate, multiplicity, decimal float32 round trip, capacity')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline',type=Path,default=Path('/tmp/viomi-wall-after.json'))
    p.add_argument('--vacuum',default='vacuum.viomi_v8_local')
    p.add_argument('--map-entity',default='image.salon_mi_robot_vacuum_mop_p_live_map')
    p.add_argument('--apply',action='store_true')
    p.add_argument('--self-test',action='store_true')
    args=p.parse_args()
    selftest()
    if args.self_test:return
    if not EXPORT.is_file() or not AUDIT.is_file():raise RuntimeError('Existing export/audit scripts missing')
    baseline=audit(json.loads(args.baseline.read_text())['saved_to'])
    baseline_rows=decode(baseline)
    tz=api('/config')['time_zone']
    robot_idle(args.vacuum)
    e,before=snapshot(args.map_entity);fresh(e,tz)
    original=decode(before)
    if baseline['map_id']!=before['map_id'] or signature(original)!=signature(baseline_rows):
        raise RuntimeError('The original map/list has changed. No write sent.')
    if collections.Counter(r['record_sha256'] for r in before['records'])!=collections.Counter(r['record_sha256'] for r in baseline['records']):
        raise RuntimeError('Record metadata changed. No write sent.')
    extra=duplicate(original)
    print('Backup:',e['saved_to'],flush=True)
    print('Plan:',len(original),'->',len(extra),'->',len(original),flush=True)
    print('No movement; duplicate existing geometry only.',flush=True)
    if not args.apply:print('DRY RUN - no write sent');return
    if input('Keep robot docked. Type TEST to perform the two verified writes: ').strip()!='TEST':
        print('Cancelled');return
    robot_idle(args.vacuum)
    e2,latest=snapshot(args.map_entity);fresh(e2,tz);unchanged(before,latest)
    if decode(latest)!=original:raise RuntimeError('List changed before write. No write sent.')
    robot_idle(args.vacuum)
    try:send(args.vacuum,extra)
    except Exception:raise RuntimeError('First write uncertain; no retry. Inspect Mi Home.') from None
    e3,added=readback(args,e2,latest,extra,tz)
    # Recheck just before restoring; only remove our confirmed extra occurrence.
    robot_idle(args.vacuum)
    e4,current=snapshot(args.map_entity);fresh(e4,tz);unchanged(added,current)
    if signature(decode(current))!=signature(extra):raise RuntimeError('List changed before restore. Do not overwrite.')
    robot_idle(args.vacuum)
    try:send(args.vacuum,original)
    except Exception:raise RuntimeError('Restore write uncertain; no retry. Inspect Mi Home.') from None
    readback(args,e4,current,original,tz)
    print('PASS: verified add and restore of wall geometry and multiplicity. Physical navigation enforcement not tested.')

if __name__=='__main__':
    try:main()
    except Exception as exc:raise SystemExit(str(exc)) from None

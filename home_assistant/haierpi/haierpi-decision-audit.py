#!/usr/bin/env python3
"""Read-only HA Recorder + native HaierPi event archive. No pump commands."""
import argparse
from contextlib import closing
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path

CONFIG = Path('/config')
SCRIPT = CONFIG / 'haierpi-decision-audit.py'
ARCHIVE = CONFIG / 'haierpi-decision-audit.sqlite3'
RECORDER = CONFIG / 'home-assistant_v2.db'
KEY = CONFIG / '.ssh/haierpi_decision_audit'
HOSTS = CONFIG / '.ssh/haierpi_known_hosts'
SETTINGS = CONFIG / 'haierpi-decision-audit-settings.json'
HOST = ''
REMOTE_REPORT = '/opt/haier/.adaptive-report-v1.json'
DAYS = 30
ENTITIES = (
    'sensor.haierpi_historia_trybow', 'sensor.haierpi_adaptive_powod_decyzji',
    'select.haierpi_preset', 'binary_sensor.haierpi_flimiton',
    'binary_sensor.haierpi_defrost', 'binary_sensor.haierpi_dhw_heating_active',
)
CONTEXT = {
    'two': ('sensor.haierpi_two', 'sensor.haier_history_two'),
    'twi': ('sensor.haierpi_twi', 'sensor.haier_history_twi'),
    'tao': ('sensor.haierpi_tao', 'sensor.haier_history_tao'),
    'curve': ('sensor.haierpi_heating_curve_value',),
    'hz': ('sensor.haierpi_compressor_fact',),
    'power': ('sensor.haier_bilans_moc_pradu',),
}


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat(timespec='milliseconds')


def open_archive(path):
    db = sqlite3.connect(path, timeout=15)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, ts REAL NOT NULL, source TEXT NOT NULL, payload TEXT NOT NULL)')
    db.execute('CREATE INDEX IF NOT EXISTS events_ts ON events(ts)')
    db.execute('CREATE TABLE IF NOT EXISTS health (source TEXT PRIMARY KEY, payload TEXT NOT NULL)')
    db.commit()
    return db


def open_recorder(path):
    if not path.is_file():
        raise RuntimeError('No local SQLite Recorder at configured path; external DB not supported by this reader')
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=8)
    db.execute('PRAGMA query_only=ON')
    columns = {row[1] for row in db.execute('PRAGMA table_info(states)')}
    if not {'metadata_id', 'state_id', 'state', 'last_updated_ts'}.issubset(columns):
        db.close()
        raise RuntimeError('Unsupported Recorder schema')
    return db


def metadata(db):
    names = set(ENTITIES) | {e for group in CONTEXT.values() for e in group}
    return dict(db.execute('SELECT entity_id, metadata_id FROM states_meta WHERE entity_id IN (' + ','.join('?' for _ in names) + ')', tuple(names)))


def last_state(db, mid, ts, inclusive=False):
    op = '<=' if inclusive else '<'
    return db.execute('SELECT last_updated_ts,state FROM states WHERE metadata_id=? AND last_updated_ts ' + op + ' ? ORDER BY last_updated_ts DESC,state_id DESC LIMIT 1', (mid, ts)).fetchone()


def context_at(db, mids, ts):
    out = {}
    for key, names in CONTEXT.items():
        candidates = []
        for name in names:
            if name in mids:
                row = last_state(db, mids[name], ts, True)
                if row:
                    try:
                        val = float(row[1])
                        if not (-1e12 < val < 1e12):
                            continue
                        candidates.append((row[0], name, val))
                    except (TypeError, ValueError):
                        continue
        if candidates:
            at, name, val = max(candidates)
            out[key] = [val, round(ts - at, 1), name]
    return out


def record(db, source, ts, payload):
    raw = compact(payload)
    identity = [payload.get('entity'), payload.get('new')] if source == 'ha_recorder' else [payload.get(k) for k in ('kind', 'owner', 'detail')]
    uid = hashlib.sha256(compact([source, ts, identity]).encode()).hexdigest()
    cur = db.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?)', (uid, ts, source, raw))
    return cur.rowcount


def get_health(db, source):
    row = db.execute('SELECT payload FROM health WHERE source=?', (source,)).fetchone()
    return json.loads(row[0]) if row else {}


def set_health(db, source, status):
    db.execute('INSERT OR REPLACE INTO health VALUES(?,?)', (source, compact(status)))


def collect_recorder(arc, db, mids, now, since):
    inserted, counts, no_baseline, missing = 0, {}, [], []
    for name in ENTITIES:
        if name not in mids:
            missing.append(name)
            continue
        mid = mids[name]
        baseline = last_state(db, mid, since)
        prev = baseline[1] if baseline else None
        if not baseline:
            no_baseline.append(name)
        n = 0
        for ts, val in db.execute('SELECT last_updated_ts,state FROM states WHERE metadata_id=? AND last_updated_ts>=? AND last_updated_ts<=? ORDER BY last_updated_ts,state_id', (mid, since, now)):
            if val == prev:
                continue
            payload = {'entity': name, 'old': prev, 'new': val, 'kind': 'first_observed' if prev is None else 'transition', 'context': context_at(db, mids, ts)}
            # The payload is immutable and deduplicated by actual time and states.
            inserted += record(arc, 'ha_recorder', ts, payload)
            n += 1
            prev = val
        counts[name] = n
    return {'ok': True, 'from': iso(since), 'to': iso(now), 'last_success': now, 'inserted': inserted, 'transitions': counts, 'no_baseline': no_baseline, 'missing_entities': missing}


def ssh_base(key):
    return ['ssh', '-n', '-T', '-i', str(key), '-o', 'IdentitiesOnly=yes', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=' + str(HOSTS), '-o', 'ConnectTimeout=5', '-o', 'LogLevel=ERROR', HOST]


def native_report():
    if not HOST or not KEY.is_file() or not HOSTS.is_file():
        raise RuntimeError('Restricted native report SSH is not configured')
    r = subprocess.run(ssh_base(KEY), capture_output=True, timeout=12, check=True)
    if len(r.stdout) > 2 * 1024 * 1024:
        raise RuntimeError('Native report exceeds validated 2 MiB limit')
    data = json.loads(r.stdout)
    if data.get('schema') != 1 or not isinstance(data.get('events'), list):
        raise RuntimeError('Unsupported native report schema')
    return data


def collect_native(arc, data, now, rec=None, mids=None):
    count = 0
    rows = data['events']
    for event in rows:
        if not isinstance(event, dict) or type(event.get('at')) not in (int, float):
            continue
        ts = float(event['at'])
        if not now - DAYS*86400 <= ts <= now + 60:
            continue
        p = {k: event.get(k) for k in ('kind', 'owner', 'detail')}
        if rec is not None:
            p['context'] = context_at(rec, mids, ts)
        count += record(arc, 'native_report', ts, p)
    saved = data.get('saved_at')
    valid_times = [e['at'] for e in rows if isinstance(e, dict) and type(e.get('at')) in (int,float)]
    return {'ok': True, 'last_success': now, 'inserted': count, 'source_event_count': len(rows), 'oldest_source_event': iso(min(valid_times)) if valid_times else None, 'saved_at': iso(saved) if isinstance(saved,(int,float)) else None, 'persist_delay_seconds': round(now-saved) if isinstance(saved,(int,float)) else None, 'note': 'Persisted native events only; unsaved events and rejected proposals may be absent.'}


def collect(archive=ARCHIVE, recorder=RECORDER):
    now = time.time()
    with closing(open_archive(archive)) as arc, arc:
        prior = get_health(arc, 'ha_recorder')
        since = max(now-DAYS*86400, float(prior.get('last_success') or now-3*86400)-600)
        try:
            with closing(open_recorder(recorder)) as db:
                status = collect_recorder(arc, db, metadata(db), now, since)
        except Exception as e:
            status = {'ok': False, 'error': str(e), 'last_success': prior.get('last_success') or now-3*86400}
        set_health(arc, 'ha_recorder', status)
        prev = get_health(arc, 'native_report')
        try:
            data = native_report()
            try:
                rec = open_recorder(recorder)
            except Exception:
                rec = None
            try:
                native = collect_native(arc, data, now, rec, metadata(rec) if rec is not None else {})
            finally:
                if rec is not None:
                    rec.close()
        except Exception as e:
            # Avoid echoing environment, credentials, or remote command output.
            native = {'ok': False, 'error': type(e).__name__ + ': native report read failed', 'last_success': prev.get('last_success')}
        set_health(arc, 'native_report', native)
        arc.execute('DELETE FROM events WHERE ts<?', (now-DAYS*86400,))
    return {'collected_at': iso(now), 'ha_recorder': status, 'native_report': native}


def history(hours, limit, archive=ARCHIVE, recorder=RECORDER):
    now = time.time()
    since = now - hours*3600
    with closing(open_archive(archive)) as arc:
        total = arc.execute('SELECT count(*) FROM events WHERE ts>=?', (since,)).fetchone()[0]
        rows = list(arc.execute('SELECT ts,source,payload FROM events WHERE ts>=? ORDER BY ts DESC,id DESC LIMIT ?', (since,limit)))
        health = {s: get_health(arc,s) for s in ('ha_recorder','native_report')}
    # Context is derived from Recorder as-of each event, not invented or used as a control input.
    # Context captured during collection remains in the archive after HA purges raw numeric history.
    ctxdb = None
    try:
        ctxdb = open_recorder(recorder)
        mids = metadata(ctxdb)
    except Exception:
        mids = {}
    events=[]
    try:
        for ts, source, payload in reversed(rows):
            e={'at': iso(ts), 'source': source, **json.loads(payload)}
            if 'context' not in e and ctxdb is not None:
                e['context'] = context_at(ctxdb,mids,ts)
            events.append(e)
    finally:
        if ctxdb is not None:
            ctxdb.close()
    return {'from': iso(since), 'to': iso(now), 'count': total, 'returned': len(events), 'truncated': total>len(events), 'context_format': '[value, age_seconds_at_event, source_entity]; prior recorded value, not necessarily fresh', 'health': health, 'events': events}


def configure_ssh():
    if not HOST:
        print('Native SSH not configured: no HaierPi host provided')
        return False
    if not HOSTS.is_file():
        print('Native SSH not configured: existing verified known_hosts file not found')
        return False
    KEY.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not KEY.exists():
        subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-f',str(KEY)],check=True)
    pub = KEY.with_suffix('.pub').read_text().strip().split()
    if len(pub)<2 or pub[0]!='ssh-ed25519':
        raise RuntimeError('Unexpected public key type')
    line = 'restrict,command="/bin/cat '+REMOTE_REPORT+'" '+pub[0]+' '+pub[1]+' haierpi-decision-audit'
    # Fixed command, no arbitrary SSH commands or forwarding; no change to the existing log key.
    remote = 'set -eu; test -r '+shlex.quote(REMOTE_REPORT)+'; umask 077; mkdir -p /root/.ssh; chmod 700 /root/.ssh; touch /root/.ssh/authorized_keys; chmod 600 /root/.ssh/authorized_keys; if grep -Fqx '+shlex.quote(line)+' /root/.ssh/authorized_keys; then :; elif grep -Fq '+shlex.quote(pub[1])+' /root/.ssh/authorized_keys; then echo "Key already exists with different restrictions" >&2; exit 1; else printf "%s\\n" '+shlex.quote(line)+' >> /root/.ssh/authorized_keys; fi'
    try:
        native_report()
        print('Native SSH: existing restricted key verified')
        return True
    except Exception:
        pass
    print('Native report: log in to HaierPi as root to authorize the separate read-only key.', flush=True)
    try:
        subprocess.run(['ssh','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(HOSTS),'-o','ConnectTimeout=8',HOST,remote],check=True)
        data=native_report()
        print('Native SSH: PASS, report events:',len(data['events']))
        return True
    except Exception as e:
        print('Native SSH: NOT VERIFIED:',type(e).__name__)
        return False


def atomic_write(path, data):
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        if path.exists():
            os.chmod(tmp,path.stat().st_mode & 0o777)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def config_text(old):
    marker='haierpi_decision_history:'
    auto_marker='automation haierpi_decision_audit:'
    if marker in old or auto_marker in old:
        if marker in old and auto_marker in old and 'haierpi_decision_archive:' in old:
            return old
        raise RuntimeError('Partial existing configuration: stop to avoid duplicate service/automation')
    # Preserve the user's YAML and HA !include/!secret syntax. Only support the confirmed direct shell_command section.
    lines=old.splitlines(keepends=True)
    starts=[i for i,l in enumerate(lines) if re.fullmatch(r'shell_command:\s*(?:#.*)?\n?',l)]
    all_shell=[l for l in lines if re.match(r'^shell_command\s*:',l)]
    if len(starts)>1 or (all_shell and not starts):
        raise RuntimeError('Non-direct shell_command configuration; cannot safely patch it')
    block='  haierpi_decision_history: "python3 /config/haierpi-decision-audit.py --history --hours {{ hours | default(8) | int(8) }} --limit {{ limit | default(80) | int(80) }}"\n  haierpi_decision_archive: "python3 /config/haierpi-decision-audit.py --collect"\n'
    if starts:
        # Insert at the start of the existing mapping; never replace any existing command.
        i=starts[0]
        if not lines[i].endswith('\n'): lines[i]+='\n'
        lines.insert(i+1,block)
        out=''.join(lines)
    else:
        out=old.rstrip()+'\n\nshell_command:\n'+block
    out+='\n\nautomation haierpi_decision_audit:\n  - id: haierpi_decision_audit_archive_v1\n    alias: "HaierPi – archiwizacja decyzji"\n    mode: single\n    trigger:\n      - platform: time_pattern\n        minutes: "/5"\n      - platform: homeassistant\n        event: start\n    action:\n      - service: shell_command.haierpi_decision_archive\n'
    return out


def install(connect_native):
    with closing(open_recorder(RECORDER)) as db:
        mids=metadata(db)
        if not any(n in mids for n in ENTITIES[:4]):
            raise RuntimeError('Expected Adaptive entities not found in local Recorder')
    cfg=CONFIG/'configuration.yaml'
    old=cfg.read_bytes()
    new=config_text(old.decode('utf-8')).encode('utf-8')
    if not shutil.which('ha'):
        raise RuntimeError('HA CLI not found: cannot validate configuration')
    if connect_native:
        configure_ssh()
    # Install only the audit script; never install/modify the heat-pump controller.
    atomic_write(SCRIPT,Path(__file__).read_bytes())
    if new!=old:
        backup=cfg.with_name('configuration.yaml.before-haierpi-audit-'+dt.datetime.now().strftime('%Y%m%d-%H%M%S'))
        shutil.copy2(cfg,backup)
        atomic_write(cfg,new)
        try:
            subprocess.run(['ha','core','check'],check=True)
        except BaseException:
            atomic_write(cfg,old)
            raise
        print('Backup:',backup)
    else:
        subprocess.run(['ha','core','check'],check=True)
    print(compact(collect()))
    print('PASS: audit installed; restart HA Core to register two new shell commands and the archive automation. No change to HaierPi control.')


def self_test():
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'rec.db'; a=Path(d)/'archive.db'; now=time.time()
        with sqlite3.connect(p) as db:
            db.executescript('CREATE TABLE states_meta (metadata_id INTEGER PRIMARY KEY, entity_id TEXT); CREATE TABLE states (state_id INTEGER PRIMARY KEY, metadata_id INTEGER,state TEXT,last_updated_ts REAL);')
            db.executemany('INSERT INTO states_meta VALUES(?,?)',[(1,ENTITIES[0]),(2,CONTEXT['two'][0])])
            db.executemany('INSERT INTO states(metadata_id,state,last_updated_ts) VALUES(?,?,?)',[(1,'Quiet',now-120),(1,'Turbo',now-50),(1,'Turbo',now-40),(1,'Turbo z FLimit',now-10),(2,'31.5',now-60)])
        with open_archive(a) as arc, open_recorder(p) as rec:
            mids=metadata(rec)
            result=collect_recorder(arc,rec,mids,now,now-100)
            assert result['inserted']==2, result
            assert collect_recorder(arc,rec,mids,now,now-100)['inserted']==0
            assert context_at(rec,mids,now-50)['two'][0]==31.5
            assert collect_native(arc,{'events':[{'at':now-20,'kind':'issued','owner':'auto','detail':'Turbo'}],'saved_at':now},now)['inserted']==1
            assert collect_native(arc,{'events':[{'at':now-20,'kind':'issued','owner':'auto','detail':'Turbo'}]},now)['inserted']==0
        h=history(1,2,a,p)
        assert any('context' in e for e in h['events'])
        assert h['count']==3 and h['truncated'] and h['returned']==2
        for base in ('default_config:\n','shell_command:\n  existing: echo ok\n'):
            x=config_text(base)
            assert config_text(x)==x and 'haierpi_decision_history:' in x
        try:
            config_text('shell_command: !include shell.yaml\n')
        except RuntimeError:
            pass
        else:
            raise AssertionError('include must not be overwritten')
    print('PASS: Recorder transitions, no duplicate attribute-only events, context, native deduplication, output limits, YAML patch and idempotence')


def load_settings(args):
    global HOST, ENTITIES
    old = json.loads(SETTINGS.read_text()) if SETTINGS.is_file() else {}
    host = args.host or old.get('host', '')
    attic = args.attic or old.get('attic', '')
    climate = args.climate or old.get('climate', '')
    if host and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', host):
        raise ValueError('Invalid host')
    if attic and not re.fullmatch(r'sensor\.[a-z0-9_]+', attic):
        raise ValueError('Invalid attic sensor')
    if climate and not re.fullmatch(r'climate\.[a-z0-9_]+', climate):
        raise ValueError('Invalid climate entity')
    HOST = 'root@' + host if host else ''
    if attic: CONTEXT['attic'] = (attic,)
    if climate: ENTITIES += (climate,)
    if args.apply:
        atomic_write(SETTINGS, compact({'host': host, 'attic': attic, 'climate': climate}).encode())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    for flag in ('apply','collect','history','self-test'):
        g.add_argument('--'+flag,action='store_true')
    p.add_argument('--skip-native',action='store_true',help='Install HA history without configuring restricted native SSH')
    p.add_argument('--host', help='HaierPi host or IPv4, using root SSH')
    p.add_argument('--attic', help='Optional attic temperature sensor entity ID')
    p.add_argument('--climate', help='Optional air-conditioner climate entity ID')
    p.add_argument('--hours',type=int,default=8)
    p.add_argument('--limit',type=int,default=80)
    args=p.parse_args()
    if args.self_test:
        self_test()
        return
    load_settings(args)
    if args.apply: install(not args.skip_native)
    elif args.collect: print(compact(collect()))
    else: print(compact(history(max(1,min(720,args.hours)),max(1,min(120,args.limit)))))

if __name__=='__main__':
    main()

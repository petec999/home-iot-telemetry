#!/usr/bin/env python3
# Unified live analysis v0.7.0. Reviewed pure modules packaged losslessly.
# v0.7.2: local Supervisor GET and private bounded diagnostic archive only.
import base64 as _b64, lzma as _lzma, json as _json, hashlib as _hash, sys as _sys, types as _types
_sys.dont_write_bytecode=True
_PAYLOAD=(
    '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'
)
_RAW=_lzma.decompress(_b64.b64decode(_PAYLOAD,validate=True),memlimit=128*1024*1024)
if _hash.sha256(_RAW).hexdigest()!='38b97096077cf2ecc812d0c633e7b7f870696b2f497463d5b5c406f18b655c75':raise RuntimeError('reviewed modules hash mismatch')
_SOURCES=_json.loads(_RAW)
_PINS={'native_provenance': 'ad6d1a0439defa3ce9947599a3d373aa3a2b67c268570be5518d16e21fe73deb', 'provenance_export': '21cd1db7a769bf4e36e4883303617335df48fca1690d8ab09816b9aafebeb28e', 'recorder_quality': 'f8776dc59f7a0e1a6c68dd9f92e64418e56521be609f024f9d61180e2b3a5952', 'recorder_collector': '56308b8d0af3f8c0f9d40fc280b4d62d28fb2f71c08b143a48303cd396ccb61d', 'comfort_curve_shadow': '5159106e6bec3fba6a0d4b4bc15926fe73f6f1188676c1dcbf31cea69b753485', 'unified_comfort_shadow': '89c520c22af45b77a88d47280a5eb00ea8b29c5c12c02dd45ea60da9173d70c8', 'thermal_demand_shadow': 'a67a612a8fc1e97f76afd37baf65285757cdcfa7e69d7a92478670f0a2aae914', 'unified_report_comfort': 'e3b21e667e1f226da1c85bd47100172a27a04abb301071eaf900ff81b6d19297', 'liw_rolling_quality': '1990c6d60200680934f6b8969fe653c9992db9fe82037b0a09843c975a9d4d3c', 'unified_room_evidence': '7a7e3b2c0f0031c822f5cf2b847fd9e3d8eeba2aee1ea5d39a8efa0b9f000739'}
_PACKAGE=_types.ModuleType('adaptive');_PACKAGE.__path__=[];_sys.modules['adaptive']=_PACKAGE
for _name in ('native_provenance', 'provenance_export', 'liw_rolling_quality', 'recorder_quality', 'recorder_collector', 'comfort_curve_shadow', 'unified_comfort_shadow', 'thermal_demand_shadow', 'unified_report_comfort', 'unified_room_evidence'):
    _src=_SOURCES[_name]
    if _hash.sha256(_src.encode()).hexdigest()!=_PINS[_name]:raise RuntimeError('module pin mismatch')
    _m=_types.ModuleType('adaptive.'+_name);_sys.modules[_m.__name__]=_m;setattr(_PACKAGE,_name,_m)
    exec(compile(_src,_m.__name__+'.py','exec'),_m.__dict__)
"""Passive Unified HA analysis adapter. Accepts only bounded JSON/Base64 inputs.
Local read-only Supervisor journal access and private diagnostic archive. No actuators.
The reviewed pure adaptive modules are loaded by the packaging preamble.
"""
import base64
import json
from datetime import datetime, timezone
from math import isfinite
import sys
import time
from adaptive.provenance_export import consume_views, LEGACY, PUBLISHED_COLUMNS
from adaptive.recorder_quality import COUNTERS, MEASUREMENTS, HISTORY, states_for, timestamp
from adaptive.recorder_collector import collect, restart_intervals
from adaptive.unified_room_evidence import windows as room_windows
from adaptive.unified_comfort_shadow import evaluate_comfort
from adaptive.thermal_demand_shadow import evaluate_model

VERSION='0.7.2'
REVISION='phase_aware_maintenance_room_event_v4'
PASSIVE={'diagnostic_only':True,'write_authorized':False,'intervention_authorized':False}
CIDS={'liw':'sensor.zamel_liw_01_electricity_meter_value','integrator':'sensor.haier_bilans_prad_suma','gross':'sensor.haier_bilans_cieplo_brutto_suma','taken':'sensor.haier_bilans_cieplo_odebrane_suma','net':'sensor.haier_bilans_cieplo_netto_suma'}
MIDS={'power_kw':'sensor.pompa_moc_chwilowa_liw_01','power_est_kw':'sensor.haier_bilans_moc_pradu','fact':'sensor.haierpi_compressor_fact','fset':'sensor.haierpi_compressor_fset','two':'sensor.haier_history_two','twi':'sensor.haier_history_twi','target':'sensor.haierpi_heating_curve_value','room':'sensor.temperature_and_humidity_sensor_5_temperatura','outdoor':'sensor.haierpi_outside_temperature','airwell_w':'sensor.zamel_lew_01_electricity_meter_power_active_phase_1','pv_w':'sensor.pv_produkcja_moc_chwilowa'}
HIDS={'mode':'select.haierpi_preset','flimit':'binary_sensor.haierpi_flimiton','defrost':'binary_sensor.haierpi_defrost','dhw':'binary_sensor.haierpi_dhw_heating_active','heater':'binary_sensor.haierpi_heater','airwell_mode':'climate.typ_split_ac','room':MIDS['room'],'co':'binary_sensor.haierpi_ch_heating_active','pch':'switch.haierpi_pch_control','error':'sensor.haierpi_active_error'}


def need(ok,reason):
    if not ok: raise ValueError(reason)


def number(v): return type(v) in (float,int) and isfinite(v)
def iso(t): return datetime.fromtimestamp(t,timezone.utc).isoformat()
def epoch(s): return timestamp(s).timestamp()
def passive(a): return a.get('diagnostic_only') is True and a.get('write_authorized') is False


def decode(v):
    need(isinstance(v,str) and 0<len(v)<=100000,'argument_size')
    return json.loads(base64.b64decode(v,validate=True))


def collection(c,now):
    need(set(c)=={'counters','measurements','history','collector'},'collector_parts_missing')
    s=c['collector']; cap=s['state']; end=epoch(s['attributes']['window_end']); start=end-3600
    at=epoch(cap)
    need(0<=now-at<=400 and 0<=now-end<=600 and end<=at and end%300==0,'collector_stale')
    out={}; stat={}; hist={}; aliases={}
    for kind,expected,cols in [('counters',CIDS,['start_epoch','end_epoch','change','state']),('measurements',MIDS,['start_epoch','end_epoch','mean','min','max']),('history',HIDS,['start_epoch','end_epoch','state'])]:
        x=c[kind]; a=x['attributes']
        need(x['state']==cap and a.get('schema')==1 and passive(a) and a.get('status')=='raw_only','collector_generation')
        need(epoch(a['window_start'])==end-4500 and epoch(a['window_end'])==end and a.get('aliases')==expected and a.get('columns')==cols,'collector_contract')
        need(set(a['rows'])==set(expected),'collector_aliases')
        out[kind]={}
        for k,r in a['rows'].items():
            need(isinstance(r,list) and len(r)<=1000,'collector_series_bound')
            optional_pv=kind=='measurements' and k=='pv_w'
            optional_room=kind=='measurements' and k=='room'
            if optional_pv or optional_room: need(len(r)<=15,'collector_optional_count')
            elif kind!='history': need(len(r)==15,'collector_statistics_count')
            parsed=[]
            previous_start=None
            for i,z in enumerate(r):
                need(isinstance(z,list) and len(z)==len(cols) and all(number(t) for t in z[:2]) and end-4500<=z[0]<z[1]<=end,'collector_row')
                if kind!='history':
                    if optional_pv or optional_room:
                        # PV may stop reporting after sunset or during an outage.
                        # Preserve the actual sparse series; do not infer zero.
                        need((z[0]-(end-4500))%300==0 and z[1]==z[0]+300 and (previous_start is None or z[0]>previous_start),'collector_optional_grid')
                        previous_start=z[0]
                    else:
                        need(z[0]==end-4500+300*i and z[1]==z[0]+300,'collector_grid')
                    need(all(v is None or number(v) for v in z[2:]),'collector_number')
                else: need(isinstance(z[2],str),'collector_history_state')
                parsed.append(dict(start=iso(z[0]),end=iso(z[1]),**dict(zip(cols[2:],z[2:]))))
            if optional_room:
                # Missing statistics are not missing sensor events. Preserve the
                # complete grid with explicit null values, never synthetic readings.
                by_start={epoch(z['start']):z for z in parsed}
                parsed=[by_start.get(t,dict(start=iso(t),end=iso(t+300),mean=None,min=None,max=None))
                        for t in (end-4500+300*i for i in range(15))]
            out[kind][k]=parsed
            if kind=='history' and k in HISTORY:
                hist[expected[k]]=parsed;aliases[k]=expected[k]
            elif kind=='counters' or k in MEASUREMENTS:
                stat[expected[k]]=parsed;aliases[k]=expected[k]
    a=s['attributes'];need(a.get('schema')==1 and passive(a) and epoch(a['window_start'])==end-4500,'collector_summary')
    context=a['context'];need(context['room']['entity_id']==MIDS['room'] and context['outdoor']['entity_id']==MIDS['outdoor'],'collector_source_identity')
    bundle=dict(start=iso(start),end=iso(end),as_of=iso(at),aliases=aliases,statistics_responses=[{'response':{'statistics':stat}}],history_responses=[{'response':{'history':hist}}],supervisor_pages=[])
    return bundle,out,context,cap


def native(legacy,native,now):
    # Strip HA-only attribute fields, preserve the original numeric types.
    def parts(v,cols):
        need(len(v['parts'])==6,'native_parts')
        out=[]
        for x in v['parts']:
            a=x['attributes'];need(x['state']==a.get('capture_id'),'native_state_generation')
            out.append({k:a[k] for k in ('capture_id','captured_at','slot','columns','timeline')})
        return out
    for v in (legacy,native): need(v['summary']['state']=='ok','native_summary_state')
    return consume_views(legacy['summary']['attributes'],parts(legacy,LEGACY),native['summary']['attributes'],parts(native,PUBLISHED_COLUMNS),now)


def spans(rows,a,b,allowed=None):
    return states_for(rows,datetime.fromtimestamp(a,timezone.utc),datetime.fromtimestamp(b,timezone.utc),allowed)


"""Pure, provisional Recorder evidence, never strict physical room evidence."""
ROOM_EVENT_LOOKBACK=25500  # 7 h 5 min: 6 h at earliest reporting window + predecessor


def room_event_evidence(c,bundle,data,rows,ctx,proof,now):
    """Use a genuine transition, not the clipped first Recorder segment.
    Only the diagnostic comfort copy may use this evidence. No physical sensor
    freshness, gains, training or actuator authorization is inferred.
    """
    report=dict(status='hold',reason='room_event_history_unavailable',expected_windows=12,
                held_windows_2h=0,held_windows_6h=0,windows=[],
                device_availability_confirmed=False,diagnostic_only=True,write_authorized=False)
    copies=[dict(r) for r in rows]
    try:
        h=c['collector']['attributes'].get('room_event_history')
        if not isinstance(h,dict):return copies,report
        end=epoch(bundle['end']);begin=end-ROOM_EVENT_LOOKBACK
        need(h.get('schema')==1 and h.get('source')==MIDS['room'] and h.get('status')=='raw_only' and h.get('capture')==c['collector']['state'] and h.get('window_start')==begin and h.get('window_end')==end,'room_event_contract')
        raw=h['rows'];need(isinstance(raw,list) and 0<len(raw)<=1000,'room_event_rows')
        parsed=[];prev=None;anchors=[]
        def room_value(v):
            try:
                x=float(v);return x if number(x) and -10<x<45 else None
            except (TypeError,ValueError):return None
        for z in raw:
            need(isinstance(z,list) and len(z)==3 and all(number(t) for t in z[:2]) and begin<=z[0]<z[1]<=end and isinstance(z[2],str),'room_event_row')
            a,b,state=z;v=room_value(state)
            if prev is not None:
                need(a>=prev[1],'room_event_order')
                if prev[1]==a and v is not None and prev[2] is not None and v!=prev[2]:
                    anchors.append((a,v,'recorder_state_change'))
            prev=(a,b,v)
            parsed.append(dict(start=iso(a),end=iso(b),state=state))
        # Cross-check the separate history response against the original one.
        def clipped(rs,a,b):
            return [(max(a,epoch(r['start'])),min(b,epoch(r['end'])),r['state']) for r in rs if epoch(r['start'])<b and epoch(r['end'])>a]
        need(clipped(parsed,end-4500,end)==clipped(data['history']['room'],end-4500,end),'room_event_history_mismatch')
        room=ctx['room'];t=room.get('last_reported');v=room_value(room.get('state'))
        if number(t) and begin<t<end and v is not None and number(room.get('last_changed')) and room['last_changed']<=t:
            anchors.append((t,v,'ha_last_reported'))
        anchors.sort(key=lambda z:(z[0],z[2]=='ha_last_reported'))
        # Require the verified Supervisor pages to cover each proposed anchor,
        # including a conservative 5 min pre-anchor guard against restoration.
        if not bundle.get('supervisor_pages'):
            report['reason']='room_event_supervisor_missing';return copies,report
        for i,r in enumerate(copies):
            b=r['at'];a=b-300
            options=[z for z in anchors if z[0]<b]
            entry=dict(at=b,status='unconfirmed',reason='no_original_report')
            if options:
                stamp,value,basis=options[-1];age=b-stamp
                entry.update(report_at=stamp,report_value=value,report_basis=basis,age_s=age)
                if age>21600:entry['reason']='report_age_limit'
                else:
                    try:
                        guard=stamp-300
                        restarts=restart_intervals(bundle['supervisor_pages'],timestamp(iso(guard)),timestamp(iso(b)))
                        need(not any(epoch(x['start'])<b and (x.get('end') is None or epoch(x['end'])>=guard) for x in restarts),'room_event_restart')
                        states=spans(parsed,stamp,b)
                        need(states and all(room_value(x)==value for x in states),'room_event_discontinuity')
                        need(spans(parsed,a,b) is not None,'room_event_window_gap')
                        segments=clipped(parsed,a,b)
                        values=[room_value(x) for _,_,x in segments]
                        need(values and None not in values and values[-1]==value,'room_event_segment_invalid')
                        need(segments[0][0]==a and segments[-1][1]==b and all(x[1]==y[0] for x,y in zip(segments,segments[1:])),'room_event_window_gap')
                        weighted=sum((hi-lo)*v for (lo,hi,_),v in zip(segments,values))/(b-a)
                        changed=len(set(values))>1
                        need(number(r.get('room')) and abs(r['room']-weighted)<=(.0001 if changed else .100001),'room_event_mean_mismatch')
                        if changed:
                            # A transition validates statistics only. Never count as held or promote it to a comfort input.
                            entry.update(status='transition_recorder_only',reason='time_weighted_mean_verified',weighted_mean=weighted)
                            report['transition_windows']=report.get('transition_windows',0)+1
                            report['windows'].append(entry)
                            continue
                        entry.update(status='held_recorder_only',reason='continuous_recorded_state')
                        if not r.get('room_confirmed'):
                            r.update(room_report_at=stamp,room_report_value=value,room_report_basis=basis,
                                     room_available=True,room_source_continuous=True)
                        # This is the diagnostic copy only. Never promote room_confirmed.
                        report['held_windows_6h']+=1
                        report['held_windows_2h']+=int(age<=7200)
                    except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:
                        reason=str(e);entry['reason']=reason if reason.startswith('room_event_') else 'room_event_lifecycle_unconfirmed'
            report['windows'].append(entry)
        report.update(status='ok',reason='diagnostic_held_state_only')
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError) as e:
        report.update(status='hold',reason=str(e) if str(e).startswith('room_event_') else 'room_event_invalid')
        return [dict(r) for r in rows],report
    return copies,report


def native_span(rows,a,b):
    """Use a predecessor and a following sample, never extrapolate a frame."""
    left=[i for i,x in enumerate(rows) if x['at']<=a]
    right=[i for i,x in enumerate(rows) if x['at']>=b]
    if not left or not right:return []
    r=rows[left[-1]:right[0]+1]
    if len(r)<2 or not (0<=a-r[0]['at']<=65 and 0<=r[-1]['at']-b<=65):return []
    for x,y in zip(r,r[1:]):
        dt=y['mono']-x['mono'];wall=y['at']-x['at']
        if not (0<dt<=65 and wall>0 and abs(wall-dt)<=5):return []
    if not all(x['valid'] is True and x['owner']=='auto' and x['phase']=='co_run' and x['quality'] in ('qualified','limited') and x['a4a'] is False and set(x['issues'])<={'indoor_unconfirmed','meter_unconfirmed','refrigerant_unavailable'} and all(number(x.get(k)) for k in ('two','twi','target','fact','fset')) and min(x['fact'],x['fset'])>=20 for x in r):return []
    if len({(x['preset'],x['flimit'],x['target']) for x in r})!=1:return []
    return r


def verified_snapshot_meta(proof):
    obs=proof['observation'];pages=proof['pages']
    checked=epoch(proof['checked_at']); begin=epoch(obs['query_started_at']); finish=epoch(obs['query_finished_at']); last=epoch(obs['last_record_at']); covered=epoch(obs['observed_through'])
    need(len(pages)==1 and obs.get('queries')==3 and obs.get('ingestion_guard_s')==30 and obs.get('max_quiet_gap_s')==1200 and obs.get('transport') in ('unix_socket','legacy_tcp'),'supervisor_snapshot_contract')
    count=obs['records_scanned'];need(type(count) is int and 1<=count<=4000 and obs['tail_records']==min(16,count) and obs['last_records']==min(2,count),'supervisor_snapshot_counts')
    need(0<=begin-checked<=15 and 0<=finish-begin<=27 and last<=finish+1 and covered==min(checked,max(last,min(checked,begin-30))) and covered-last<=1200 and epoch(pages[0]['request']['end_time'])==covered,'supervisor_snapshot_horizon')
    need(all(isinstance(obs.get(k),str) and len(obs[k])==64 and all(ch in '0123456789abcdef' for ch in obs[k]) for k in ('cursor_sha256','tail_cursor_sha256','last_cursor_sha256')),'supervisor_snapshot_cursors')
    return obs


def transition_key(r):
    # External connector time is millisecond precision. Compare lifecycle
    # identities at that common resolution without inventing timestamps.
    m=r['message']; state=CORE_TRANSITION.search(m)
    kind='restart' if RESTART_MARKER in m else ('state:'+state[1] if state else None)
    need(kind is not None and r['source']=='supervisor','journal_overlap_event')
    return (int(epoch(r['time'])*1000+0.001),kind)


def join_supervisor(seed,local,now):
    need(isinstance(seed,dict) and seed.get('source')=='supervisor_complete_transition_projection_v1' and seed.get('complete') is True and passive(seed) and seed.get('transport') is None,'journal_overlap_seed')
    need(0<=now-epoch(seed['checked_at'])<=7200,'journal_overlap_seed_age')
    p=seed['pages']; need(isinstance(p,list) and 1<=len(p)<=64,'journal_overlap_seed_pages')
    begin=epoch(p[0]['request']['start_time']); cutoff=epoch(p[0]['request']['end_time'])
    need(cutoff<=epoch(seed['checked_at']),'journal_overlap_seed_time')
    # Original page validator checks unfiltered requests, pagination and real RUNNING anchor.
    restart_intervals(p,timestamp(iso(cutoff)),timestamp(iso(cutoff)))
    need(local.get('source')=='supervisor_complete_transition_projection_v1' and local.get('complete') is True and passive(local) and local.get('transport')=='local_supervisor_journal_snapshot_v2','journal_overlap_local')
    need(0<=now-epoch(local['checked_at'])<=30,'journal_overlap_local_age')
    verified_snapshot_meta(local)
    lp=local['pages'][0];req=lp['request'];res=lp['response']
    lo,hi=epoch(req['start_time']),epoch(req['end_time'])
    need(req.get('source')==['supervisor'] and req.get('contains') is None and req.get('level') in (None,'debug','info') and res.get('next_start_time') is None and begin<lo and lo+60<=cutoff<hi,'journal_overlap_gap')
    left=[r for page in p for r in page['response']['records']]
    right=res['records'];need(isinstance(right,list) and len(right)<=256,'journal_overlap_local_rows')
    for r in right: need(lo<=epoch(r['time'])<=hi,'journal_overlap_local_bounds')
    # Any lifecycle inconsistency in the overlap fails closed.
    a,b=int(lo*1000+0.001),int(cutoff*1000+0.001)
    ka={transition_key(r) for r in left if a<=transition_key(r)[0]<=b}
    kb={transition_key(r) for r in right if a<=transition_key(r)[0]<=b}
    need(ka==kb,'journal_overlap_transition_mismatch')
    by={transition_key(r):r for r in left}
    for r in right:
        if transition_key(r)[0]>b: by[transition_key(r)]=r
    need(len(by)<=256,'journal_overlap_event_limit')
    rows=sorted(by.values(),key=lambda r:epoch(r['time']))
    return [dict(request=dict(source=['supervisor'],start_time=iso(begin),end_time=iso(hi)),response=dict(records=rows,next_start_time=None))]


def supervisor(bundle,proof,now):
    """The external monitor may supply an explicitly lossless transition projection.
    It must be derived from complete unfiltered pages with an actual RUNNING
    anchor. No inference from available HA states or an invented log entry.
    """
    if not isinstance(proof,dict) or proof.get('source')!='supervisor_complete_transition_projection_v1' or proof.get('complete') is not True or not passive(proof):return False
    try:
        need(0<=now-epoch(proof['checked_at'])<=7200,'supervisor_proof_stale')
        pages=proof['pages'];need(isinstance(pages,list) and 0<len(pages)<=64,'supervisor_pages')
        if proof.get('transport')=='local_supervisor_journal_snapshot_v2':
            verified_snapshot_meta(proof)
        elif proof.get('transport')=='local_supervisor_journal_overlap_v1':
            need(pages==join_supervisor(proof['seed'],proof['local'],epoch(proof['checked_at'])),'supervisor_overlap_integrity')
        warm=timestamp(bundle['start']); from datetime import timedelta
        warm-=timedelta(seconds=920)
        restart_intervals(pages,warm,timestamp(bundle['end']))
        bundle['supervisor_pages']=pages
        return True
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return False


def rolling_bundle(c,bundle):
    """Require the genuine, complete query tied to the exact closed hour."""
    a=c['collector']['attributes'].get('liw_raw_history')
    need(isinstance(a,dict) and a.get('source')==CIDS['liw'] and a.get('status')=='raw_only' and a.get('capture')==c['collector']['state'],'liw_raw_contract')
    b=epoch(bundle['end']); start=b-4520
    need(a.get('window_start')==start and a.get('window_end')==b,'liw_raw_bounds')
    raw=a.get('rows');need(isinstance(raw,list) and 1<=len(raw)<=1600,'liw_raw_count')
    parsed=[];cursor=start
    for z in raw:
        need(isinstance(z,list) and len(z)==3 and all(type(t) is int for t in z[:2]) and isinstance(z[2],str),'liw_raw_row')
        lo,hi=b+z[0]/1000000,b+z[1]/1000000
        need(lo==cursor and lo<hi<=b,'liw_raw_continuity')
        parsed.append(dict(start=iso(lo),end=iso(hi),state=z[2]));cursor=hi
    need(cursor==b,'liw_raw_coverage')
    return dict(bundle,power_check_mode='rolling_300s',liw_history_responses=[{'response':{'history':{CIDS['liw']:parsed}}}])


def room_candidates(c,bundle,ctx):
    """Never use a collector capture time as a device report timestamp."""
    captures=c['collector']['attributes'].get('room_captures',[])
    need(isinstance(captures,list) and len(captures)<=24,'room_capture_count')
    current={'state':c['collector']['state'],'attributes':c['collector']['attributes']}
    return room_windows(captures+[current],bundle['start'],bundle['end'])['windows']


def observation_span(rows,a,b):
    """Independently verified native frames across a whole closed window."""
    left=[i for i,x in enumerate(rows) if x['at']<=a]
    right=[i for i,x in enumerate(rows) if x['at']>=b]
    if not left or not right:return []
    r=rows[left[-1]:right[0]+1]
    if len(r)<2 or not (0<=a-r[0]['at']<=65 and 0<=r[-1]['at']-b<=65):return []
    for x,y in zip(r,r[1:]):
        dt=y['mono']-x['mono'];wall=y['at']-x['at']
        if not (0<dt<=65 and wall>0 and abs(wall-dt)<=5):return []
    if not all(x['valid'] is True and x['owner']=='auto' and x['quality'] in ('qualified','limited') and x['a4a'] is False and set(x['issues'])<={'indoor_unconfirmed','meter_unconfirmed','refrigerant_unavailable'} and all(number(x.get(k)) for k in ('fact','fset')) for x in r):return []
    return r


def observed_phase(nr,ms,hs,a,b,active,sup,bundle):
    """Classify normal standby only on cross-source proof; never infer zero kWh."""
    if not sup:return 'unconfirmed'
    try:
        restarts=restart_intervals(bundle['supervisor_pages'],timestamp(iso(a)),timestamp(iso(b)))
        if any(epoch(x['start'])<b and (x.get('end') is None or epoch(x['end'])>a) for x in restarts):return 'unconfirmed'
        if active:return 'co_run'
        # Record special heating cycles without claiming qualified active CO.
        defrost=spans(hs['defrost'],a,b,{'on','off'})
        dhw=spans(hs['dhw'],a,b,{'on','off'})
        if not defrost or not dhw:return 'unconfirmed'
        if 'on' in defrost:return 'defrost_recorded'
        if 'on' in dhw:return 'dhw_recorded'
        r=observation_span(nr,a,b)
        co=spans(hs['co'],a,b,{'on','off'})
        if spans(hs['error'],a,b)!={'0'} or spans(hs['heater'],a,b)!={'off'} or not co:return 'unconfirmed'
        phases={x['phase'] for x in r}
        if phases=={'co_idle'} and all(x['fact']==x['fset']==0 for x in r) and all(all(number(ms[k].get(v)) and ms[k][v]==0 for v in ('min','mean','max')) for k in ('fact','fset')):
            return 'co_idle'
        # A transition can be observed but is not a continuous active-CO window.
        if phases=={'co_idle','co_run'} and all((x['phase']=='co_idle' and x['fact']==x['fset']==0) or (x['phase']=='co_run' and min(x['fact'],x['fset'])>=20) for x in r) and all(number(ms[k].get('min')) and ms[k]['min']==0 and number(ms[k].get('max')) and ms[k]['max']>=20 for k in ('fact','fset')):
            return 'co_transition'
        # Separate, weaker Recorder-only observation. A missing native frame
        # is not evidence of a fault; a contradictory valid frame is a veto.
        interior={x['phase'] for x in nr if a<x['at']<b and x['valid'] is True}
        if co=={'off'} and interior<={'co_idle'} and all(all(number(ms[k].get(v)) and ms[k][v]==0 for v in ('min','mean','max')) for k in ('fact','fset')):return 'recorder_co_idle'
        if co=={'on'} and interior<={'co_run'} and all(all(number(ms[k].get(v)) and ms[k][v]>=20 for v in ('min','mean','max')) for k in ('fact','fset')):return 'recorder_co_run'
        if co=={'on','off'} and interior<={'co_idle','co_run'} and all(number(ms[k].get('min')) and ms[k]['min']==0 and number(ms[k].get('max')) and ms[k]['max']>=20 for k in ('fact','fset')):return 'recorder_co_transition'
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):pass
    return 'unconfirmed'


def diagnostic_summary(out,observed,energy_rows):
    """Separate operational observability from review eligibility and authorization."""
    from collections import Counter
    counts=dict(Counter(observed))
    active=[i for i,p in enumerate(observed) if p=='co_run']
    eligible=[energy_rows[i] for i in active if len(energy_rows)==12 and energy_rows[i].get('cop_eligible') is True]
    recorded_active=[i for i,p in enumerate(observed) if p in ('co_run','recorder_co_run')]
    recorded_eligible=[energy_rows[i] for i in recorded_active if len(energy_rows)==12 and energy_rows[i].get('cop_eligible') is True]
    recorded_e=sum(r['liw_kwh'] for r in recorded_eligible)
    e=sum(r['liw_kwh'] for r in eligible)
    cop=sum(r['net_heat_kwh'] for r in eligible)/e if e>0 else None
    d=dict(status='data_gap',reason='analysis_inputs_unconfirmed',phase_windows=counts,windows_expected=12,
           active_co_energy_eligible=len(eligible),active_co_energy_expected=len(active),active_co_subset_cop=cop,
           recorder_co_energy_eligible=len(recorded_eligible),recorder_co_energy_expected=len(recorded_active),
           recorder_co_subset_cop=sum(r['net_heat_kwh'] for r in recorded_eligible)/recorded_e if recorded_e>0 else None,
           recorder_only_windows=sum(v for k,v in counts.items() if k.startswith('recorder_')),
           whole_hour_cop=out.get('complete_hour_cop'),standby_energy_imputed=False,diagnostic_only=True,write_authorized=False,intervention_authorized=False)
    if out.get('collector_verified') is True and out.get('native_verified') is True and out.get('supervisor_coverage_confirmed') is True and len(observed)==12:
        unknown=counts.get('unconfirmed',0)
        if unknown==12:d.update(reason='no_verified_phase_windows')
        elif out.get('rolling_power_status')!='verified':d.update(status='observing_partial',reason='energy_evidence_unconfirmed')
        elif unknown or counts.get('maintenance_transition',0) or d['recorder_only_windows'] or len(eligible)<len(active):d.update(status='observing_partial',reason='phase_or_active_energy_incomplete')
        elif counts.get('co_idle',0)==12:d.update(status='standby_observed',reason='confirmed_compressor_idle')
        else:d.update(status='observing',reason='phase_evidence_available')
    comfort=out.get('comfort_curve_shadow',{})
    if len(observed)==12 and all(x in ('co_idle','recorder_co_idle') for x in observed):
        comfort_observation='not_applicable_standby'
    elif comfort.get('status')=='review_only':
        comfort_observation='review_only'
    elif out.get('strict_room_windows')!=12:
        comfort_observation='room_evidence_incomplete'
    else:
        comfort_observation='review_unconfirmed'
    d.update(comfort_observation=comfort_observation,comfort_reason=comfort.get('reason'),
             intervention_status='hold',intervention_blockers=list(out.get('hold_blockers',[])))
    return d


# Standby LIW: independent direct energy evidence, never upgrades COP eligibility.
def standby_liw(bundle, observed, energy_rows):
    from adaptive.recorder_collector import assemble
    from adaptive.recorder_quality import index
    from adaptive.liw_rolling_quality import CounterHistory
    from math import fsum
    from datetime import timedelta
    result=dict(version='0.1',diagnostic_only=True,write_authorized=False,
                intervention_authorized=False,standby_energy_imputed=False,
                maximum_edge_gap_s=120,standby_power_limit_kw=.18,
                expected_windows=0,verified_windows=0,standby_kwh=None,
                combined_meter_windows=0,combined_meter_hour_kwh=None,windows=[])
    if len(observed)!=12 or len(energy_rows)!=12 or bundle.get('power_check_mode')!='rolling_300s':
        result['status']='unconfirmed';return result
    try:
        v=assemble(bundle);raw=CounterHistory(v['liw_counter_history'])
        stats=index(v['statistics']['liw']);integ=index(v['statistics']['integrator'])
        start=timestamp(bundle['start']);restarts=[(timestamp(x['start']),timestamp(x['end']) if x.get('end') else timestamp(v['as_of'])) for x in v['core_restarts']]
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):
        result['status']='unconfirmed';return result
    combined={i:r['liw_kwh'] for i,r in enumerate(energy_rows) if number(r.get('liw_kwh')) and r['liw_kwh']>=0}
    accepted=[]
    for i,phase in enumerate(observed):
        if phase not in ('co_idle','recorder_co_idle'):continue
        result['expected_windows']+=1
        a=start+timedelta(seconds=i*300);b=a+timedelta(seconds=300);lo=a.timestamp();hi=b.timestamp()
        row=dict(end=iso(hi),phase=phase,verified=False,liw_kwh=None)
        # Do not let the strict rolling result certify standby if the dedicated test fails.
        combined.pop(i,None)
        try:
            need(not any(s<b and e>a for s,e in restarts),'standby_restart')
            prev,cur=stats[a-timedelta(seconds=300)],stats[a]
            e=cur.get('change');need(all(number(z) for z in (e,prev.get('state'),cur.get('state'))),'standby_stats_missing')
            need(.002-1e-9<=e<=.015+1e-9,'standby_energy_range')
            need(abs(cur['state']-prev['state']-e)<=.001000001,'standby_stat_discontinuity')
            spans=[(x,y,z) for x,y,z in raw.spans if x<hi and y>lo]
            need(bool(spans),'standby_raw_missing')
            ix=raw.spans.index(spans[0]);need(ix>0,'standby_predecessor_unconfirmed')
            before=raw.spans[ix-1];need(before[1]==spans[0][0] and number(before[2]),'standby_predecessor_unconfirmed')
            need(spans[0][0]<lo<=spans[0][1],'standby_boundary_missing')
            cursor=lo;previous=before[2];edges=0;gaps=[]
            for x,y,z in spans:
                need(number(z),'standby_invalid_state')
                delta=z-previous
                need(.000999999<=delta<=.002000001,'standby_reset_or_burst')
                need(y-x<=120,'standby_cadence_unconfirmed')
                gaps.append(y-x)
                if lo<x<hi:edges+=1
                head,tail=max(lo,x),min(hi,y)
                need(head==cursor and tail>head,'standby_raw_gap');cursor=tail;previous=z
            need(cursor==hi and edges>=2,'standby_raw_coverage_unconfirmed')
            raw_delta=spans[-1][2]-spans[0][2]
            need(abs(raw_delta-e)<=.001000001 and raw_delta>0,'standby_raw_delta_mismatch')
            need(abs(spans[0][2]-prev['state'])<=.001000001 and abs(spans[-1][2]-cur['state'])<=.001000001,'standby_boundary_mismatch')
            it=integ.get(a,{}).get('change')
            row.update(verified=True,liw_kwh=e,raw_delta_kwh=raw_delta,mean_w=12000*e,edge_count=edges,max_gap_s=max(gaps),integrator_kwh=it if number(it) else None,integrator_difference_kwh=it-e if number(it) else None,reason='physical_counter_low_load_verified')
            accepted.append(e);combined[i]=e
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError) as exc:
            row['reason']=str(exc) if str(exc).startswith('standby_') else 'standby_evidence_invalid'
        result['windows'].append(row)
    result.update(verified_windows=len(accepted),standby_kwh=fsum(accepted) if accepted else None,
                  combined_meter_windows=len(combined),combined_meter_hour_kwh=fsum(combined.values()) if len(combined)==12 else None,
                  status='verified' if result['expected_windows'] and len(accepted)==result['expected_windows'] else 'partial' if accepted else 'unconfirmed' if result['expected_windows'] else 'not_applicable')
    return result


# Maintenance is a documented observation, never a COP qualification.
def load_maintenance_events(path='/config/packages/haierpi_maintenance_events.json'):
    try:
        p=Path(path)
        if p.stat().st_size>65536:return []
        obj=json.loads(p.read_text(encoding='utf-8'))
        return obj['events'] if obj.get('schema')==1 and isinstance(obj.get('events'),list) and len(obj['events'])<=128 else []
    except (OSError,ValueError,TypeError,AttributeError,KeyError):return []


def maintenance_event_for_window(events,hs,a,b,now):
    try:
        for ev in events:
            if not isinstance(ev,dict) or ev.get('source')!='haierpi_maintenance_adaptive_plan' or ev.get('state')!='applied':continue
            if not all(isinstance(ev.get(k),str) and re.fullmatch('[0-9a-f]{%d}'%n,ev[k]) for k,n in (('plan_id',32),('digest',64),('commit',40))):continue
            q,s,e=(ev.get(k) for k in ('queued_at','started_at','finished_at'))
            if not all(number(t) for t in (q,s,e)) or not q<=s<e<=now or e-s>1800 or not max(a,s)<min(b,e):continue
            # At least one real relevant unavailable span must intersect the
            # verified execution and reporting window; timing alone is not proof.
            disrupted=[]
            for key in ('defrost','heater','error'):
                if any(r['state'] in ('unknown','unavailable') and max(a,s,epoch(r['start']))<min(b,e,epoch(r['end'])) for r in hs.get(key,[])):
                    disrupted.append(key)
            if disrupted:
                return dict(plan_id=ev['plan_id'],started_at=s,finished_at=e,disrupted=disrupted)
    except (TypeError,ValueError,KeyError,AttributeError,OverflowError):pass
    return None


def maintenance_meter(bundle,observed,energy_rows,standby,events_by_window):
    from adaptive.recorder_collector import assemble
    from adaptive.recorder_quality import index
    from adaptive.liw_rolling_quality import CounterHistory
    from math import fsum
    from datetime import timedelta
    result=dict(version='0.1',diagnostic_only=True,write_authorized=False,intervention_authorized=False,
                energy_imputed=False,expected_windows=observed.count('maintenance_transition'),verified_windows=0,
                maintenance_kwh=None,combined_meter_windows=standby['combined_meter_windows'],
                combined_meter_hour_kwh=standby['combined_meter_hour_kwh'],windows=[])
    if not result['expected_windows']:
        result['status']='not_applicable';return result
    if len(observed)!=12 or len(energy_rows)!=12 or bundle.get('power_check_mode')!='rolling_300s':
        result['status']='unconfirmed';return result
    # Never carry a strict energy result for a maintenance window into the
    # combined physical meter if independent verification of that window fails.
    combined={i:r['liw_kwh'] for i,r in enumerate(energy_rows) if number(r.get('liw_kwh')) and r['liw_kwh']>=0 and observed[i] not in ('maintenance_transition','co_idle','recorder_co_idle')}
    start=timestamp(bundle['start'])
    for row in standby['windows']:
        if row.get('verified') is True:
            i=int((epoch(row['end'])-start.timestamp())/300)-1
            if 0<=i<12 and observed[i] in ('co_idle','recorder_co_idle'):combined[i]=row['liw_kwh']
    accepted=[]
    try:
        v=assemble(bundle);raw=CounterHistory(v['liw_counter_history'])
        stats=index(v['statistics']['liw']);integ=index(v['statistics']['integrator'])
        restarts=[(timestamp(x['start']),timestamp(x['end']) if x.get('end') else timestamp(v['as_of'])) for x in v['core_restarts']]
        for i,phase in enumerate(observed):
            if phase!='maintenance_transition':continue
            a=start+timedelta(seconds=i*300);b=a+timedelta(seconds=300);lo=a.timestamp();hi=b.timestamp()
            row=dict(end=iso(hi),phase=phase,verified=False,liw_kwh=None,cop_eligible=False,event=events_by_window.get(i))
            try:
                need(bool(events_by_window.get(i)),'maintenance_event_missing')
                need(not any(s<b and e>a for s,e in restarts),'maintenance_core_restart')
                prev,cur=stats[a-timedelta(seconds=300)],stats[a]
                e=cur.get('change');need(all(number(z) for z in (e,prev.get('state'),cur.get('state'))),'maintenance_stats_missing')
                need(0<e<=1.25,'maintenance_energy_range')
                need(abs(cur['state']-prev['state']-e)<=.001000001,'maintenance_stat_discontinuity')
                rr=[r for r in raw.spans if r[0]<hi and r[1]>=lo]
                need(bool(rr) and rr[0][0]<lo<=rr[0][1],'maintenance_boundary_missing')
                ix=raw.spans.index(rr[0]);need(ix>0,'maintenance_predecessor_unconfirmed')
                prior=raw.spans[ix-1];need(prior[1]==rr[0][0] and number(prior[2]),'maintenance_predecessor_unconfirmed')
                cursor=lo;previous=prior[2];edges=0
                for x,y,z in rr:
                    need(number(z) and z>=previous,'maintenance_invalid_or_reset')
                    need(y-x<=120,'maintenance_cadence_unconfirmed')
                    if lo<x<hi:edges+=1
                    head,tail=max(lo,x),min(hi,y)
                    if tail>head:
                        need(head==cursor,'maintenance_raw_gap');cursor=tail
                    previous=z
                need(cursor==hi and edges>=2,'maintenance_raw_coverage_unconfirmed')
                first,last=raw._left(rr,lo),raw._left(rr,hi);delta=last-first
                need(delta>0 and abs(delta-e)<=.001000001,'maintenance_raw_delta_mismatch')
                need(abs(first-prev['state'])<=.001000001 and abs(last-cur['state'])<=.001000001,'maintenance_boundary_mismatch')
                it=integ.get(a,{}).get('change')
                row.update(verified=True,liw_kwh=e,raw_delta_kwh=delta,mean_w=12000*e,edge_count=edges,max_gap_s=max(y-x for x,y,z in rr),integrator_kwh=it if number(it) else None,integrator_difference_kwh=it-e if number(it) else None,reason='physical_counter_maintenance_verified')
                accepted.append(e);combined[i]=e
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError) as exc:
                row['reason']=str(exc) if str(exc).startswith('maintenance_') else 'maintenance_evidence_invalid'
            result['windows'].append(row)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):pass
    result.update(verified_windows=len(accepted),maintenance_kwh=fsum(accepted) if accepted else None,
                  combined_meter_windows=len(combined),combined_meter_hour_kwh=fsum(combined.values()) if len(combined)==12 else None,
                  status='verified' if len(accepted)==result['expected_windows'] else 'partial' if accepted else 'unconfirmed')
    return result


def research_native(nr,missing,ms,hs,a,b):
    # Only skip an isolated absence of sidecar evidence. The two real
    # neighbours must still satisfy native_span's original timing and policy.
    left=[i for i,x in enumerate(nr) if x['at']<=a and x['valid'] is True]
    right=[i for i,x in enumerate(nr) if x['at']>=b and x['valid'] is True]
    if not left or not right:return 'edge'
    seq=nr[left[-1]:right[0]+1]
    absent=[x for x in seq if x['valid'] is not True]
    if len(absent)>1:return 'multiple_missing'
    for x in absent:
        if (x['at'] not in missing or x['phase']!='co_run' or x['a4a'] is not False
            or x['quality'] not in ('limited','qualified') or set(x['issues'])-{'indoor_unconfirmed','meter_unconfirmed','refrigerant_unavailable'}
            or not all(number(x.get(k)) and x[k]>=20 for k in ('fact','fset'))
            or x.get('curve_native')!=seq[0]['target']):return 'conflict'
    valid=native_span([x for x in seq if x['valid'] is True],a,b)
    if not valid:return 'span'
    x=valid[0]
    if (spans(hs['mode'],a,b)!={x['preset']} or spans(hs['flimit'],a,b)!={'on' if x['flimit'] else 'off'}
        or not all(number(ms['target'][k]) and abs(ms['target'][k]-x['target'])<=.100001 for k in ('min','mean','max'))):return 'readback'
    return 'bracketed' if absent else 'full'

def research_energy(c,bundle,data):
    # Independent endpoint reconciliation. No recovery or alteration of strict COP.
    raw=rolling_bundle(c,bundle)['liw_history_responses'][0]['response']['history'][CIDS['liw']]
    cs=data['counters'];end=epoch(bundle['end']);start=end-3600
    seg=[(epoch(x['start']),epoch(x['end']),float(x['state'])) for x in raw if epoch(x['end'])>start]
    need(seg and all(number(x[2]) and x[2]>=0 for x in seg) and all(y[2]>=x[2] for x,y in zip(seg,seg[1:])),'raw_reset')
    edges=[seg[0][2]]+[next((v for lo,hi,v in seg if lo<t<=hi),None) for t in range(int(start)+300,int(end)+1,300)]
    out=[]
    for i in range(12):
        delta={}
        for k in ('gross','taken','net','liw'):
            prev,cur=cs[k][i+2:i+4]
            v=cur['change']
            need(all(number(z) for z in (prev['state'],cur['state'],v)) and (k=='net' or v>=0)
                 and abs(cur['state']-prev['state']-v)<=.00200001,'counter_mismatch')
            delta[k]=v
        heat=delta['gross']-delta['taken']
        need(abs(heat-delta['net'])<=.00200001 and abs(edges[i+1]-edges[i]-delta['liw'])<=.00200001,'meter_mismatch')
        need(all(number(data['measurements'][k][i+3]['mean']) for k in ('two','twi')),'temperatures')
        out.append((delta['liw'],heat))
    need(abs(edges[-1]-edges[0]-sum(x[0] for x in out))<=.00200001,'total_mismatch')
    return out

def research_hour(c,n,bundle,data,nr,observed,audit):
    out=dict(**PASSIVE,status='hold',model_authorized=False,flow_estimated=True,windows=[],samples=0)
    try:
        end=epoch(bundle['end']);hs=data['history']
        changes=restart_intervals(bundle['supervisor_pages'],timestamp(bundle['start']),timestamp(bundle['end']))
        need(not any(epoch(x['start'])<end and (x.get('end') is None or epoch(x['end'])>=end-3600) for x in changes),'restart')
        missing={z[2] for part in n['parts'] for z in part['attributes']['timeline'] if z[4:6]==['unconfirmed','no_native_evidence']}
        energy=research_energy(c,bundle,data)
        out.update(liw_kwh=round(sum(x[0] for x in energy),6),net_kwh_est=round(sum(x[1] for x in energy),6))
        need(len(observed)==12 and audit['status']=='ok' and len(audit['windows'])==12,'room_or_phase')
        for i,phase in enumerate(observed):
            a=end-3600+300*i;b=a+300
            ms={k:v[i+3] for k,v in data['measurements'].items() if k!='pv_w'}
            event=audit['windows'][i]
            e,q=energy[i]
            w=dict(at=b,phase=phase,eligible=False)
            out['windows'].append(w)
            if phase not in ('co_run','recorder_co_run'):continue
            w['native']=research_native(nr,missing,ms,hs,a,b)
            if w['native'] not in ('full','bracketed'):continue
            if not all(spans(hs[k],a,b)=={v} for k,v in [('pch','on'),('co','on'),('defrost','off'),('dhw','off'),('error','0'),('heater','off'),('airwell_mode','off')]):continue
            if not (number(ms['airwell_w']['max']) and 0<=ms['airwell_w']['max']<=30 and e>0 and q>0):continue
            if event['at']!=b or event['status'] not in ('held_recorder_only','transition_recorder_only') or not 0<=event['age_s']<=7200:continue
            rs=[z for z in hs['room'] if epoch(z['start'])<b and epoch(z['end'])>a]
            start=float(rs[0]['state']);finish=float(rs[-1]['state'])
            if not (event['report_at']<=a and event['status']=='held_recorder_only'):
                # For transitions require an independently verified previous state.
                if i==0:continue
                prev=audit['windows'][i-1]
                if prev['status'] not in ('held_recorder_only','transition_recorder_only') or prev['age_s']>7200 or prev['report_value']!=start:continue
            outside=ms['outdoor']['mean']
            if not (5<=start<=35 and 5<=finish<=35 and finish==event['report_value'] and number(outside) and -50<=outside<=45):continue
            w.update(eligible=True,room_start=start,room_end=finish,room_age_s=round(event['age_s'],2),outdoor=outside,liw_kwh=round(e,6),heat_kwh_est=round(q,6))
            out['samples']+=1
        out.update(status='observed',reason='event_based_research_only')
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError) as exc:
        out.update(reason=str(exc) if str(exc) in ('restart','raw_reset','meter_mismatch','counter_mismatch','total_mismatch','temperatures','room_or_phase') else 'inputs_unverified',samples=0,windows=[])
    return out


def archived_samples(v,end):
    # Replay only the original, already verified capture and journal. Historical
    # decoding at source timestamps does not establish present freshness.
    c=v['collector'];n=v['native'];old=v['item']['bundle']
    b,d,ctx,cap=collection(c,epoch(v['capture']))
    need(cap==v['capture'] and epoch(b['end'])==end and old['end']==b['end'] and old['start']==b['start'],'archive_bounds')
    proof=v['supervisor']
    need(old['supervisor_pages'] and old['supervisor_pages']==proof['pages'] and supervisor(b,proof,epoch(proof['checked_at'])),'archive_supervisor')
    source=native(v['legacy'],n,n['summary']['attributes']['captured_at'])
    need(source['capture_id']==v['native_capture'],'archive_pair')
    nr=source['rows'];hs=d['history'];phases=[];rows=[]
    for i in range(12):
        a=end-3600+i*300
        ms={k:r[i+3] for k,r in d['measurements'].items() if k!='pv_w'}
        rows.append(dict(at=a+300,room=ms['room']['mean']))
        phases.append(observed_phase(nr,ms,hs,a,a+300,False,True,b))
    _,audit=room_event_evidence(c,b,d,rows,ctx,proof,epoch(cap))
    return research_hour(c,n,b,d,nr,phases,audit)

def research_archive(db):
    # A disposable, bounded cache. Never edit scores, original payloads or model inputs.
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS sample_v4 (end INTEGER PRIMARY KEY, sha TEXT NOT NULL, result TEXT NOT NULL)')
        db.execute('DELETE FROM sample_v4 WHERE NOT EXISTS (SELECT 1 FROM hours h WHERE h.end=sample_v4.end AND h.sha=sample_v4.sha)')
    todo=db.execute('SELECT end,sha,payload,score FROM hours WHERE end NOT IN (SELECT end FROM sample_v4) ORDER BY end DESC LIMIT 6').fetchall()
    for end,digest,payload,score in todo:
        try:
            dec=zlib.decompressobj();raw=dec.decompress(payload,MAX_RAW+1)
            need(len(raw)<=MAX_RAW and dec.eof and not dec.unused_data and not dec.unconsumed_tail and hashlib.sha256(raw).hexdigest()==digest,'archive_integrity')
            if json.loads(score)[1]!=1:res=dict(reason='supervisor_unverified',samples=0)
            else:res=archived_samples(json.loads(raw),end)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError,zlib.error):
            res=dict(reason='replay_unverified',samples=0)
        with db:
            db.execute('INSERT OR REPLACE INTO sample_v4 SELECT end,sha,? FROM hours WHERE end=? AND sha=?',(json.dumps(res,separators=(',',':')),end,digest))
    counts=dict(hours_checked=0,with_samples=0,complete_hours=0,windows=0,bracketed=0,reasons={},**PASSIVE)
    for (raw,) in db.execute('SELECT result FROM sample_v4'):
        r=json.loads(raw);k=r['reason'];count=r['samples']
        counts['hours_checked']+=1;counts['with_samples']+=int(count>0);counts['complete_hours']+=int(count==12)
        counts['windows']+=count;counts['reasons'][k]=counts['reasons'].get(k,0)+1
        counts['bracketed']+=sum(w['eligible'] and w.get('native')=='bracketed' for w in r.get('windows',[]))
    return counts


def evaluate(c,l,n,proof,now,*,archive_item=None,maintenance_events=()):
    observed=[];energy_rows=[];maintenance_windows={}
    out=dict(version=VERSION,revision=REVISION,**PASSIVE,status='hold',reason='input_unconfirmed',as_of=now,
             native_verified=False,collector_verified=False,supervisor_coverage_confirmed=False,
             active_co_windows=0,native_target_windows=0,strict_room_windows=0,energy_windows=None)
    try:
        bundle,data,ctx,cap=collection(c,now);out.update(collector_verified=True,collector_capture=cap,window_end=epoch(bundle['end']))
        # Optional PV observations are audited but never used as a heat or
        # solar-gain substitute. Count complete numeric source windows only.
        pv=data['measurements']['pv_w']
        pv_hour=[r for r in pv if epoch(r['start'])>=epoch(bundle['start'])]
        out['optional_pv']=dict(expected_windows=12,reported_windows=len(pv_hour),numeric_windows=sum(all(number(r[k]) for k in ('mean','min','max')) for r in pv_hour),missing_windows=12-len(pv_hour),zero_imputed=False)
        room_rows=data['measurements']['room'][3:]
        room_history=data['history']['room']
        held_count=0; invalid_count=0
        for i in range(12):
            a=epoch(bundle['start'])+300*i;b=a+300
            try:
                held=spans(room_history,a,b)
                if held and len(held)==1 and all(isfinite(float(v)) and -10<float(v)<45 for v in held):held_count+=1
                elif not held or any(not isfinite(float(v)) for v in held):invalid_count+=1
            except (ValueError,TypeError,OverflowError):invalid_count+=1
        out['room_statistics']=dict(expected_windows=12,numeric_windows=sum(number(z.get('mean')) for z in room_rows),held_recorder_windows=held_count,
                                    unavailable_or_gap_windows=invalid_count,imputed_windows=0,diagnostic_only=True,write_authorized=False)
        native_data=native(l,n,now);nr=native_data['rows'];out.update(native_verified=True,native_capture_id=native_data['capture_id'],native_session=native_data['session_id'],native_rows=len(nr),native_confirmed_rows=sum(x['valid'] is True for x in nr))
        # Never construct a new supervisor anchor from Recorder availability.
        sup=supervisor(bundle,proof,now);out['supervisor_coverage_confirmed']=sup
        # Keep legacy comparison separate. Missing rolling input is explicitly
        # unconfirmed, never relabelled as a successfully qualified rolling hour.
        out['power_check_mode']='rolling_300s'
        out['rolling_power_status']='unconfirmed'
        if sup:
            try:
                legacy_q=collect(bundle)
                out['legacy_energy_windows']=legacy_q['eligible_windows']
                rolling=rolling_bundle(c,bundle)
                rolling_q=collect(rolling)
                bundle=rolling
                energy_rows=rolling_q['rows']
                out['rolling_power_status']='verified'
                out.update(energy_windows=rolling_q['eligible_windows'],energy_direct_kwh=rolling_q['direct_meter_kwh'],selected_windows_cop=rolling_q['selected_windows_cop'],complete_hour_cop=rolling_q['hour_cop'],recorder_exclusions=rolling_q['excluded_reasons'])
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):
                out['rolling_power_status']='unconfirmed'
        rows=[];end=epoch(bundle['end']);room=ctx['room'];report=room.get('last_reported')
        try: rv=float(room['state'])
        except (TypeError,ValueError):rv=None
        try:
            candidates=room_candidates(c,bundle,ctx)
            out['room_archive_candidates']=sum(x['report'] is not None for x in candidates)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):
            candidates=[{'report':None}]*12
            out['room_archive_candidates']=0
        for i in range(12):
            a=end-3600+300*i;b=a+300
            ms={k:v[i+3] for k,v in data['measurements'].items() if k!='pv_w'}; hs=data['history']
            nrows=native_span(nr,a,b)
            target=ms['target']['mean']; rset=nrows[0]['target'] if nrows else None
            readback=bool(nrows and number(target) and abs(target-rset)<=.100001 and all(number(ms['target'][k]) for k in ('min','max')) and ms['target']['min']<=target+1e-6 and target<=ms['target']['max']+1e-6 and 0<=ms['target']['max']-ms['target']['min']<=.100001)
            # Native phase/owner is independently checked, not inferred from Hz.
            active=bool(nrows and spans(hs['co'],a,b)=={'on'} and spans(hs['pch'],a,b)=={'on'} and spans(hs['defrost'],a,b)=={'off'} and spans(hs['dhw'],a,b)=={'off'} and spans(hs['error'],a,b)=={'0'} and spans(hs['mode'],a,b)=={nrows[0]['preset']} and spans(hs['flimit'],a,b)=={'on' if nrows[0]['flimit'] else 'off'} and all(number(ms[k]['min']) and ms[k]['min']>=20 for k in ('fact','fset')))
            phase=observed_phase(nr,ms,hs,a,b,active,sup,bundle)
            if sup and phase=='unconfirmed':
                event=maintenance_event_for_window(maintenance_events,hs,a,b,now)
                if event is not None:
                    phase='maintenance_transition';active=False;maintenance_windows[i]=event
            observed.append(phase)
            candidate=candidates[i]['report']; report=candidate['reported_at'] if candidate else None
            rv=candidate['value_c'] if candidate else None
            room_states=spans(hs['room'],a,b);room_cont=False
            if sup and candidate and room_states and number(rv) and number(report) and a<report<=b:
                try:
                    guard=report-300
                    from datetime import timedelta
                    restarts=restart_intervals(bundle['supervisor_pages'],timestamp(iso(guard)),timestamp(iso(b)))
                    need(not any(epoch(x['start'])<b and (x.get('end') is None or epoch(x['end'])>=guard) for x in restarts),'room_archive_restart')
                    need(all(abs(float(x)-rv)<=.100001 for x in room_states),'room_archive_value')
                    room_cont=True
                except (ValueError,TypeError,KeyError,AttributeError,OverflowError): pass
            room_ok=bool(room_cont and number(ms['room']['mean']) and abs(rv-ms['room']['mean'])<=.100001)
            aux=bool(nrows and spans(hs['heater'],a,b)=={'off'} and spans(hs['airwell_mode'],a,b)=={'off'} and number(ms['airwell_w']['max']) and 0<=ms['airwell_w']['max']<=30)
            # No evidence for occupants/fireplace/residual heat or a physical
            # thermal scope exists in this version. Do not promote those flags.
            rows.append(dict(at=b,room=ms['room']['mean'],room_max=ms['room']['max'],two=ms['two']['mean'],twi=ms['twi']['mean'],native=target,outdoor=ms['outdoor']['mean'],band=None,owner='auto' if nrows else None,room_confirmed=room_ok,hardware_confirmed=bool(nrows),energy_confirmed=bool(out['rolling_power_status']=='verified' and rolling_q['rows'][i]['cop_eligible']),aux_clear=aux,gains_screened=False,defrost_recovered=False,active_co=active,native_target_confirmed=readback,room_source_id=MIDS['room'],outdoor_source_id=MIDS['outdoor'],outdoor_source_kind='curve_sensor',room_report_at=report,room_report_value=rv,room_available=room_cont,room_source_continuous=room_cont,room_report_basis='ha_last_reported',room_event_driven=True))
        out.update(active_co_windows=sum(r['active_co'] for r in rows),native_target_windows=sum(r['native_target_confirmed'] for r in rows),strict_room_windows=sum(r['room_confirmed'] for r in rows))
        # The real upper curve bound is not present in the collector. No guessed
        # operational limit; evaluate only with the explicit conservative bound
        # of the pinned evaluator (45 C) for research, all intervention flags false.
        comfort_rows,room_audit=room_event_evidence(c,bundle,data,rows,ctx,proof,now)
        out['room_event_evidence']=room_audit
        comfort=evaluate_comfort(bundle,comfort_rows,now,45.) if out['rolling_power_status']=='verified' else evaluate_comfort(None,None,now,None)
        comfort.pop('room_source_id',None);comfort.pop('outdoor_source_id',None)
        item=dict(bundle=bundle,rows=rows,scope_id=None,representative_room_confirmed=False,heat_scope_confirmed=False,storage_effect_screened=False,weather_conditions_screened=False)
        if sup:
            out['thermal_samples_shadow']=research_hour(c,n,bundle,data,nr,observed,room_audit)

        if archive_item is not None:archive_item.append(item)
        thermal=evaluate_model([item],now)
        out.update(comfort_curve_shadow=comfort,thermal_demand_shadow=thermal,
                   comfort_coordination=dict(version='0.1',**PASSIVE,status='hold',reason='native_stop_and_gain_context_unconfirmed',candidate_curve_c=None,hypothetical_curve_c=None),
                   reason='independent_supervisor_evidence_missing' if not sup else 'joined_observation_only',status='hold',gains_screened=False,thermal_scope_confirmed=False,external_shadow_as_of=now)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError) as e:
        # Only bounded, developer-authored error code or exception class.
        reason=str(e);out['reason']=reason if reason.isascii() and reason.replace('_','').isalnum() and len(reason)<=80 else type(e).__name__
    out['hold_blockers']=[]
    for field,ok in (('supervisor',out.get('supervisor_coverage_confirmed') is True),('rolling_energy',out.get('energy_windows')==12),('fresh_room',out.get('strict_room_windows')==12),('native_co',out.get('active_co_windows')==12),('native_target',out.get('native_target_windows')==12),('gains_screen',out.get('gains_screened') is True),('thermal_scope',out.get('thermal_scope_confirmed') is True)):
        if not ok: out['hold_blockers'].append(field)
    if 'comfort_curve_shadow' not in out:out['comfort_curve_shadow']=evaluate_comfort(None,None,now,None)
    if 'thermal_demand_shadow' not in out:out['thermal_demand_shadow']=evaluate_model([],now)
    out['diagnostic']=diagnostic_summary(out,observed,energy_rows)
    out['diagnostic']['room_statistics']=out.get('room_statistics',{})
    if out.get('rolling_power_status')=='verified' and out.get('supervisor_coverage_confirmed') is True:
        out['standby_liw']=standby_liw(bundle,observed,energy_rows)
        out['diagnostic']['standby_liw_verified_windows']=out['standby_liw']['verified_windows']
        out['diagnostic']['standby_liw_expected_windows']=out['standby_liw']['expected_windows']
        out['diagnostic']['standby_liw_kwh']=out['standby_liw']['standby_kwh']
        out['maintenance_liw']=maintenance_meter(bundle,observed,energy_rows,out['standby_liw'],maintenance_windows)
        out['diagnostic']['maintenance_liw_verified_windows']=out['maintenance_liw']['verified_windows']
        out['diagnostic']['maintenance_liw_expected_windows']=out['maintenance_liw']['expected_windows']
        out['diagnostic']['maintenance_liw_kwh']=out['maintenance_liw']['maintenance_kwh']
        out['diagnostic']['combined_meter_windows']=out['maintenance_liw']['combined_meter_windows']
        out['diagnostic']['combined_meter_hour_kwh']=out['maintenance_liw']['combined_meter_hour_kwh']
    return out


# Local observation/archival extension. No controls or remote writes.
import hashlib
import http.client
import os
import re
import socket
import sqlite3
import stat
import shutil
import zlib
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from adaptive.thermal_demand_shadow import block as thermal_block

ARCHIVE = Path('/config/haierpi_unified_hours')
CAP = 32 * 1024 * 1024
HOURS = 672
MAX_RAW = 512 * 1024
LOG_LIMIT = 4 * 1024 * 1024
LOG_URL = 'http://supervisor/host/logs/identifiers/hassio_supervisor'
LOG_LINE = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)) \S+ hassio_supervisor(?:\[\d+\])?: (.*)$')
CORE_TRANSITION = re.compile(r"\[supervisor\.homeassistant\.core\] Home Assistant Core state changed to APIState\(core_state='([^']+)'")
RESTART_MARKER = '[supervisor.docker.manager] Restarting homeassistant'

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def canonical(x):
    return json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def parse_journal(raw):
    need(isinstance(raw,bytes) and 0<len(raw)<=LOG_LIMIT and raw.endswith(b'\n'),'journal_body')
    records=[]
    for line in raw.decode('utf-8','strict').splitlines():
        match=LOG_LINE.fullmatch(line)
        if match:
            t=epoch(match[1]);msg=match[2]
            need(not records or t>=records[-1][0],'journal_clock_order')
            records.append((t,msg,line))
        else:
            # Unformatted continuations must not hide a transition or another
            # timestamped record (e.g. Docker fallback or unexpected identifier).
            need(bool(records) and not re.match(r'^\d{4}-\d\d-\d\d',line) and not CORE_TRANSITION.search(line) and RESTART_MARKER not in line,'journal_format')
    need(bool(records),'journal_empty')
    return records

class SupervisorUnixConnection(http.client.HTTPConnection):
    """Use the official Core-to-Supervisor socket, not a TCP bearer token."""
    def __init__(self,path):
        super().__init__('supervisor',timeout=7)
        self.path=path

    def connect(self):
        sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect(self.path)
        except BaseException:
            sock.close()
            raise
        self.sock=sock


def journal_response(r):
    cursor=r.headers.get('X-First-Cursor','')
    need(r.status==200 and r.headers.get_content_type()=='text/plain' and isinstance(cursor,str) and 0<len(cursor)<=2048,'journal_transport_unconfirmed')
    raw=r.read(LOG_LIMIT+1)
    need(0<len(raw)<=LOG_LIMIT,'journal_size')
    return raw,cursor


def local_log_read(lines):
    need(type(lines) is int and lines in (4000,16,2),'journal_lines')
    path='/host/logs/identifiers/hassio_supervisor?lines='+str(lines)+'&no_colors'
    unix=os.environ.get('SUPERVISOR_SOCKET')
    if unix:
        # The path is provided by Supervisor itself to the Core container.
        # No discovery of other sockets, authentication bypass, or TCP fallback
        # if the configured socket is present but fails.
        need(os.path.isabs(unix) and len(os.fsencode(unix))<=107 and stat.S_ISSOCK(os.stat(unix).st_mode),'supervisor_socket_unavailable')
        conn=SupervisorUnixConnection(unix)
        try:
            conn.request('GET',path,headers={'Accept':'text/x-log','Connection':'close'})
            with conn.getresponse() as r: raw,cursor=journal_response(r)
            return raw,cursor,'unix_socket'
        finally: conn.close()
    # Compatibility only for older Core environments without the socket.
    key=os.environ.get('SUPERVISOR_TOKEN','')
    need(bool(key),'supervisor_api_unavailable')
    op=build_opener(ProxyHandler({}),NoRedirect())
    req=Request('http://supervisor'+path,headers={'Authorization':'Bearer '+key,'Accept':'text/x-log'},method='GET')
    with op.open(req,timeout=7) as r: raw,cursor=journal_response(r)
    return raw,cursor,'legacy_tcp'


def local_proof(bundle,now,reader=local_log_read,*,clock=time.time,monotonic=time.monotonic,seed=None):
    """Verified journal snapshot, not an invented log heartbeat.

    Supervisor 2026.12.2's host journal endpoint returns the latest N records
    via a negative-offset range. Read the bounded unfiltered suffix and verify
    its complete tail against independent 16- and 2-record queries. A changing
    or truncated tail is not usable. The query horizon is distinct from the
    last actual record: reserve 30 seconds for journal ingestion, and never
    claim coverage beyond the worker's real start time. Every lifecycle event
    is projected from the real records. The original RUNNING-anchor and restart
    interval validator still decides whether the hour is usable.
    """
    begin=clock();mono=monotonic()
    need(number(now) and number(begin) and 0<=begin-now<=15,'journal_query_clock')
    raw,cursor,transport=reader(4000);records=parse_journal(raw)
    tail_raw,tail_cursor,tail_transport=reader(16);tail=parse_journal(tail_raw)
    last_raw,last_cursor,last_transport=reader(2);last=parse_journal(last_raw)
    finish=clock();elapsed=monotonic()-mono
    need(number(finish) and 0<=elapsed<=25 and 0<=finish-begin<=27 and abs((finish-begin)-elapsed)<=2,'journal_query_clock')
    need(transport in ('unix_socket','legacy_tcp') and transport==tail_transport==last_transport,'journal_transport_changed')
    need(all(isinstance(x,str) and 0<len(x)<=2048 for x in (cursor,tail_cursor,last_cursor)),'journal_cursor')
    need(1<=len(records)<=4000 and len(tail)==min(16,len(records)) and len(last)==min(2,len(records)),'journal_tail_count')
    need(records[-len(tail):]==tail and tail[-len(last):]==last,'journal_tail_mismatch')
    # Identical starting records must have identical real journal cursors.
    if len(records)==len(tail): need(cursor==tail_cursor,'journal_cursor_mismatch')
    if len(tail)==len(last): need(tail_cursor==last_cursor,'journal_cursor_mismatch')
    start,last_at=records[0][0],records[-1][0]
    need(last_at<=finish+1,'journal_future_record')
    # Two independent recent-tail confirmations establish the query's observed
    # horizon even when the journal has no new messages. Use the actual last
    # timestamp if it provides later evidence, not a synthetic event.
    observed_through=min(now,begin-30)
    end=min(now,max(last_at,observed_through))
    need(end-last_at<=1200,'journal_quiet_gap_limit')
    need(epoch(bundle['end'])<=end,'journal_coverage')
    events=[]
    for t,msg,_ in records:
        if t<=end and (CORE_TRANSITION.search(msg) or RESTART_MARKER in msg):
            need(len(msg)<=1024,'journal_transition_length')
            events.append(dict(time=iso(t),source='supervisor',message=msg))
    need(len(events)<=256,'journal_transition_limit')
    observation=dict(query_started_at=iso(begin),query_finished_at=iso(finish),last_record_at=iso(last_at),observed_through=iso(end),ingestion_guard_s=30,max_quiet_gap_s=1200,records_scanned=len(records),tail_records=len(tail),last_records=len(last),queries=3,transport=transport,cursor_sha256=hashlib.sha256(cursor.encode()).hexdigest(),tail_cursor_sha256=hashlib.sha256(tail_cursor.encode()).hexdigest(),last_cursor_sha256=hashlib.sha256(last_cursor.encode()).hexdigest())
    proof=dict(source='supervisor_complete_transition_projection_v1',complete=True,diagnostic_only=True,write_authorized=False,checked_at=iso(now),transport='local_supervisor_journal_snapshot_v2',observation=observation,pages=[dict(request=dict(source=['supervisor'],start_time=iso(start),end_time=iso(end)),response=dict(records=events,next_start_time=None))])
    if supervisor(bundle,proof,now): return proof
    if seed is not None:
        joined=join_supervisor(seed,proof,now)
        combined=dict(source='supervisor_complete_transition_projection_v1',complete=True,diagnostic_only=True,write_authorized=False,checked_at=iso(now),transport='local_supervisor_journal_overlap_v1',observation=observation,pages=joined,seed=seed,local=proof)
        need(supervisor(bundle,combined,now),'journal_overlap_running_anchor_missing')
        return combined
    raise ValueError('journal_running_anchor_missing')


def auto_proof(c,proof,now,reader=local_log_read):
    # Existing verified MCP projection remains the independent fallback.
    try:
        bundle,_,_,_=collection(c,now)
        if supervisor(bundle,proof,now): return proof,'external_projection',dict(status='ok',reason='verified_external_projection')
        local=local_proof(bundle,now,reader,seed=proof)
        obs=local['observation']
        return local,'local_journal_'+obs['transport'],dict(status='ok',reason='verified_journal_overlap' if local.get('transport')=='local_supervisor_journal_overlap_v1' else 'verified_journal_snapshot',**{k:v for k,v in obs.items() if not k.endswith('_sha256')})
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,UnicodeError,http.client.HTTPException) as exc:
        reason=str(exc)
        # Never publish exception text from sockets or HTTP responses.
        if not (type(exc) is ValueError and reason.isascii() and reason.startswith(('journal_','collector_','supervisor_')) and reason.replace('_','').isalnum() and len(reason)<=80): reason=type(exc).__name__
        return proof,'coverage_unconfirmed',dict(status='hold',reason=reason)


def private_db(directory):
    directory=Path(directory)
    need(directory.parent.is_dir() and not directory.is_symlink(),'archive_path')
    directory.mkdir(mode=0o700,exist_ok=True)
    st=directory.stat();need(stat.S_ISDIR(st.st_mode) and not st.st_mode&0o077 and st.st_uid==os.geteuid(),'archive_directory_not_private')
    path=directory/'hours.sqlite3'
    for p in (path,path.with_name(path.name+'-journal'),path.with_name(path.name+'-wal'),path.with_name(path.name+'-shm')):
        need(not p.is_symlink(),'archive_symlink')
        if p.exists():
            st=p.stat();need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and not st.st_mode&0o077 and st.st_uid==os.geteuid(),'archive_file_not_private')
    need(shutil.disk_usage(directory).free>=2*CAP,'archive_disk_reserve')
    # A private directory and pre-created private regular file; no permissive
    # file even if the caller's umask differs.
    if not path.exists():
        try: os.close(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600))
        except FileExistsError: pass
    db=sqlite3.connect(path,timeout=2)
    try:
        db.execute('PRAGMA journal_mode=DELETE');db.execute('PRAGMA synchronous=FULL')
        size=db.execute('PRAGMA page_size').fetchone()[0]
        need(db.execute('PRAGMA max_page_count='+str(CAP//size)).fetchone()[0]*size<=CAP,'archive_size_cap')
        db.execute('CREATE TABLE IF NOT EXISTS hours (end INTEGER PRIMARY KEY, score TEXT NOT NULL, accepted INTEGER NOT NULL CHECK(accepted IN (0,1)), reason TEXT NOT NULL, sha TEXT NOT NULL, payload BLOB NOT NULL)')
        return db
    except BaseException:
        db.close();raise

def archive_hour(out,item,c,l,n,proof,now,directory=ARCHIVE):
    """One independent hour ending at a UTC boundary. Preserve rejected evidence;
    fit only on items revalidated by thermal_block. No overlapping training.
    Keep the strongest whole capture, never combine fields from different ones.
    """
    report=dict(status='hold',reason='no_complete_hour_yet',stored_hours=0,accepted_hours=0,retention_days=28,write_authorized=False,diagnostic_only=True)
    db=None
    try:
        db=private_db(directory)
        with db:
            db.execute('DELETE FROM hours WHERE end<? OR end>?',(int(now)-28*86400,int(now)))
            end=out.get('window_end')
            if item is not None and number(end) and end%3600==0 and 0<=now-end<=600 and out.get('collector_verified') is True and out.get('native_verified') is True:
                need(epoch(item['bundle']['end'])==end and epoch(item['bundle']['start'])==end-3600,'archive_hour_boundary')
                accepted=False
                reason='thermal_evidence_unqualified'
                try:
                    thermal_block(item);accepted=True;reason='qualified'
                except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError) as e:
                    reason=str(e)[:160]
                payload=dict(item=item,collector=c,legacy=l,native=n,supervisor=proof,capture=out.get('collector_capture'),native_capture=out.get('native_capture_id'),accepted=accepted,reason=reason)
                raw=canonical(payload);need(len(raw)<=MAX_RAW,'archive_payload_limit')
                packed=zlib.compress(raw,6);digest=hashlib.sha256(raw).hexdigest()
                score=(int(accepted),int(out.get('supervisor_coverage_confirmed') is True),int(out.get('energy_windows') or 0),int(out.get('active_co_windows') or 0),int(out.get('native_target_windows') or 0),int(out.get('strict_room_windows') or 0))
                prior=db.execute('SELECT score,accepted FROM hours WHERE end=?',(int(end),)).fetchone()
                if prior is None or score>tuple(json.loads(prior[0])):
                    db.execute('INSERT INTO hours VALUES(?,?,?,?,?,?) ON CONFLICT(end) DO UPDATE SET score=excluded.score,accepted=excluded.accepted,reason=excluded.reason,sha=excluded.sha,payload=excluded.payload',(int(end),json.dumps(score),int(accepted),reason,digest,packed))
                report.update(last_candidate_end=end,last_candidate_accepted=accepted,last_candidate_reason=reason)
            db.execute('DELETE FROM hours WHERE end IN (SELECT end FROM hours ORDER BY end DESC LIMIT -1 OFFSET ?)',(HOURS,))
        total,accepted=db.execute('SELECT count(*),coalesce(sum(accepted),0) FROM hours').fetchone()
        report.update(status='ok',reason='archive_ready',stored_hours=total,accepted_hours=accepted,bytes=db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0])
        # Counts overlap. Read existing quality scores without changing qualification.
        counts=dict(supervisor=0,energy=0,active_co=0,native_target=0,strict_room=0,all_five=0)
        for (encoded,) in db.execute('SELECT score FROM hours WHERE accepted=0'):
            score=json.loads(encoded)
            if not isinstance(score,list) or len(score)!=6 or not all(type(v) is int for v in score):continue
            checks=[v==want for v,want in zip(score[1:],(1,12,12,12,12))]
            for key,passed in zip(counts,checks+[all(checks)]):counts[key]+=int(passed)
        report['rejected_hours_passing_each_check']=counts
        try:report['research_replay']=research_archive(db)
        except (sqlite3.Error,ValueError,KeyError,AttributeError,TypeError,OverflowError,IndexError):
            report['research_replay']=dict(status='hold',reason='cache_unverified',**PASSIVE)
        report['scope_inputs_missing']=['representative_room','heat_scope','storage_effect','weather','gains','start_temperature']
        items=[]
        for end,digest,payload in db.execute('SELECT end,sha,payload FROM hours WHERE accepted=1 ORDER BY end'):
            dec=zlib.decompressobj();raw=dec.decompress(payload,MAX_RAW+1)
            need(len(raw)<=MAX_RAW and dec.eof and not dec.unused_data and not dec.unconsumed_tail and hashlib.sha256(raw).hexdigest()==digest,'archive_integrity')
            value=json.loads(raw);need(value['accepted'] is True and epoch(value['item']['bundle']['end'])==end,'archive_contract')
            thermal_block(value['item']);items.append(value['item'])
        if items:
            model=evaluate_model(items,now)
            # Archived model may be fitted, but a live scenario cannot be
            # asserted unless matched to current qualified comfort evidence.
            if not (out.get('strict_room_windows')==12 and out.get('active_co_windows')==12 and model.get('window_end')==out.get('window_end') and item is not None and items[-1]==item):
                model.update(predictions=[],holding_heat_kw=None);model.pop('scenario',None)
            out['thermal_demand_shadow']=model
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,sqlite3.Error,zlib.error) as e:
        report.update(status='hold',reason='archive_'+type(e).__name__)
    finally:
        if db is not None:db.close()
    return report


def main():
    # Match the microsecond precision of checked_at, including overlap checks.
    now=epoch(iso(time.time()))
    try:
        need(len(sys.argv)==5,'argument_count')
        c,l,n,proof=(decode(x) for x in sys.argv[1:])
        proof,transport,supervisor_check=auto_proof(c,proof,now)
        items=[];out=evaluate(c,l,n,proof,now,archive_item=items,maintenance_events=load_maintenance_events())
        out['supervisor_transport']=transport if out.get('supervisor_coverage_confirmed') is True else 'coverage_unconfirmed'
        out['supervisor_check']=supervisor_check
        out['thermal_hour_archive']=archive_hour(out,items[0] if items else None,c,l,n,proof,now)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):out=dict(version=VERSION,revision=REVISION,**PASSIVE,status='hold',reason='input_decode_failed',as_of=now)
    print(json.dumps(out,ensure_ascii=True,separators=(',',':'),allow_nan=False))


if __name__=='__main__':main()

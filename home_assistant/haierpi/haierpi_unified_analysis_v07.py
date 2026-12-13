#!/usr/bin/env python3
# Unified live analysis v0.7.0. Reviewed pure modules packaged losslessly.
# v0.7.2: local Supervisor GET and private bounded diagnostic archive only.
import base64 as _b64, lzma as _lzma, json as _json, hashlib as _hash, sys as _sys, types as _types
_sys.dont_write_bytecode=True
_PAYLOAD=(
    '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'
)
_RAW=_lzma.decompress(_b64.b64decode(_PAYLOAD,validate=True),memlimit=128*1024*1024)
if _hash.sha256(_RAW).hexdigest()!='f722cf9c5bf67f2bb66b927c8f5dbf70e097b711fb80c616be5c64b656239b3e':raise RuntimeError('reviewed modules hash mismatch')
_SOURCES=_json.loads(_RAW)
_PINS={'native_provenance': 'ad6d1a0439defa3ce9947599a3d373aa3a2b67c268570be5518d16e21fe73deb', 'provenance_export': '21cd1db7a769bf4e36e4883303617335df48fca1690d8ab09816b9aafebeb28e', 'recorder_quality': '45e5e44b65f7b2eb958193bdd1f6836339ff3df9223d3e8b0d1ccd3131558718', 'recorder_collector': '4f40f65ff811f67d1e65bcdd8935aed1a4ea2fb2a65b52f1b9d56255e1e8c716', 'comfort_curve_shadow': '5159106e6bec3fba6a0d4b4bc15926fe73f6f1188676c1dcbf31cea69b753485', 'unified_comfort_shadow': '89c520c22af45b77a88d47280a5eb00ea8b29c5c12c02dd45ea60da9173d70c8', 'thermal_demand_shadow': 'a67a612a8fc1e97f76afd37baf65285757cdcfa7e69d7a92478670f0a2aae914', 'unified_report_comfort': 'e3b21e667e1f226da1c85bd47100172a27a04abb301071eaf900ff81b6d19297'}
_PACKAGE=_types.ModuleType('adaptive');_PACKAGE.__path__=[];_sys.modules['adaptive']=_PACKAGE
for _name in ('native_provenance', 'provenance_export', 'recorder_quality', 'recorder_collector', 'comfort_curve_shadow', 'unified_comfort_shadow', 'thermal_demand_shadow', 'unified_report_comfort'):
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
from adaptive.unified_comfort_shadow import evaluate_comfort
from adaptive.thermal_demand_shadow import evaluate_model

VERSION='0.7.2'
REVISION='pv_optional_v1_supervisor_snapshot_v2_room_event_v1'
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
            if optional_pv: need(len(r)<=15,'collector_pv_count')
            elif kind!='history': need(len(r)==15,'collector_statistics_count')
            parsed=[]
            previous_start=None
            for i,z in enumerate(r):
                need(isinstance(z,list) and len(z)==len(cols) and all(number(t) for t in z[:2]) and end-4500<=z[0]<z[1]<=end,'collector_row')
                if kind!='history':
                    if optional_pv:
                        # PV may stop reporting after sunset or during an outage.
                        # Preserve the actual sparse series; do not infer zero.
                        need((z[0]-(end-4500))%300==0 and z[1]==z[0]+300 and (previous_start is None or z[0]>previous_start),'collector_pv_grid')
                        previous_start=z[0]
                    else:
                        need(z[0]==end-4500+300*i and z[1]==z[0]+300,'collector_grid')
                    need(all(v is None or number(v) for v in z[2:]),'collector_number')
                else: need(isinstance(z[2],str),'collector_history_state')
                parsed.append(dict(start=iso(z[0]),end=iso(z[1]),**dict(zip(cols[2:],z[2:]))))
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
                        need(number(r.get('room')) and abs(r['room']-value)<=.100001,'room_event_mean_mismatch')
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
            obs=proof['observation']; checked=epoch(proof['checked_at']); begin=epoch(obs['query_started_at']); finish=epoch(obs['query_finished_at']); last=epoch(obs['last_record_at']); covered=epoch(obs['observed_through'])
            need(len(pages)==1 and obs.get('queries')==3 and obs.get('ingestion_guard_s')==30 and obs.get('max_quiet_gap_s')==1200 and obs.get('transport') in ('unix_socket','legacy_tcp'),'supervisor_snapshot_contract')
            count=obs['records_scanned'];need(type(count) is int and 1<=count<=4000 and obs['tail_records']==min(16,count) and obs['last_records']==min(2,count),'supervisor_snapshot_counts')
            need(0<=begin-checked<=15 and 0<=finish-begin<=27 and last<=finish+1 and covered==min(checked,max(last,min(checked,begin-30))) and covered-last<=1200 and epoch(pages[0]['request']['end_time'])==covered,'supervisor_snapshot_horizon')
            need(all(isinstance(obs.get(k),str) and len(obs[k])==64 and all(ch in '0123456789abcdef' for ch in obs[k]) for k in ('cursor_sha256','tail_cursor_sha256','last_cursor_sha256')),'supervisor_snapshot_cursors')
        warm=timestamp(bundle['start']); from datetime import timedelta
        warm-=timedelta(minutes=10)
        restart_intervals(pages,warm,timestamp(bundle['end']))
        bundle['supervisor_pages']=pages
        return True
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return False


def evaluate(c,l,n,proof,now,*,archive_item=None):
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
        native_data=native(l,n,now);nr=native_data['rows'];out.update(native_verified=True,native_capture_id=native_data['capture_id'],native_session=native_data['session_id'],native_rows=len(nr),native_confirmed_rows=sum(x['valid'] is True for x in nr))
        # Never construct a new supervisor anchor from Recorder availability.
        sup=supervisor(bundle,proof,now);out['supervisor_coverage_confirmed']=sup
        rows=[];end=epoch(bundle['end']);room=ctx['room'];report=room.get('last_reported')
        try: rv=float(room['state'])
        except (TypeError,ValueError):rv=None
        for i in range(12):
            a=end-3600+300*i;b=a+300
            ms={k:v[i+3] for k,v in data['measurements'].items() if k!='pv_w'}; hs=data['history']
            nrows=native_span(nr,a,b)
            target=ms['target']['mean']; rset=nrows[0]['target'] if nrows else None
            readback=bool(nrows and number(target) and abs(target-rset)<=.100001 and all(number(ms['target'][k]) for k in ('min','max')) and ms['target']['min']<=target+1e-6 and target<=ms['target']['max']+1e-6 and 0<=ms['target']['max']-ms['target']['min']<=.100001)
            # Native phase/owner is independently checked, not inferred from Hz.
            active=bool(nrows and spans(hs['co'],a,b)=={'on'} and spans(hs['pch'],a,b)=={'on'} and spans(hs['defrost'],a,b)=={'off'} and spans(hs['dhw'],a,b)=={'off'} and spans(hs['error'],a,b)=={'0'} and spans(hs['mode'],a,b)=={nrows[0]['preset']} and spans(hs['flimit'],a,b)=={'on' if nrows[0]['flimit'] else 'off'} and all(number(ms[k]['min']) and ms[k]['min']>=20 for k in ('fact','fset')))
            room_states=spans(hs['room'],a,b); room_cont=bool(sup and room_states and number(rv) and number(report) and end-4500<=report<=b and spans(hs['room'],report,b))
            room_ok=bool(room_cont and a<report<=b and number(ms['room']['mean']) and abs(rv-ms['room']['mean'])<=.100001)
            aux=bool(nrows and spans(hs['heater'],a,b)=={'off'} and spans(hs['airwell_mode'],a,b)=={'off'} and number(ms['airwell_w']['max']) and 0<=ms['airwell_w']['max']<=30)
            # No evidence for occupants/fireplace/residual heat or a physical
            # thermal scope exists in this version. Do not promote those flags.
            rows.append(dict(at=b,room=ms['room']['mean'],room_max=ms['room']['max'],two=ms['two']['mean'],twi=ms['twi']['mean'],native=target,outdoor=ms['outdoor']['mean'],band=None,owner='auto' if nrows else None,room_confirmed=room_ok,hardware_confirmed=bool(nrows),energy_confirmed=True,aux_clear=aux,gains_screened=False,defrost_recovered=False,active_co=active,native_target_confirmed=readback,room_source_id=MIDS['room'],outdoor_source_id=MIDS['outdoor'],outdoor_source_kind='curve_sensor',room_report_at=report,room_report_value=rv,room_available=room_cont,room_source_continuous=room_cont,room_report_basis='ha_last_reported',room_event_driven=True))
        out.update(active_co_windows=sum(r['active_co'] for r in rows),native_target_windows=sum(r['native_target_confirmed'] for r in rows),strict_room_windows=sum(r['room_confirmed'] for r in rows))
        if sup:
            q=collect(bundle);out.update(energy_windows=q['eligible_windows'],energy_direct_kwh=q['direct_meter_kwh'],selected_windows_cop=q['selected_windows_cop'],complete_hour_cop=q['hour_cop'],recorder_exclusions=q['excluded_reasons'])
        # The real upper curve bound is not present in the collector. No guessed
        # operational limit; evaluate only with the explicit conservative bound
        # of the pinned evaluator (45 C) for research, all intervention flags false.
        comfort_rows,room_audit=room_event_evidence(c,bundle,data,rows,ctx,proof,now)
        out['room_event_evidence']=room_audit
        comfort=evaluate_comfort(bundle,comfort_rows,now,45.)
        comfort.pop('room_source_id',None);comfort.pop('outdoor_source_id',None)
        item=dict(bundle=bundle,rows=rows,scope_id=None,representative_room_confirmed=False,heat_scope_confirmed=False,storage_effect_screened=False,weather_conditions_screened=False)
        if archive_item is not None:archive_item.append(item)
        thermal=evaluate_model([item],now)
        out.update(comfort_curve_shadow=comfort,thermal_demand_shadow=thermal,
                   comfort_coordination=dict(version='0.1',**PASSIVE,status='hold',reason='native_stop_and_gain_context_unconfirmed',candidate_curve_c=None,hypothetical_curve_c=None),
                   reason='independent_supervisor_evidence_missing' if not sup else 'joined_observation_only',status='hold',gains_screened=False,thermal_scope_confirmed=False,external_shadow_as_of=now)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError) as e:
        # Only bounded, developer-authored error code or exception class.
        reason=str(e);out['reason']=reason if reason.isascii() and reason.replace('_','').isalnum() and len(reason)<=80 else type(e).__name__
    if 'comfort_curve_shadow' not in out:out['comfort_curve_shadow']=evaluate_comfort(None,None,now,None)
    if 'thermal_demand_shadow' not in out:out['thermal_demand_shadow']=evaluate_model([],now)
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


def local_proof(bundle,now,reader=local_log_read,*,clock=time.time,monotonic=time.monotonic):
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
    need(start<=epoch(bundle['start'])-600 and epoch(bundle['end'])<=end,'journal_coverage')
    events=[]
    for t,msg,_ in records:
        if t<=end and (CORE_TRANSITION.search(msg) or RESTART_MARKER in msg):
            need(len(msg)<=1024,'journal_transition_length')
            events.append(dict(time=iso(t),source='supervisor',message=msg))
    need(len(events)<=256,'journal_transition_limit')
    observation=dict(query_started_at=iso(begin),query_finished_at=iso(finish),last_record_at=iso(last_at),observed_through=iso(end),ingestion_guard_s=30,max_quiet_gap_s=1200,records_scanned=len(records),tail_records=len(tail),last_records=len(last),queries=3,transport=transport,cursor_sha256=hashlib.sha256(cursor.encode()).hexdigest(),tail_cursor_sha256=hashlib.sha256(tail_cursor.encode()).hexdigest(),last_cursor_sha256=hashlib.sha256(last_cursor.encode()).hexdigest())
    proof=dict(source='supervisor_complete_transition_projection_v1',complete=True,diagnostic_only=True,write_authorized=False,checked_at=iso(now),transport='local_supervisor_journal_snapshot_v2',observation=observation,pages=[dict(request=dict(source=['supervisor'],start_time=iso(start),end_time=iso(end)),response=dict(records=events,next_start_time=None))])
    need(supervisor(bundle,proof,now),'journal_running_anchor_missing')
    return proof


def auto_proof(c,proof,now,reader=local_log_read):
    # Existing verified MCP projection remains the independent fallback.
    try:
        bundle,_,_,_=collection(c,now)
        if supervisor(bundle,proof,now): return proof,'external_projection',dict(status='ok',reason='verified_external_projection')
        local=local_proof(bundle,now,reader)
        obs=local['observation']
        return local,'local_journal_'+obs['transport'],dict(status='ok',reason='verified_journal_snapshot',**{k:v for k,v in obs.items() if not k.endswith('_sha256')})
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
    now=time.time()
    try:
        need(len(sys.argv)==5,'argument_count')
        c,l,n,proof=(decode(x) for x in sys.argv[1:])
        proof,transport,supervisor_check=auto_proof(c,proof,now)
        items=[];out=evaluate(c,l,n,proof,now,archive_item=items)
        out['supervisor_transport']=transport if out.get('supervisor_coverage_confirmed') is True else 'coverage_unconfirmed'
        out['supervisor_check']=supervisor_check
        out['thermal_hour_archive']=archive_hour(out,items[0] if items else None,c,l,n,proof,now)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):out=dict(version=VERSION,revision=REVISION,**PASSIVE,status='hold',reason='input_decode_failed',as_of=now)
    print(json.dumps(out,ensure_ascii=True,separators=(',',':'),allow_nan=False))


if __name__=='__main__':main()

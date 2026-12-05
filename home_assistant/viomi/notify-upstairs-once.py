#!/usr/bin/env python3
"""Arm a single HA phone notification for the next Viomi upstairs run."""
import json
import os
import time
import urllib.request
import urllib.error

ID='viomi_upstairs_once'
ALIAS='Viomi pietro - jednorazowe powiadomienie'
PHONE='notify.mobile_app_2510era8bg'
VAC='vacuum.viomi_v8_local'
HISTORY='sensor.viomi_v8_local_cleaning_history'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
def main():
    token=os.environ.get('SUPERVISOR_TOKEN') or os.environ.get('HA_TOKEN')
    if not token: raise SystemExit('Brak dostepu do API HA')
    base='http://supervisor/core/api' if os.environ.get('SUPERVISOR_TOKEN') else 'http://homeassistant:8123/api'
    opener=urllib.request.build_opener(NoRedirect())
    def api(path,body=None):
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
        req=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
        with opener.open(req,timeout=60) as f: return f.read()
    services=json.loads(api('/services'))
    if not any(d['domain']=='notify' and PHONE.split('.',1)[1] in d['services'] for d in services):
        raise SystemExit('Brak powiadomien na telefon')
    sensor=json.loads(api('/states/'+HISTORY))
    if not isinstance(sensor['attributes'].get('journal'),dict):
        raise SystemExit('Brak historii sprzatan')
    arm=int(time.time())
    template="""{% set j=state_attr('sensor.viomi_v8_local_cleaning_history','journal') or {} %}
{% set h=j.get('history',[]) %}
{% set r=h[0] if h else {} %}
{% set end=r.get('end_at',0)|float(0) %}
{{ end >= ARM and as_timestamp(now())-end >= 60
   and r.get('result') in ['idle','docked','error','docked_after_offline']
   and j.get('active') is none
   and states('vacuum.viomi_v8_local') in ['idle','docked','error']
   and as_timestamp(now())-as_timestamp(states.vacuum.viomi_v8_local.last_changed,0)>=60 }}""".replace('ARM',str(arm))
    message="""{% set j=state_attr('sensor.viomi_v8_local_cleaning_history','journal') or {} %}
{% set r=j.get('history',[{}])[0] %}
{% if r.get('result')=='error' or is_state('vacuum.viomi_v8_local','error') %}
Viomi przerwal sprzatanie pietra: {{ r.get('error') or state_attr('vacuum.viomi_v8_local','error_message') or 'sprawdz robota' }}.
{% else %}
Viomi skonczyl lub zatrzymal sprzatanie pietra. Mozesz sprawdzic robota.
{% endif %}
Czas: {{r.get('minutes') or 0}} min, powierzchnia: {{r.get('area') or 0}} m²."""
    cfg={'alias':ALIAS,'description':'Jednorazowy sygnal dla nastepnego sprzatania pietra, bez wymogu ladowarki. Idle nie rozroznia pauzy i zakonczenia.',
         'mode':'single','triggers':[{'trigger':'time_pattern','seconds':'/30'}],
         'conditions':[{'condition':'template','value_template':template}],
         'actions':[{'action':PHONE,'data':{'title':'Viomi - pietro','message':message,'data':{'priority':'high','ttl':0,'channel':'Viomi','importance':'high','tag':'viomi-upstairs-once'}}},
                    {'action':'automation.turn_off','target':{'entity_id':'{{ this.entity_id }}'},'data':{'stop_actions':False}}]}
    # Validate the condition template before touching the automation.
    api('/template',{'template':template})
    api('/config/automation/config/'+ID,cfg)
    # Verify an actual entity, not just a successful YAML save.
    for _ in range(12):
        entities=json.loads(api('/states'))
        hits=[e for e in entities if e['entity_id'].startswith('automation.') and
              (e['attributes'].get('id')==ID or e['attributes'].get('friendly_name')==ALIAS)]
        if len(hits)==1:
            eid=hits[0]['entity_id']
            api('/services/automation/turn_on',{'entity_id':eid})
            if json.loads(api('/states/'+eid))['state']=='on':
                print('SUCCESS: uzbrojone powiadomienie na telefon,',eid)
                return
        time.sleep(2)
    raise SystemExit('Automatyzacja zapisana, ale nie potwierdzono jej zaladowania w HA')
if __name__=='__main__':
    try: main()
    except urllib.error.HTTPError as e: raise SystemExit('HA API HTTP '+str(e.code)+': '+e.reason) from None

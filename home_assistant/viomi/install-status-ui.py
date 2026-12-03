#!/usr/bin/env python3
"""Polish Viomi status and consumables labels without replacing the dashboard."""
import argparse, copy, json, os, tempfile, time, urllib.request
from pathlib import Path

HELPER = "https://raw.githubusercontent.com/petec999/home-iot-telemetry/626ae2ed0814cd77bfc86e7a2e741ba9db8aff0f/home_assistant/add-haierpi-views.py"
MARK = "VIOMI_LAST_STATUS_CARD_V1"
CARD = {"type":"markdown","title":"Stan odkurzacza","content":"<!-- VIOMI_LAST_STATUS_CARD_V1 -->\n{% set e = 'sensor.viomi_v8_local_last_status' %}\n{% set s = states(e) %}\n{% set online = states('vacuum.viomi_v8_local') not in ['unknown','unavailable'] %}\n{% set labels = {'cleaning':'Sprzątanie','returning':'Powrót do bazy','docked':'W bazie','idle':'Gotowy','paused':'Pauza','error':'Błąd'} %}\n{% macro value(key, unit='') -%}\n{% set v = state_attr(e,key) -%}\n{{ ((v|string)|replace('.',',') ~ unit) if v is not none else 'Brak danych' }}\n{%- endmacro %}\n{% if s in ['unknown','unavailable'] %}\nBrak zapamiętanego odczytu.\n{% else %}\n{% if not online %}\n**Brak połączenia – ostatni znany stan**\n{% endif %}\n**{{ labels.get(s,s) }}{% if s == 'docked' and state_attr(e,'charging') in ['on', true] %} – ładowanie{% endif %}**\n\nBateria: **{{ value('battery_level','%') }}**\n\n{% if s in ['cleaning','paused','returning'] %}\n**Bieżące sprzątanie**\n{% else %}\n**Ostatnie sprzątanie**\n{% endif %}\n\n{{ value('cleaned_area',' m²') }} · {{ value('cleaning_time',' min') }}\n\n{% set msg = state_attr(e,'error_message') %}\n{% set code = state_attr(e,'error_code') %}\n{% if msg == 'Brak błędu' and s != 'error' %}\nBrak błędów.\n{% elif msg and msg != 'Brak błędu' %}\n**Błąd: {{ msg }}{% if code is not none %} (kod {{ code }}){% endif %}**\n{% elif s == 'error' %}\n**Błąd robota{% if code is not none %} (kod {{ code }}){% endif %}**\n{% else %}\nInformacja o błędach niedostępna.\n{% endif %}\n{% if state_attr(e,'error_hint') and s == 'error' %}\n\n{{ state_attr(e,'error_hint') }}\n{% endif %}\n{% if online %}\n{% set mop = state_attr('vacuum.viomi_v8_local','mop_attached') %}\nMop: {{ 'zamontowany' if mop in ['on',true] else 'niezamontowany' if mop in ['off',false] else 'brak danych' }}\n{% endif %}\n{% set t = state_attr(e,'last_data_at') %}\n\n<small>Odczyt HA: {{ as_local(as_datetime(t)).strftime('%d.%m.%Y %H:%M:%S') if t else 'brak danych' }}</small>\n{% endif %}"}
MOP = "sensor.viomi_v8_local_mop_remaining_percentage"
EXPLANATION = "Szacowana żywotność według liczników godzin, nie pomiar rzeczywistego zużycia. Nakładka mopująca: nominalnie 180 h; procent oznacza pozostałą żywotność, a nie poziom wody ani obecność mopa."

def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)

def transform(original):
    out = copy.deepcopy(original)
    views = [v for v in out.get("views",[]) if v.get("path")=="odkurzacz"]
    if len(views)!=1 or "VIOMI_DASHBOARD_V1" not in json.dumps(views[0]):
        raise RuntimeError("Managed Odkurzacz view not found")
    nodes = list(walk(views[0]))
    hits = [n for n in nodes if n.get("type")=="markdown" and MARK in n.get("content","")]
    if len(hits)!=1:
        raise RuntimeError("Expected exactly one existing last-status card")
    hits[0]["title"] = CARD["title"]
    hits[0]["content"] = CARD["content"]
    gauge_count=0
    for n in nodes:
        if n.get("type")=="gauge" and n.get("entity")==MOP:
            n["name"]="Żywotność nakładki mopa"
            gauge_count+=1
        if n.get("type")=="markdown" and n.get("title")=="Eksploatacja":
            n["content"]=EXPLANATION
        if n.get("entity")=="sensor.viomi_v8_local_mop_used" and n.get("name"):
            n["name"]="Nakładka mopa – przepracowano"
        if n.get("entity")=="sensor.viomi_v8_local_mop_remaining" and n.get("name"):
            n["name"]="Nakładka mopa – pozostało godzin"
    if not gauge_count:
        print("NOTICE: no existing mop gauge found; status card still updated")
    return out

def write_atomic(path, data):
    mode=path.stat().st_mode & 0o777 if path.exists() else 0o600
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f: f.write(data)
        os.chmod(tmp,mode)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def self_test():
    original={"views":[{"path":"odkurzacz","cards":[{"type":"markdown","content":"VIOMI_DASHBOARD_V1"},{"type":"markdown","title":"Old","content":MARK},{"type":"markdown","title":"Historia sprzątań","content":"VIOMI_CLEANING_HISTORY_CARD_V1"},{"type":"grid","cards":[{"type":"gauge","entity":MOP,"name":"Mop"}]},{"type":"markdown","title":"Eksploatacja","content":"Old"}]},{"path":"other","cards":[]}]}
    new=transform(original)
    assert new["views"][0]["cards"][1]==CARD
    assert new["views"][0]["cards"][2]==original["views"][0]["cards"][2]
    assert new["views"][0]["cards"][3]["cards"][0]["name"]=="Żywotność nakładki mopa"
    assert new["views"][1]==original["views"][1]
    assert transform(new)==new
    assert original["views"][0]["cards"][1]["title"]=="Old"
    print("SELFTEST OK: status, mop, history preservation, idempotency")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--apply",action="store_true")
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--dashboard")
    args=p.parse_args()
    self_test()
    if args.self_test: return
    token=os.environ.get("SUPERVISOR_TOKEN")
    if not token: raise RuntimeError("Run in Home Assistant Terminal")
    with urllib.request.urlopen(HELPER,timeout=25) as f: source=f.read(200000)
    scope={"__name__":"helper"};exec(compile(source,HELPER,"exec"),scope)
    ws=scope["WS"]("supervisor",80,"/core/websocket")
    try:
        if ws.recv().get("type")!="auth_required":raise RuntimeError("Unexpected handshake")
        ws.send({"type":"auth","access_token":token})
        if ws.recv().get("type")!="auth_ok":raise RuntimeError("Authentication failed")
        kw={"url_path":args.dashboard} if args.dashboard else {}
        original=ws.call("lovelace/config",force=True,**kw)
        out=transform(original)
        if not args.apply:
            print("Dry run: dashboard changes planned" if out!=original else "Already up to date")
            return
        if out!=original:
            path=Path("/config/lovelace-backups")/("before-viomi-status-ui-"+str(time.time_ns())+".json")
            path.parent.mkdir(exist_ok=True)
            write_atomic(path,json.dumps(original,ensure_ascii=False,indent=2))
            if ws.call("lovelace/config",force=True,**kw)!=original:raise RuntimeError("Dashboard changed concurrently")
            ws.call("lovelace/config/save",config=out,**kw)
            if ws.call("lovelace/config",force=True,**kw)!=out:raise RuntimeError("Dashboard verification failed")
            print("Backup:",path)
        print("SUCCESS: status and consumables labels updated; cleaning history untouched. Refresh dashboard.")
    finally:
        ws.close()

if __name__=="__main__":main()

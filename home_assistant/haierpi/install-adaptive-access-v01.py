#!/usr/bin/env python3
"""Add bounded Adaptive actions to HA, retaining the remote forced-command gate."""
import json, os, re, shlex, subprocess, tempfile
from pathlib import Path
from http.client import HTTPConnection

ROOT=Path('/config')
DEST=ROOT/'packages/haierpi_adaptive_access_v01.yaml'
P='haierpi_maintenance_adaptive_'
HOST='root@192.168.1.94'

def need(ok,msg):
    if not ok: raise RuntimeError(msg)

def transport():
    found=[]
    paths=[ROOT/'configuration.yaml',*sorted((ROOT/'packages').rglob('*.yaml'))]
    need(len(paths)<=1024,'too_many_yaml_files')
    for p in paths:
        if p==DEST or p.is_symlink() or not p.is_file():continue
        need(p.stat().st_size<=2*1024*1024,'oversized_yaml')
        lines=p.read_text(encoding='utf-8-sig').splitlines()
        for i,line in enumerate(lines):
            m=re.fullmatch(r'(\s*)'+P+r'info:\s*(.*?)\s*',line)
            if not m:continue
            v=m[2]
            if v in ('>','>-','>+','|','|-','|+'):
                more=[]
                for l in lines[i+1:]:
                    if not l.strip():continue
                    if len(l)-len(l.lstrip())<=len(m[1]):break
                    more.append(l.strip())
                v=' '.join(more)
            if v.startswith("'") and v.endswith("'"):v=v[1:-1].replace("''","'")
            elif v.startswith('"') and v.endswith('"'):v=json.loads(v)
            found.append((p,v))
    need(len(found)==1,'expected_one_existing_info_action')
    p,cmd=found[0];a=shlex.split(cmd)
    need(len(a)>=3 and a[0] in ('ssh','/usr/bin/ssh') and a[-2:]==[HOST,'adaptive-info'],'unsupported_info_transport')
    options={'batchmode','stricthostkeychecking','userknownhostsfile','globalknownhostsfile','connecttimeout','identitiesonly','loglevel','serveraliveinterval','serveralivecountmax','passwordauthentication','kbdinteractiveauthentication','numberofpasswordprompts','connectionattempts','preferredauthentications','requesttty','updatehostkeys'}
    fixed={'batchmode':'yes','stricthostkeychecking':'yes','identitiesonly':'yes','passwordauthentication':'no','kbdinteractiveauthentication':'no','requesttty':'no','preferredauthentications':'publickey'}
    seen={};i=1
    while i<len(a)-2:
        t=a[i];i+=1
        if t in ('-T','-n','-q','-4'):continue
        need(t in ('-o','-i','-p','-F') and i<len(a)-2,'unsupported_ssh_option')
        v=a[i];i+=1
        if t=='-i':need(re.fullmatch(r'/config/\.ssh/[A-Za-z0-9_.-]+',v) is not None,'identity_path')
        elif t=='-p':need(v=='22','unexpected_port')
        elif t=='-F':need(v=='/dev/null','unexpected_ssh_config')
        else:
            k,sep,val=v.partition('=');k=k.lower()
            need(sep and k in options and k not in seen,'unexpected_ssh_option')
            seen[k]=val
            if k in fixed:need(val.lower()==fixed[k],'unsafe_ssh_option')
            elif k in ('userknownhostsfile','globalknownhostsfile'):
                need(re.fullmatch(r'/config/\.ssh/[A-Za-z0-9_.-]+',val) is not None or (k=='globalknownhostsfile' and val=='/dev/null'),'host_key_path')
            else:need(re.fullmatch(r'[A-Za-z0-9_-]+',val) is not None,'invalid_ssh_option')
    need(seen.get('stricthostkeychecking','').lower()=='yes' and 'userknownhostsfile' in seen,'strict_host_pin_required')
    if 'batchmode' not in seen:a[1:1]=['-o','BatchMode=yes']
    return a[:-1],str(p.relative_to(ROOT))

def field(n,l,prefix=''):
    pattern='^'+prefix+'[a-f0-9]{'+str(l)+'}$'
    return "{{ "+n+" if "+n+" is defined and "+n+" is string and "+n+"|length == "+str(l+len(prefix))+" and ("+n+"|regex_match('"+pattern+"')) else 'INVALID' }}"

def render(argv):
    base=shlex.join(argv)
    cmds={
        P+'stage':base+' adaptive-stage '+field('commit',40)+' '+field('manifest_sha256',64),
        P+'apply':base+' adaptive-apply '+field('plan_id',32)+' '+field('digest',64)+' '+field('approval',16,'APPLY:'),
        P+'revert_stage':base+' adaptive-revert-stage '+field('plan_id',32),
    }
    out='# Managed HaierPi access v0.1. The existing remote gateway remains authoritative.\nshell_command:\n'
    for k,v in cmds.items():out+='  '+k+': '+json.dumps(v,ensure_ascii=True)+'\n'
    out+=r'''script:
  haierpi_maintenance_adaptive_queue:
    alias: HaierPi - approved adaptive update at natural idle
    mode: single
    max_exceeded: warning
    fields:
      plan_id:
        required: true
      digest:
        required: true
      approval:
        required: true
    sequence:
      - condition: template
        value_template: "{{ plan_id is string and plan_id|length == 32 and (plan_id|regex_match('^[a-f0-9]{32}$')) and digest is string and digest|length == 64 and (digest|regex_match('^[a-f0-9]{64}$')) and approval == ('APPLY:' ~ digest[:16]) }}"
      - repeat:
          count: 360
          sequence:
            - action: shell_command.haierpi_maintenance_adaptive_plan
              response_variable: hpi_raw
            - variables:
                hpi_plan: "{{ (hpi_raw.stdout|from_json(default={})) if hpi_raw.returncode == 0 else {} }}"
            - if:
                - condition: template
                  value_template: "{{ hpi_plan is not mapping or hpi_plan.get('digest') != digest or hpi_plan.get('immutable', {}).get('id') != plan_id }}"
              then:
                - stop: "HaierPi plan changed or unavailable; no further writes"
                  error: true
            - if:
                - condition: template
                  value_template: "{{ hpi_plan.get('state') == 'applied' }}"
              then:
                - stop: "HaierPi update applied"
            - if:
                - condition: template
                  value_template: "{{ hpi_plan.get('state') not in ['staged','queued','running'] }}"
              then:
                - stop: "HaierPi update not retryable; inspect exact remote state"
                  error: true
            - if:
                - condition: template
                  value_template: "{{ hpi_plan.get('state') == 'staged' }}"
              then:
                - action: shell_command.haierpi_maintenance_adaptive_apply
                  data:
                    plan_id: "{{ plan_id }}"
                    digest: "{{ digest }}"
                    approval: "{{ approval }}"
                  response_variable: hpi_apply_raw
                - variables:
                    hpi_apply: "{{ (hpi_apply_raw.stdout|from_json(default={})) if hpi_apply_raw.returncode == 0 else {} }}"
                - if:
                    - condition: template
                      value_template: "{{ hpi_apply is not mapping or hpi_apply.get('state') not in ['deferred','queued'] }}"
                  then:
                    - stop: "HaierPi gateway refused or failed; no further writes"
                      error: true
            - delay: "00:00:30"
      - stop: "Natural idle queue expired; inspect plan"
        error: true
'''
    return out.encode('utf-8')

def api(method,path,body=None):
    need(path in ('/states','/services','/services/shell_command/reload','/services/script/reload'),'api_path_denied')
    c=HTTPConnection('supervisor',timeout=25)
    try:
        c.request(method,'/core/api'+path,body=json.dumps(body) if body is not None else None,headers={'Authorization':'Bearer '+os.environ['SUPERVISOR_TOKEN'],'Content-Type':'application/json'})
        r=c.getresponse();data=r.read(8*1024*1024+1)
        need(r.status==200 and len(data)<=8*1024*1024,'ha_api_failed:'+path)
        return json.loads(data)
    finally:c.close()

def idle_scripts():
    need(not any(s.get('entity_id','').startswith('script.') and s.get('state')=='on' for s in api('GET','/states')),'active_script_reload_not_safe')

def activate():
    idle_scripts()
    api('POST','/services/shell_command/reload',{})
    api('POST','/services/script/reload',{})
    svc={x['domain']:x['services'] for x in api('GET','/services')}
    need(all(P+x in svc.get('shell_command',{}) for x in ('stage','apply','revert_stage')) and P+'queue' in svc.get('script',{}),'action_registration_failed')

def main():
    argv,origin=transport();raw=render(argv)
    need(DEST.parent.is_dir() and not DEST.parent.is_symlink() and not DEST.is_symlink(),'unsafe_destination')
    idle_scripts()
    existed=DEST.exists()
    if existed:
        need(DEST.is_file() and DEST.read_bytes()==raw,'destination_conflict')
    else:
        with tempfile.NamedTemporaryFile(dir=DEST.parent,prefix='.hpi-access-',delete=False) as f:
            tmp=Path(f.name);f.write(raw);os.fchmod(f.fileno(),0o644);f.flush();os.fsync(f.fileno())
        try:os.link(tmp,DEST)
        finally:tmp.unlink(missing_ok=True)
    activated=False
    try:
        check=subprocess.run(['ha','core','check'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=140)
        need(check.returncode==0,'ha_core_check_failed')
        idle_scripts()
        activated=True
        activate()
    except Exception:
        if not existed and DEST.is_file() and not DEST.is_symlink() and DEST.read_bytes()==raw:
            DEST.unlink()
            if activated:
                api('POST','/services/shell_command/reload',{})
                idle_scripts()
                api('POST','/services/script/reload',{})
        raise
    print(json.dumps({'state':'installed','transport_source':origin,'package':str(DEST),'new_actions':[P+'stage',P+'apply',P+'revert_stage','script.'+P+'queue'],'ha_core_check':'pass','core_restarted':False,'haierpi_restarted':False,'staged_plan_unchanged':True,'queue_started':False}))

if __name__=='__main__':main()

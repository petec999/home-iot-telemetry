"""Strict command policy. No shell, no interpolation, no destructive commands."""
import os
import re
import shlex
from pathlib import Path

HA = {('core','info'),('core','stats'),('core','check'),
      ('supervisor','info'),('host','info'),('os','info'),
      ('addons','list'),('backups','list'),('network','info'),
      ('resolution','info')}
LIMIT = 384

class Denied(ValueError):
    pass

def safe_path(p):
    roots=('/config','/media','/share')
    if not any(p==root or p.startswith(root+'/') for root in roots):
        raise Denied('Allowed paths begin /config, /media or /share')
    raw=Path(p)
    if not raw.is_absolute() or '..' in raw.parts or any(q in ('.storage','.ssh','.gnupg','.git','ssl','secrets.yaml','secrets.yml','auth','credentials','tokens') for q in raw.parts):
        raise Denied('Protected path')
    if any(q.lower().endswith(('.key','.pem','.p12','.pfx','.db','.sqlite')) for q in raw.parts):
        raise Denied('Protected file type')
    # Add-on mounts may be symlinks (e.g. /config -> /homeassistant).
    # Compare canonical targets against canonical roots, never raw root strings.
    resolved=raw.resolve(strict=False)
    canonical_roots=[Path(root).resolve(strict=False) for root in roots]
    if any(root==Path('/') for root in canonical_roots) or not any(resolved==root or resolved.is_relative_to(root) for root in canonical_roots):
        raise Denied('Path escapes allowed folders')
    if '.storage' in resolved.parts or '.ssh' in resolved.parts or 'secrets.yaml' in resolved.parts:
        raise Denied('Protected resolved path')
    return str(raw)

def validate(command):
    if not isinstance(command,str) or not 1<=len(command)<=LIMIT or any(ord(c)<32 or ord(c)==127 for c in command):
        raise Denied('Invalid command text')
    try:
        v=shlex.split(command,posix=True)
    except ValueError as exc:
        raise Denied('Command parse error') from exc
    if not v or len(v)>8:
        raise Denied('Too many arguments')
    if v[0]=='ha' and len(v)==3 and tuple(v[1:]) in HA:
        return {'command':v,'timeout':180 if v[1:]==['core','check'] else 45}
    if v==['uptime'] or v==['date'] or v==['date','-Iseconds'] or v==['df','-h'] or v==['df','-h','/config'] or v==['df','-h','/media']:
        return {'command':v,'timeout':15}
    if v==['ps','-eo','pid,comm']:
        return {'command':v,'timeout':15}
    if v[0]=='ls' and 2<=len(v)<=3 and (len(v)==2 or v[1] in ('-l','-a','-la','-al','-lh','-lah')):
        safe_path(v[-1]); return {'command':v,'timeout':20}
    if v[0] in ('stat','sha256sum') and len(v)==2:
        safe_path(v[1]); return {'command':v,'timeout':20}
    if v[0]=='du' and len(v)==3 and v[1]=='-sh':
        safe_path(v[2]); return {'command':v,'timeout':30}
    if v[0]=='git' and len(v)>=5 and v[1]=='-C':
        root=safe_path(v[2])
        if not root.startswith(('/config/projects/','/config/viomi-', '/config/ha_maintenance_bridge/')):
            raise Denied('Git repo is outside project directories')
        if v[3:]==['status','--short'] or v[3:]==['diff','--stat'] or v[3:]==['log','-5','--oneline']:
            return {'command':v,'timeout':30}
    raise Denied('Command not in diagnostic allowlist')

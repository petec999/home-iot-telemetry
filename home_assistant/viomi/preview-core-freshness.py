#!/usr/bin/env python3
"""Prepare a review-only coordinator patch; never install or contact the robot.

Usage: --self-test, or SOURCE [--output NEW_FILE]. No output means unified diff.
The source must be the current household xiaomi_viomi coordinator, not an installer.
The generated candidate needs review and HA/robot validation before deployment.
"""
import argparse
import ast
import difflib
from pathlib import Path

MARK = '# VIOMI_CORE_FRESHNESS_V1'
DECODE = '        data=decode(raw)\n'
CHECK = '        if data["activity"] is None or data["battery_level"] is None:\n'
RETURN = '        return data\n'
FRESH = '''        # VIOMI_CORE_FRESHNESS_V1: publish a successful core read even if values are unchanged.
        current={}
        for key in ("has_map","is_charge"):
            try:
                current.update(read_props(self.device,(key,)))
            except READ_ERRORS:
                pass
        fresh=decode(current)
        data.update(has_map=fresh.get("has_map"),charging=fresh.get("charging"),
                    sampled_at=core_sampled_at)
'''


def transform(source):
    tree = ast.parse(source)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ViomiCoordinator']
    if len(classes) != 1:
        raise ValueError('Expected exactly one ViomiCoordinator')
    polls = [n for n in classes[0].body if isinstance(n, ast.FunctionDef) and n.name == '_poll']
    if len(polls) != 1:
        raise ValueError('Expected exactly one synchronous _poll')
    lines = source.splitlines(keepends=True)
    a, b = polls[0].lineno-1, polls[0].end_lineno
    old = ''.join(lines[a:b])
    if MARK in old:
        if FRESH not in old or '        core_sampled_at=time.time()\n' not in old:
            raise ValueError('Incomplete existing patch')
        return source
    if any(old.count(x) != 1 for x in (DECODE, CHECK, RETURN)):
        raise ValueError('Unrecognized poll layout; do not overwrite newer/custom code')
    if not old.rstrip().endswith('return data') or '        data.update(self.slow)' not in old:
        raise ValueError('Unexpected return or slow-data merge')
    new = old.replace(DECODE, DECODE+'        core_sampled_at=time.time()\n',1)
    new = new.replace(CHECK, '        if data["activity"] is None or data["battery_level"] is None or data.get("error_code") is None:\n',1)
    new = new.replace(RETURN, FRESH+RETURN,1)
    result = ''.join(lines[:a])+new+''.join(lines[b:])
    ast.parse(result)
    return result


def selftest():
    source = '''class ViomiCoordinator:
    def _poll(self):
        raw=read_props(self.device,("core",))
        data=decode(raw)
        if data["activity"] is None or data["battery_level"] is None:
            raise ValueError("Invalid core vacuum status")
        data.update(self.slow)
        return data
'''
    result=transform(source)
    assert transform(result)==result
    try:
        transform(source.replace('data=decode(raw)','data = decode(raw)'))
    except ValueError:
        pass
    else:
        raise AssertionError('unrecognized source accepted')
    class Clock:
        value=100
        def time(self):
            self.value+=1
            return self.value
    clock=Clock()
    current={'has_map':1,'is_charge':0}
    core={'activity':'docked','battery_level':100,'error_code':2105}
    def read_props(device, keys):
        if keys==('core',): return dict(core)
        if keys[0] not in current: raise OSError('not available')
        return {keys[0]:current[keys[0]]}
    def decode(raw):
        if 'activity' in raw: return dict(raw)
        return {'has_map':{0:'off',1:'on'}.get(raw.get('has_map')),
                'charging':{0:'on',1:'off'}.get(raw.get('is_charge'))}
    env={'time':clock,'read_props':read_props,'decode':decode,'READ_ERRORS':(OSError,)}
    exec(result,env)
    c=env['ViomiCoordinator'](); c.device=None; c.slow={'has_map':'off','charging':'off'}
    first=c._poll(); second=c._poll()
    assert second['sampled_at']>first['sampled_at']
    assert second['has_map']=='on' and second['charging']=='on'
    current.clear(); missing=c._poll()
    assert missing['has_map'] is None and missing['charging'] is None
    core['error_code']=None
    try:
        c._poll()
    except ValueError:
        pass
    else:
        raise AssertionError('invalid core accepted')
    print('PASS: unchanged polls, fresh flags, unknown flags, invalid core, idempotence, refusal')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path,nargs='?')
    p.add_argument('--output',type=Path)
    p.add_argument('--self-test',action='store_true')
    args=p.parse_args()
    if args.self_test:
        selftest(); return
    if args.source is None: p.error('SOURCE or --self-test required')
    source=args.source.read_text(encoding='utf-8')
    result=transform(source)
    if args.output:
        if args.output.resolve()==args.source.resolve() or Path('/config').resolve() in args.output.resolve().parents:
            p.error('output must be a separate review file outside /config')
        with args.output.open('x',encoding='utf-8') as f: f.write(result)
        print('Candidate written; not installed:',args.output)
    else:
        print(''.join(difflib.unified_diff(source.splitlines(True),result.splitlines(True),fromfile='current',tofile='candidate')),end='')


if __name__=='__main__':
    main()

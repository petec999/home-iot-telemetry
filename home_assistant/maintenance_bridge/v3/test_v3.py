import base64
import hashlib
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).parent
sys.path.insert(0,str(ROOT))
import operations as o

class OperationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.home=pathlib.Path(self.temp.name)/'config';self.home.mkdir()
        self.bridge=self.home/'ha_maintenance_bridge';self.bridge.mkdir(mode=0o700)
        self.plans=self.bridge/'plans';self.plans.mkdir(mode=0o700)
        self.folder=self.home/'custom_components'/'sample';self.folder.mkdir(parents=True)
        for k,v in {'CONFIG':self.home, 'BASE':self.bridge, 'PLANS':self.plans,
                    'WRITE_FOLDERS':(str(self.home/'custom_components'),str(self.home/'www')),
                    'WRITE_EXACT':{str(self.home/'configuration.yaml')}}.items():
            p=patch.object(o,k,v);p.start();self.addCleanup(p.stop)
        p=patch.object(o,'check_config',lambda:(0,'ok',''));p.start();self.addCleanup(p.stop)
    def inline(self,raw):
        return {'type':'inline','content_b64':base64.urlsafe_b64encode(raw).decode().rstrip('=')}
    def item(self,p,b,content):
        return {'path':str(p),'source':self.inline(content),
                'expected_sha256':o.sha(b) if b is not None else None}
    def apply(self,plan):
        return o.handle({'op':'apply','plan_id':plan['plan_id'],'digest':plan['digest'],
                         'approval':plan['approval_to_apply']})
    def rollback(self,plan):
        state=o.handle({'op':'inspect','plan_id':plan['plan_id']})
        return o.handle({'op':'rollback','plan_id':plan['plan_id'],'digest':plan['digest'],
                         'approval':state['approval_to_rollback']})
    def test_stage_apply_rollback_multiple_files(self):
        a=self.folder/'entry.py';b=self.folder/'model.json'
        a.write_bytes(b'old=1\n');a.chmod(0o640)
        plan=o.handle({'op':'stage','note':'safe upgrade','files':[
            self.item(a,b'old=1\n',b'old=2\n'),self.item(b,None,b'{"new":true}\n')]})
        self.assertEqual('staged',plan['state']);self.assertEqual(b'old=1\n',a.read_bytes());self.assertFalse(b.exists())
        info=self.apply(plan)
        self.assertEqual('applied',info['state']);self.assertEqual(b'old=2\n',a.read_bytes());self.assertTrue(b.exists())
        self.assertEqual(0o640,a.stat().st_mode & 0o777)
        r=self.rollback(plan)
        self.assertEqual('rolled_back',r['state']);self.assertEqual(b'old=1\n',a.read_bytes());self.assertFalse(b.exists())
    def test_symlinked_config_root_read_and_sha256(self):
        # Real HAOS Advanced SSH: /config -> /homeassistant. A protected nested
        # symlink must still be rejected. This tests the exact installer probe.
        base = pathlib.Path(self.temp.name)
        link = base / 'config-link'
        link.symlink_to(self.home, target_is_directory=True)
        target = link / 'configuration.yaml'
        actual = self.home / 'configuration.yaml'
        actual.write_text('default_config:\n')
        with patch.object(o, 'CONFIG', link), patch.object(o, 'WRITE_EXACT', {str(target)}):
            self.assertEqual(target, o.safe_target(str(target), for_write=False))
            result = o.handle({'op':'test', 'kind':'sha256', 'path':str(target)})
            self.assertEqual('done',result['state'])
            self.assertEqual(o.sha(b'default_config:\n'),result['sha256'])
            nested = self.home / 'custom_components'
            nested.mkdir(exist_ok=True)
            (nested/'unsafe').symlink_to(base, target_is_directory=True)
            with self.assertRaises(o.Denied):
                o.safe_target(str(link/'custom_components/unsafe/test.py'))

    def test_hash_mismatch(self):
        p=self.folder/'a.py';p.write_text('a=1\n')
        with self.assertRaisesRegex(o.Denied,'hash mismatch'):
            o.stage({'op':'stage','files':[self.item(p,b'wrong',b'a=2\n')]})
        plan=o.stage({'op':'stage','files':[self.item(p,b'a=1\n',b'a=2\n')]})
        p.write_text('someone_else=3\n')
        with self.assertRaisesRegex(o.Denied,'changed since staging'):
            self.apply(plan)
        self.assertEqual('someone_else=3\n',p.read_text())
    def test_reject_unsafe_names_and_symlinks(self):
        for name in ('secrets.yaml','token.json','passwords.txt','private.key','database.db'):
            with self.assertRaises(o.Denied):o.safe_target(str(self.folder/name))
        for path in (str(self.home/'..'/'outside.py'), '/etc/passwd',str(self.home/'ha_maintenance_bridge'/'runner.py')):
            with self.assertRaises(o.Denied):o.safe_target(path)
        (self.home/'www').symlink_to(self.folder)
        with self.assertRaises(o.Denied):o.safe_target(str(self.home/'www'/'test.js'))
    def test_invalid_source_and_syntax(self):
        p=self.folder/'a.py'
        with self.assertRaises(SyntaxError):o.stage({'op':'stage','files':[self.item(p,None,b'for notpython:') ]})
        bad={'type':'github','repo':'attacker/example','commit':'a'*40,'path':'x.py','sha256':'b'*64}
        with self.assertRaises(o.Denied):o.source_bytes(bad)
        with self.assertRaises(o.Denied):o.source_bytes({'type':'inline','content_b64':'###'})
    def test_apply_partial_failure_restores_old_files(self):
        a=self.folder/'a.py'; b=self.folder/'b.py'
        a.write_bytes(b'a=1\n');b.write_bytes(b'b=1\n')
        plan=o.stage({'op':'stage','files':[
            self.item(a,b'a=1\n',b'a=2\n'),self.item(b,b'b=1\n',b'b=2\n')]})
        original=o.atomic_write
        def fail_second(p,data,**kwargs):
            if p==b and data==b'b=2\n':raise OSError('synthetic disk error')
            return original(p,data,**kwargs)
        with patch.object(o,'atomic_write',fail_second):
            with self.assertRaises(OSError):self.apply(plan)
        self.assertEqual(b'a=1\n',a.read_bytes());self.assertEqual(b'b=1\n',b.read_bytes())
        self.assertEqual('failed',o.handle({'op':'inspect','plan_id':plan['plan_id']})['state'])
    def test_rollback_refuses_concurrent_edit(self):
        p=self.folder/'a.py';p.write_bytes(b'v=1\n')
        plan=o.stage({'op':'stage','files':[self.item(p,b'v=1\n',b'v=2\n')]})
        self.apply(plan)
        p.write_bytes(b'external=1\n')
        with self.assertRaisesRegex(o.Denied,'changed after apply'):
            self.rollback(plan)
        self.assertEqual(b'external=1\n',p.read_bytes())
    def test_read_redacts(self):
        p=self.folder/'mod.py';p.write_text('version=1\nsecret_key = "abc"\nname = "x"\n')
        r=o.handle({'op':'read','path':str(p),'start_line':1,'max_lines':3})
        self.assertEqual('[redacted sensitive line]',r['lines'][1]['text'])
        self.assertEqual(3,r['total_lines'])
    def test_rollback_failure_restores_forward_state(self):
        a=self.folder/'one.py';b=self.folder/'two.py'
        a.write_bytes(b'a=1\n');b.write_bytes(b'b=1\n')
        plan=o.stage({'op':'stage','files':[
            self.item(a,b'a=1\n',b'a=2\n'),self.item(b,b'b=1\n',b'b=2\n')]})
        self.apply(plan)
        original=o.atomic_write
        def fail_second(p,data,**kwargs):
            if p==b and data==b'b=1\n':raise OSError('synthetic rollback error')
            return original(p,data,**kwargs)
        with patch.object(o,'atomic_write',fail_second):
            with self.assertRaises(OSError):self.rollback(plan)
        self.assertEqual(b'a=2\n',a.read_bytes())
        self.assertEqual(b'b=2\n',b.read_bytes())
        self.assertEqual('applied',o.handle({'op':'inspect','plan_id':plan['plan_id']})['state'])
    def test_yaml_tags(self):
        p=self.home/'configuration.yaml'
        p.write_text('foo: old\n')
        with patch.dict(sys.modules,{},clear=False):
            verdict=o.syntax_check(str(p),b'homeassistant: !include sample.yaml\n')
        self.assertTrue('PASS' in verdict or 'unavailable' in verdict)
    def test_yaml_check_triggers(self):
        p=self.home/'configuration.yaml';p.write_text('foo: old\n')
        plan=o.stage({'op':'stage','files':[self.item(p,b'foo: old\n',b'foo: new\n')]})
        with patch.object(o,'check_config',lambda:(1,'','bad config')):
            with self.assertRaisesRegex(o.Denied,'configuration check failed'):
                self.apply(plan)
        self.assertEqual('foo: old\n',p.read_text())

class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec=importlib.util.spec_from_file_location('installer', ROOT/'install-v3.py')
        cls.inst=importlib.util.module_from_spec(spec);spec.loader.exec_module(cls.inst)
    def test_yaml_patch(self):
        self.inst.selftest()
    def test_bad_yaml_fails(self):
        with self.assertRaises(self.inst.InstallError): self.inst.patch_yaml(b'configuration.yaml: bad\n')

# Additional tests are appended to keep this module usable without HAOS.
class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.home=pathlib.Path(self.temp.name)/'config';self.home.mkdir()
        self.bridge=self.home/'ha_maintenance_bridge';self.bridge.mkdir()
        self.plans=self.bridge/'plans';self.plans.mkdir()
        self.reqs=self.bridge/'requests';self.reqs.mkdir()
        self.res=self.bridge/'results';self.res.mkdir()
        self.root=self.home/'custom_components'/'test';self.root.mkdir(parents=True)
        for k,v in {'CONFIG':self.home, 'BASE':self.bridge, 'PLANS':self.plans,
                    'WRITE_FOLDERS':(str(self.home/'custom_components'),), 'WRITE_EXACT':set()}.items():
            p=patch.object(o,k,v);p.start();self.addCleanup(p.stop)
        import submit,runner
        self.submit=submit;self.runner=runner
        for m in (submit,runner):
            for k,v in {'BASE':self.bridge,'REQ':self.reqs,'RES':self.res}.items():
                p=patch.object(m,k,v);p.start();self.addCleanup(p.stop)
    def test_roundtrip_manager(self):
        import threading, contextlib, io
        f=self.root/'safe.py';f.write_text('foo = 1\n')
        req={'op':'test','kind':'sha256','path':str(f)}
        packet=base64.urlsafe_b64encode(json.dumps(req).encode()).decode().rstrip('=')
        done=[]
        def process():
            for _ in range(100):
                waiting=list(self.reqs.glob('*.json'))
                if waiting:
                    self.runner.run_one(waiting[0]);done.append(1);return
                time.sleep(.01)
        thread=threading.Thread(target=process,daemon=True);thread.start()
        with patch.object(sys,'argv',['submit.py','--manage',packet]):
            out=__import__('io').StringIO()
            with __import__('contextlib').redirect_stdout(out):self.submit.main()
        thread.join(timeout=3)
        self.assertEqual([1],done)
        response=json.loads(out.getvalue());self.assertEqual('done',response['state'])
        self.assertEqual(o.sha(f.read_bytes()),response['sha256'])
    def test_roundtrip_manager_with_symlinked_config(self):
        # Reproduce the live Advanced SSH layout and run the actual submit/runner
        # queue route (the same operation used by install-v3.py preflight).
        import threading, contextlib, io
        real = self.home
        link = pathlib.Path(self.temp.name) / 'config-symlink'
        link.symlink_to(real, target_is_directory=True)
        target = link / 'configuration.yaml'
        (real / 'configuration.yaml').write_text('default_config:\n')
        req = {'op': 'test', 'kind': 'sha256', 'path': str(target)}
        packet = base64.urlsafe_b64encode(json.dumps(req, separators=(',', ':')).encode()).decode().rstrip('=')
        with patch.object(o, 'CONFIG', link), patch.object(o, 'WRITE_EXACT', {str(target)}):
            done = []
            def process():
                for _ in range(100):
                    waiting = list(self.reqs.glob('*.json'))
                    if waiting:
                        self.runner.run_one(waiting[0])
                        done.append(1)
                        return
                    time.sleep(.01)
            thread=threading.Thread(target=process,daemon=True);thread.start()
            output=io.StringIO()
            with patch.object(sys, 'argv', ['submit.py', '--manage', packet]):
                with contextlib.redirect_stdout(output):
                    self.submit.main()
            thread.join(timeout=3)
            self.assertEqual([1],done)
            response=json.loads(output.getvalue())
            self.assertEqual('done',response['state'],response)
            self.assertEqual('sha256',response['kind'])
            self.assertEqual(o.sha(b'default_config:\n'),response['sha256'])

    def test_roundtrip_diagnostic(self):
        r=self.runner
        rid='1'*32
        request={'id':rid,'created':time.time(),'kind':'command','command':['uptime'],'timeout':15}
        p=self.reqs/(rid+'.json');p.write_text(json.dumps(request))
        r.run_one(p)
        response=json.loads((self.res/(rid+'.json')).read_text())
        self.assertEqual('done',response['state'])
        self.assertEqual(0,response['returncode'])
    def test_bridge_never_executes_arbitrary_command(self):
        r=self.runner
        rid='2'*32
        request={'id':rid,'created':time.time(),'kind':'command','command':['sh','-c','id'],'timeout':15}
        p=self.reqs/(rid+'.json');p.write_text(json.dumps(request))
        r.run_one(p)
        self.assertEqual('rejected',json.loads((self.res/(rid+'.json')).read_text())['state'])

if __name__=='__main__':
    unittest.main(verbosity=2)

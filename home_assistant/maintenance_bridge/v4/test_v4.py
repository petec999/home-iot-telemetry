"""Offline tests: consent-scoped one-shot execution bridge. No HA connection."""
import base64
import hashlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT))
import operations
import approved_execution as exe

class ExecTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)/'bridge';self.base.mkdir()
        self.jobs=self.base/'exec-plans';self.jobs.mkdir(mode=0o700)
        self.work=Path(tmp.name)/'config';self.work.mkdir()
        p=patch.object(exe,'BASE',self.base);p.start();self.addCleanup(p.stop)
        p=patch.object(exe,'JOBS',self.jobs);p.start();self.addCleanup(p.stop)
        p=patch.object(exe,'workdir_value',lambda s:self.work.as_posix());p.start();self.addCleanup(p.stop)

    def b64(self,raw):return base64.urlsafe_b64encode(raw).decode().rstrip('=')
    def shell(self,code,**kw):
        return {'op':'prepare_exec','kind':'shell','reason':'One shot test', 'command':code, **kw}
    def python(self,script,**kw):
        return {'op':'prepare_exec','kind':'python','reason':'Python test','source':{'type':'inline','content_b64':self.b64(script)},**kw}
    def do(self,plan):
        return exe.handle({'op':'run_exec','execution_id':plan['id'],'digest':plan['digest'],'approval':plan['approval_to_run']})

    def test_shell_requires_exact_approval_and_single_use(self):
        plan=exe.handle(self.shell('printf approved'))
        self.assertEqual('prepared',plan['state'])
        self.assertTrue(plan['approval_to_run'].startswith('EXECUTE:'))
        with self.assertRaisesRegex(exe.Denied,'Approval'):
            exe.handle({'op':'run_exec','execution_id':plan['id'],'digest':plan['digest'],'approval':'EXECUTE:0000'})
        result=self.do(plan)
        self.assertEqual('done',result['state']);self.assertEqual('approved',result['result']['stdout'])
        self.assertEqual(0,result['result']['returncode'])
        with self.assertRaisesRegex(exe.Denied,'not pending'):
            self.do(plan)
        self.assertEqual('done',exe.handle({'op':'inspect_exec','execution_id':plan['id']})['state'])

    def test_python_inline_and_dependency(self):
        main=b'import helper\nprint(helper.VALUE)\n'
        helper=b'VALUE=81\n'
        plan=exe.prepare(self.python(main,entry='run.py',modules=[{'name':'helper.py','source':{'type':'inline','content_b64':self.b64(helper)}}]))
        self.assertEqual(2,len(plan['script_files']))
        result=self.do(plan)
        self.assertEqual('81\n',result['result']['stdout'])
        self.assertEqual('done',result['state'])
        self.assertFalse((self.work/'run.py').exists())

    def test_argv_without_shell(self):
        plan=exe.prepare({'op':'prepare_exec','kind':'argv','reason':'Argv test','argv':['python3','-c','print(42)']})
        self.assertEqual('42\n',self.do(plan)['result']['stdout'])

    def test_bad_python_syntax_refused_before_staging(self):
        with self.assertRaises(SyntaxError):exe.prepare(self.python(b'for bad'))
        self.assertEqual([],list(self.jobs.iterdir()))

    def test_script_tampering_refused(self):
        p=exe.prepare(self.python(b'print(4)\n'))
        (self.jobs/p['id']/'job.py').write_text('print(5)\n')
        with self.assertRaisesRegex(exe.Denied,'content modified'):
            self.do(p)
        self.assertEqual('prepared',exe.handle({'op':'inspect_exec','execution_id':p['id']})['state'])

    def test_manifest_digest_tamper_refused(self):
        p=exe.prepare(self.shell('printf ok'))
        path=self.jobs/p['id']/'manifest.json'
        m=json.loads(path.read_text());m['command']='rm -rf /';path.write_text(json.dumps(m))
        with self.assertRaisesRegex(exe.Denied,'digest mismatch'):
            self.do(p)

    def test_expired_plan_refused(self):
        p=exe.prepare(self.shell('true'))
        with patch.object(exe.time,'time',return_value=exe.time.time()+exe.VALID_AGE+30):
            with self.assertRaisesRegex(exe.Denied,'expired'):
                self.do(p)

    def test_nonzero_command_records_failed_and_cannot_replay(self):
        plan=exe.prepare(self.shell('exit 23'))
        r=self.do(plan);self.assertEqual('failed',r['state']);self.assertEqual(23,r['result']['returncode'])
        with self.assertRaises(exe.Denied):self.do(plan)

    def test_shell_timeout(self):
        p=exe.prepare(self.shell('sleep 2',timeout=1))
        r=self.do(p);self.assertEqual('failed',r['state']);self.assertEqual(124,r['result']['returncode'])

    def test_invalid_args_and_modules(self):
        for args in [['bad\nname'],[],['x']*33]:
            with self.assertRaises(exe.Denied):exe.prepare({'op':'prepare_exec','kind':'argv','reason':'No','argv':args})
        with self.assertRaises(exe.Denied):exe.prepare(self.python(b'print(1)\n',entry='../bad.py'))
        with self.assertRaises(exe.Denied):exe.prepare(self.python(b'print(1)\n',modules=[{'name':'job.py','source':{'type':'inline','content_b64':self.b64(b'print(2)')}}]))

    def test_source_pinned_fixture(self):
        fixture=b'print(8)\n';source={'type':'github','repo':'petec999/home-iot-telemetry','commit':'a'*40,'path':'example.py','sha256':hashlib.sha256(fixture).hexdigest()}
        with patch.object(operations,'source_bytes',lambda s:(fixture,'github@pinned')):
            p=exe.prepare({'op':'prepare_exec','kind':'python','reason':'Pinned','source':source})
        self.assertEqual('github@pinned',p['script_files'][0]['source'])
        self.assertEqual('8\n',self.do(p)['result']['stdout'])

    def test_stdout_is_bounded_even_for_large_output(self):
        plan=exe.prepare({'op':'prepare_exec','kind':'argv','reason':'Bounded output test',
                          'argv':['python3','-c','print("x" * 100000)']})
        result=self.do(plan)
        self.assertEqual('done',result['state'])
        self.assertEqual(32000,len(result['result']['stdout']))
        self.assertTrue(result['result']['truncated'])

    def test_full_submit_queue_roundtrip(self):
        # Use the actual v3 submit/runner machinery with the new management op.
        import contextlib, io, threading, time
        import submit,runner
        reqdir=self.base/'requests';resdir=self.base/'results';reqdir.mkdir();resdir.mkdir()
        patches=[]
        for module in (submit,runner):
            for k,v in {'BASE':self.base,'REQ':reqdir,'RES':resdir}.items():
                p=patch.object(module,k,v);p.start();patches.append(p)
        try:
            request={'op':'prepare_exec','kind':'argv','reason':'Queue test','argv':['python3','-c','print(18)']}
            data=self.b64(json.dumps(request).encode())
            def consume():
                for _ in range(500):
                    waiting=list(reqdir.glob('*.json'))
                    if waiting:
                        runner.run_one(waiting[0]);return
                    time.sleep(.01)
                raise AssertionError('No queued request')
            thread=threading.Thread(target=consume,daemon=True);thread.start()
            output=io.StringIO()
            with patch.object(sys,'argv',['submit.py','--manage',data]),contextlib.redirect_stdout(output):
                submit.main()
            thread.join(5)
            result=json.loads(output.getvalue())
            self.assertEqual('prepared',result['state'])
            self.assertEqual('argv',result['kind'])
        finally:
            for p in reversed(patches):p.stop()

    def test_reject_bogus_approval_or_unapproved_fields(self):
        with self.assertRaises(exe.Denied):exe.handle({'op':'prepare_exec','kind':'shell','reason':'bad','command':'echo ok','extra':'bad'})
        with self.assertRaises(exe.Denied):exe.handle({'op':'run_exec','execution_id':'x'*32,'digest':'0'*64,'approval':'foo','extra':'bad'})

if __name__=='__main__':unittest.main(verbosity=2)

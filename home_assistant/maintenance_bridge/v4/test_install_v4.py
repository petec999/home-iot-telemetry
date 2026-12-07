"""HA Maintenance Bridge v4 installer tests: safe upgrade + rollback, no network."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parent
SPEC=importlib.util.spec_from_file_location('install_v4',ROOT/'install-v4.py')
i=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(i)

class InstallerV4(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)/'ha_maintenance_bridge';self.base.mkdir()
        (self.base/'requests').mkdir()
        (self.base/'upgrade-backups').mkdir()
        self.old_dir=next(x for x in (ROOT.parent/'v3', ROOT.parent/'maintenance_bridge_v3') if x.is_dir())
        self.new_dir=ROOT
        for name in i.OLD:
            (self.base/name).write_bytes((self.old_dir/name).read_bytes())
        self.addCleanup(patch.stopall)
        patch.object(i,'BASE',self.base).start()
        patch.object(i,'download',lambda ref:{name:(self.new_dir/name).read_bytes() for name in i.NEW}).start()
        patch.object(i,'runner_pid',lambda v=None:1000).start()
        patch.object(i,'stop_runner',lambda v:None).start()
        patch.object(i,'start_runner',lambda v:None).start()
        patch.object(i,'smoke_tests',lambda:None).start()
        patch.dict(os.environ,{'SUPERVISOR_TOKEN':'fixture-not-real'}).start()

    def test_hashes_and_selftest(self):
        i.selftest()
        for name,h in i.NEW.items():self.assertEqual(h,i.sha((self.new_dir/name).read_bytes()))
        for name,h in i.OLD.items():self.assertEqual(h,i.sha((self.old_dir/name).read_bytes()))

    def test_upgrade_atomic_and_backup(self):
        i.install('a'*40)
        for name in i.NEW:
            self.assertEqual((self.new_dir/name).read_bytes(),(self.base/name).read_bytes())
        backup=list((self.base/'upgrade-backups').glob('*-v4'))
        self.assertEqual(1,len(backup))
        self.assertEqual((self.old_dir/'runner.py').read_bytes(),(backup[0]/'runner.py.bak').read_bytes())
        self.assertEqual((self.old_dir/'operations.py').read_bytes(),(backup[0]/'operations.py.bak').read_bytes())

    def test_failure_after_switch_rolls_back(self):
        with patch.object(i,'smoke_tests',side_effect=i.InstallError('simulated failed smoke')):
            with self.assertRaisesRegex(i.InstallError,'simulated failed smoke'):
                i.install('a'*40)
        self.assertFalse((self.base/'approved_execution.py').exists())
        for name in ('operations.py','runner.py'):
            self.assertEqual((self.old_dir/name).read_bytes(),(self.base/name).read_bytes())

    def test_refuse_modified_bridge_and_symlink(self):
        (self.base/'runner.py').write_text('external change')
        with self.assertRaisesRegex(i.InstallError,'Local v3 source differs'):
            i.install('a'*40)
        (self.base/'runner.py').unlink()
        (self.base/'runner.py').symlink_to(self.old_dir/'runner.py')
        with self.assertRaisesRegex(i.InstallError,'Symlink'):
            i.install('a'*40)

    def test_idempotent(self):
        i.install('a'*40)
        before=len(list((self.base/'upgrade-backups').glob('*-v4')))
        i.install('a'*40)
        self.assertEqual(before,len(list((self.base/'upgrade-backups').glob('*-v4'))))

if __name__=='__main__':unittest.main(verbosity=2)

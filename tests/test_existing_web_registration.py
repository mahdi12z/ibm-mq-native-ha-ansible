import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('register_remote',ROOT/'bin/register_remote.py')
reg=importlib.util.module_from_spec(spec)
spec.loader.exec_module(reg)


class Registration(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.directory=Path(d.name)
        self.args=SimpleNamespace(remote_dir=self.directory, ownership='a'*64,name='DEMO-remote',
                                  check_existing=False,managed_action='apply',bin_dir=self.directory)
        self.marker=self.directory/'.existing-web-registration.json'

    def test_preserve_preexisting(self):
        with patch.object(reg,'verify_existing',return_value=0), patch.object(reg,'register') as add:
            self.assertEqual(reg.managed_registration(self.args),0)
            add.assert_not_called()
        self.assertFalse(self.marker.exists())

    def test_absent_journal_before_add(self):
        def add(args):
            self.assertEqual(json.loads(self.marker.read_text())['registration_id'],'a'*64)
            return 0
        with patch.object(reg,'verify_existing',return_value=10), patch.object(reg,'register',side_effect=add):
            self.assertEqual(reg.managed_registration(self.args),0)
        self.assertEqual(self.marker.stat().st_mode & 0o777,0o600)

    def test_rollback_never_deletes_preexisting(self):
        self.args.managed_action='rollback'
        with patch.object(reg,'verify_existing',return_value=0), patch.object(reg.subprocess,'run') as delete:
            self.assertEqual(reg.managed_registration(self.args),0)
            delete.assert_not_called()

    def test_rollback_only_owned_target(self):
        with patch.object(reg,'verify_existing',return_value=10), patch.object(reg,'register',return_value=0):
            reg.managed_registration(self.args)
        self.args.managed_action='rollback'
        with patch.object(reg,'verify_existing',side_effect=[0,10]), patch.object(reg.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as delete:
            self.assertEqual(reg.managed_registration(self.args),0)
            self.assertEqual(delete.call_args.args[0][-3:],['-uniqueName','DEMO-remote','-d'])
        self.assertFalse(self.marker.exists())

    def test_conflict_and_foreign_marker_fail(self):
        with patch.object(reg,'verify_existing',return_value=5), patch.object(reg,'register') as add:
            self.assertEqual(reg.managed_registration(self.args),5)
            add.assert_not_called()
        self.marker.write_text('{}'); self.marker.chmod(0o600)
        with self.assertRaises(ValueError):
            reg.managed_registration(self.args)

    def test_interrupted_add_is_retryable(self):
        with patch.object(reg,'verify_existing',return_value=10), patch.object(reg,'register',return_value=4):
            self.assertEqual(reg.managed_registration(self.args),4)
        self.assertTrue(self.marker.exists())
        with patch.object(reg,'verify_existing',return_value=0), patch.object(reg,'register') as add:
            self.assertEqual(reg.managed_registration(self.args),0)
            add.assert_not_called()


if __name__=='__main__':
    unittest.main()

import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import tempfile
import subprocess
import test_bulk_qm
import late_application_run as runner

class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        batch=Path(self.tmp.name); (batch/'late-application-plans').mkdir(mode=0o700)
        self.a=SimpleNamespace(batch=batch,qm='FUTURE_42',application=batch/'approved.yml',days=365,ask_pass=True,ask_become_pass=True,client_csrs=batch,server_cert=batch,server_key=batch,client_cert=batch,client_key=batch)
        self.p={'fingerprint':'a'*64,'config':{'server_ca_sha256':'b'*64,'client_ca_sha256':'c'*64}}
        for name in ('approved','require_operation_lock','load_ca','sign'):
            m=patch.object(runner,name); self.addCleanup(m.stop); setattr(self,name,m.start())
        self.approved.return_value=self.p
        m=patch.object(runner.subprocess,'run'); self.addCleanup(m.stop); self.remote=m.start()
    def phases(self): return [c.args[0][2] for c in self.remote.call_args_list]
    def test_order_and_verified_resume(self):
        runner.run(self.a); self.assertEqual(self.phases(),['prepare','activate','verify'])
        self.remote.reset_mock(); runner.run(self.a); self.assertEqual(self.phases(),['verify']); self.sign.assert_called_once()
        self.assertEqual(self.remote.call_args.kwargs['pass_fds'],(8,))
    def test_sign_failure_stops_and_resume(self):
        self.sign.side_effect=ValueError('bad signature')
        with self.assertRaises(ValueError): runner.run(self.a)
        self.assertEqual(self.phases(),['prepare'])
        self.sign.side_effect=None; self.remote.reset_mock(); runner.run(self.a)
        self.assertEqual(self.phases(),['activate','verify'])
    def test_activation_failure_stops(self):
        self.remote.side_effect=[None,subprocess.CalledProcessError(1,'activate')]
        with self.assertRaises(subprocess.CalledProcessError): runner.run(self.a)
        self.assertEqual(self.phases(),['prepare','activate'])
        self.remote.side_effect=None; self.remote.reset_mock(); runner.run(self.a)
        self.assertEqual(self.phases(),['activate','verify'])
    def test_checkpoint_drift(self):
        runner.run(self.a); self.remote.reset_mock(); self.p['fingerprint']='d'*64
        with self.assertRaises(ValueError): runner.run(self.a)
        self.remote.assert_not_called()

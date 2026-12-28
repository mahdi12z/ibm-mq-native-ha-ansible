import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import subprocess
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
import late_remote_run as runner
from bulk_qm import write_exact


class RemoteRunner(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        d = Path(t.name)
        self.a = SimpleNamespace(inventory=d, add=d/'req.yml', application=d/'app.yml',
                                 web=d/'web.yml', ca_cert=d/'cert', ca_key=d/'key', days=90,
                                 ask_pass=True, ask_become_pass=True)
        write_exact(self.a.application, {'authorize_application':True})
        self.base = {'qm':{'name':'FUTURE_42'}, 'nodes':{'node-x':{},'node-y':{},'node-z':{}}}
        self.cfg = {'authorize_web':True,'node_client_sha256':{'node-x':'old'}}
        self.final = dict(self.cfg,node_client_sha256={'node-x':'new'})
        self.p = {'state_dir':str(d/'web'),'config':self.cfg}
        for name in ('require_operation_lock','inputs','web_identities','web_plan','validate_public_bundle','sign'):
            m=patch.object(runner,name); self.addCleanup(m.stop); setattr(self,name,m.start())
        self.inputs.return_value=(self.base,self.cfg,self.p)
        self.web_identities.return_value={'node-x':'bridge42'}
        self.web_plan.return_value=self.p
        self.sign.side_effect=self.issue
        m=patch.object(runner.subprocess,'run'); self.addCleanup(m.stop); self.remote=m.start()

    def issue(self,*args):
        d=Path(self.p['state_dir'])/'bundle'
        d.mkdir(mode=0o700,exist_ok=True)
        write_exact(d/'signing-result.json', {'config':self.final,'days':90,'identities':self.web_identities.return_value},as_json=True)
        return self.final

    def phases(self):
        return [(Path(c.args[0][1]).name,c.args[0][2]) for c in self.remote.call_args_list]

    def test_order_and_verified_resume(self):
        runner.run(self.a)
        self.assertEqual(self.phases(),[('add-qm-app.sh','verify'),('add-qm-web-pki.sh','prepare'),
                        ('add-qm-web-pki.sh','import'),('add-qm-web-pki.sh','verify')])
        self.remote.reset_mock(); runner.run(self.a)
        self.assertEqual(self.phases(),[('add-qm-app.sh','verify'),('add-qm-web-pki.sh','verify')])
        self.sign.assert_called_once()
        self.assertEqual(self.remote.call_args.kwargs['pass_fds'],(8,))

    def test_interrupted_import_is_never_replayed(self):
        self.remote.side_effect=[None,None,subprocess.CalledProcessError(1,'import')]
        with self.assertRaises(subprocess.CalledProcessError): runner.run(self.a)
        self.remote.side_effect=None; self.remote.reset_mock()
        runner.run(self.a)
        self.assertEqual(self.phases(),[('add-qm-app.sh','verify'),('add-qm-web-pki.sh','verify')])

    def test_failed_resume_verify_does_not_claim_success(self):
        self.remote.side_effect=[None,None,subprocess.CalledProcessError(1,'import')]
        with self.assertRaises(subprocess.CalledProcessError): runner.run(self.a)
        self.remote.side_effect=[None,subprocess.CalledProcessError(1,'verify')]
        with self.assertRaises(subprocess.CalledProcessError): runner.run(self.a)
        self.assertFalse((Path(self.p['state_dir'])/'runner/verified.json').exists())

    def test_signing_failure_stops_and_resume(self):
        self.sign.side_effect=ValueError('bad signing')
        with self.assertRaises(ValueError): runner.run(self.a)
        self.assertNotIn(('add-qm-web-pki.sh','import'),self.phases())
        self.sign.side_effect=self.issue
        self.remote.reset_mock(); runner.run(self.a)
        self.assertEqual(self.phases(),[('add-qm-app.sh','verify'),('add-qm-web-pki.sh','import'),('add-qm-web-pki.sh','verify')])

    def test_checkpoint_drift(self):
        runner.run(self.a)
        self.remote.reset_mock(); self.a.days=99
        with self.assertRaises(ValueError): runner.run(self.a)
        self.remote.assert_not_called()

    def test_jks_only_does_not_read_or_mutate_shared_web_or_cms(self):
        import io
        import json
        import add_qm_web_verify as verify
        config = {"channel_name":"WEB.FUTURE","issuer_cn":"Approved Root"}
        p = {"config":config,"base":self.base}
        argv = ["verify","--plan",json.dumps(p),"--node","node-x","--mq-bin","/opt/mqm/bin",
                "--mq-data-root","/var/mqm","--mq-installation","Installation1","--jks-only"]
        with patch.object(sys,"argv",argv), patch.object(sys,"stdin",SimpleNamespace(buffer=io.BytesIO(b"a"*64))), \
             patch.object(verify,"validate_runtime_paths",return_value=(Path("/opt/mqm/bin"),Path("/var/mqm"))), \
             patch.object(verify,"bridge_users",return_value={"node-x":"bridge42"}), \
             patch.object(verify,"run",return_value=b"bridge42"), \
             patch.object(verify,"verify_jks") as jks, patch.object(verify,"verify_cms") as cms, \
             patch.object(verify,"verify_properties") as props:
            verify.main()
            jks.assert_called_once()
            cms.assert_not_called()
            props.assert_not_called()

    def test_readback_is_separate_from_mutation(self):
        plays=yaml.safe_load((ROOT/'add-qm-web-pki.yml').read_text())
        tasks=plays[1]['tasks']
        imports=next(t for t in tasks if 'include_tasks' in str(t) and 'remote-receive.yml' in str(t))
        self.assertEqual(imports['when'],"web_pki_phase == 'import'")
        verify=next(t for t in tasks if '--jks-only' in str(t))
        self.assertTrue(verify['no_log'])
        self.assertFalse(verify['changed_when'])
        self.assertIn("'verify'", verify['when'])


if __name__ == '__main__': unittest.main()


class ApplicationLeafPaths(unittest.TestCase):
    def test_password_mode_has_no_client_leaf(self):
        self.assertEqual(runner.application_leaf_paths(Path('/signed'), {
            'authentication': 'os_password', 'clients': [{'name': 'appuser'}]}), [])

    def test_mtls_and_legacy_keep_client_leaves(self):
        for mode in ({}, {'authentication': 'mtls'}):
            self.assertEqual(runner.application_leaf_paths(Path('/signed'), dict(
                mode, clients=[{'name': 'appuser'}])), [Path('/signed/client-appuser.crt')])

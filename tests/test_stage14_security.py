"""Regression cases for Stage 14 fail-closed readback and input binding."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
import add_qm_web_verify as web
import late_remote_run as runner
import late_remote_batch as batch
from bulk_qm import private_file
from sign_add_qm import secure_file
import test_late_remote_run
import test_late_remote_batch


class InputBinding(unittest.TestCase):
    def setUp(self):
        # Reuse the representative controller fixture without inheriting tests.
        suite = test_late_remote_run.RemoteRunner()
        self.addCleanup(suite.doCleanups)
        suite.setUp()
        self.f = suite

    def test_signed_snapshot_changed_after_import_stops(self):
        f = self.f
        def child(*args, **kwargs):
            if args[0][2]=='import':
                (Path(f.p['state_dir'])/'runner/final-web.yml').write_text('drift: true\n')
        f.remote.side_effect=child
        with self.assertRaisesRegex(ValueError,'Signed Web snapshot drift'):
            runner.run(f.a)
        self.assertNotIn(('add-qm-web-pki.sh','verify'),f.phases())
        self.assertFalse((Path(f.p['state_dir'])/'runner/verified.json').exists())

    def test_approved_snapshot_changed_after_preparation_stops(self):
        f=self.f
        def child(*args, **kwargs):
            if args[0][2]=='prepare':
                (Path(f.p['state_dir'])/'runner/approved-web.yml').write_text('drift: true\n')
        f.remote.side_effect=child
        with self.assertRaisesRegex(ValueError,'Approved Web snapshot drift'):
            runner.run(f.a)
        f.sign.assert_not_called()

    def test_signed_bundle_manifest_changed_after_secure_stops_before_registration(self):
        f=self.f
        f.a.enroll=True
        f.a.authorize_tls_refresh=True
        def child(*args, **kwargs):
            if args[0][2]=='secure':
                (Path(f.p['state_dir'])/'bundle/signing-result.json').write_text('{}')
        f.remote.side_effect=child
        with self.assertRaisesRegex(ValueError,'Signed bundle drift'):
            runner.run(f.a)
        self.assertNotIn(('add-qm-web.sh','apply'),f.phases())
        self.assertFalse((Path(f.p['state_dir'])/'runner/enrollment/secured.json').exists())

    def test_batch_input_drift_stops_before_writes(self):
        f=self.f
        f.a.expected_inputs=(f.base, {'different':True}, f.p)
        with self.assertRaisesRegex(ValueError,'Batch approval drift'):
            runner.run(f.a)
        f.remote.assert_not_called()
        self.assertFalse(Path(f.p['state_dir']).exists())


class BatchTrust(unittest.TestCase):
    def setUp(self):
        f=test_late_remote_batch.Batch()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.manifest(f.cfg)
        self.f=f

    def test_reissued_ca_same_key_rejected(self):
        self.f.spki.side_effect=None
        self.f.spki.return_value='same-public-key'
        with self.assertRaisesRegex(ValueError,'CA reused'):
            batch.selection(self.f.a)

    def test_duplicate_pin_rejected(self):
        original=self.f.inputs.side_effect
        def cfg(a):
            b,c,p=original(a)
            return b,dict(c,remote_ca_sha256='same-pin'),p
        self.f.inputs.side_effect=cfg
        with self.assertRaisesRegex(ValueError,'CA reused'):
            batch.selection(self.f.a)


class Readback(unittest.TestCase):
    nodes=['node-a','node-b','node-c']
    def test_hardlinked_private_inputs_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'state'; f.write_text('fixture'); f.chmod(0o600)
            private_file(f); secure_file(f)
            os.link(f,Path(d)/'alias')
            for check in (private_file,secure_file):
                with self.assertRaises(ValueError): check(f)

    def test_duplicate_field_rejected(self):
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            web.fields('ROLE(Replica) ROLE(Active)')

    def test_inconsistent_peer_status_rejected(self):
        raw=('QMNAME(TEST_99) INSTANCE(node-a) ROLE(Active) QUORUM(3/3) INSYNC(yes)\n'
             +'\n'.join(f'INSTANCE({n}) ROLE({"Active" if n=="node-a" else "Replica"}) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)' for n in self.nodes))
        with patch.object(web,'MQ',Path('/opt/mqm/bin')),patch.object(web,'run',return_value=raw.encode()) as run:
            web.check_local_role('TEST_99','node-a','Active',self.nodes)
            for bad in (raw.replace('INSTANCE(node-c)','INSTANCE(node-b)'),
                        raw.replace('ROLE(Replica)','ROLE(Active)',1),
                        raw.replace('INSYNC(yes) BACKLOG','INSYNC(no) BACKLOG',1),
                        raw+'\n'+raw.splitlines()[0]):
                run.return_value=bad.encode()
                with self.assertRaises(ValueError):
                    web.check_local_role('TEST_99','node-a','Active',self.nodes)

    def test_unknown_cms_entry_stops_before_extract(self):
        listing=b'! site-ca\n! client-ca\n- qm-application\n! remote-ca\n! unapproved-root\n'
        with patch.object(web,'MQ',Path('/opt/mqm/bin')),patch.object(web,'private_file'),patch.object(web,'run',return_value=listing) as run:
            with self.assertRaises(ValueError): web.verify_cms(Path('/fixture'),{},'node-a')
            self.assertEqual(run.call_count,1)

    def test_excess_effective_authority_rejected(self):
        p={'base':{'qm':{'name':'TEST_99'}}}
        cfg={'channel_name':'CUSTOM.WEB','bridge_users':{'node-a':'bridge_a'}}
        with patch.object(web,'active_context',return_value=(Mock(),Mock(return_value='CHLAUTH(*) TYPE(ADDRESSMAP) ADDRESS(*) USERSRC(NOACCESS)'))),patch.object(web,'verify_channel'),patch.object(web,'verify_chlauth'),patch.object(web,'MQ',Path('/opt/mqm/bin')),patch.object(web,'run',return_value=b' inq\n setall\n dsp\n connect\n altusr\n chg\n'):
            with self.assertRaisesRegex(ValueError,'unsafe broad grant'): web.verify_active(p,cfg,'node-a',Path('/var/mqm'))

    def test_inherited_allow_rejected_even_without_new_metadata(self):
        p={'base':{'qm':{'name':'TEST_99'}}}
        cfg={'channel_name':'CUSTOM.WEB','bridge_users':{'node-a':'bridge_a'}}
        rules='CHLAUTH(*) TYPE(ADDRESSMAP) ADDRESS(*) USERSRC(NOACCESS)\nCHLAUTH(CUSTOM.*) TYPE(ADDRESSMAP) ADDRESS(*) USERSRC(MAP)'
        with patch.object(web,'active_context',return_value=(Mock(),Mock(return_value=rules))),patch.object(web,'verify_channel'),patch.object(web,'verify_chlauth'),patch.object(web,'run') as run:
            with self.assertRaisesRegex(ValueError,'Conflicting inherited'): web.verify_active(p,cfg,'node-a',Path('/var/mqm'))
            run.assert_not_called()

    def test_installed_verifier_no_security_cli(self):
        ordinary=subprocess.run([sys.executable,str(ROOT/'bin/add_qm_web_verify.py'),'--help'],capture_output=True,text=True,check=True)
        for flag in ('--cms-enroll','--authorize-active','--security-preflight'):
            self.assertNotIn(flag,ordinary.stdout)
        source=(ROOT/'bin/remote_identity.py').read_text()+'\n'+(ROOT/'bin/add_qm_web_verify.py').read_text()
        launcher='import sys; exec(compile(sys.argv.pop(1), "web-security", "exec"), {"__name__": "web_security_entry"})'
        explicit=subprocess.run([sys.executable,'-c',launcher,source,'--help'],capture_output=True,text=True,check=True)
        self.assertIn('--cms-enroll',explicit.stdout)
        self.assertIn('--authorize-active',explicit.stdout)


if __name__=='__main__': unittest.main()

import importlib.util
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

import yaml
from cryptography import x509
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
spec = importlib.util.spec_from_file_location(
    'prepare_existing', ROOT / 'bin/prepare-existing-qm-web.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PrepareTests(unittest.TestCase):
    def fixture(self, root, auth):
        nodes = {n: {} for n in ('node1', 'node2', 'node3')}
        def save(path, value):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(value))
            path.chmod(0o600)
        inv = root / 'inventory'
        save(inv / 'hosts.yml', {'all': {'vars': {'ansible_user': 'operator'},
                                       'children': {'mq_nodes': {'hosts': nodes}}}})
        save(inv / 'group_vars/all/site.yml', {
            'mq_queue_managers': [{'name': 'TESTQM'}],
            'remote_admin_identities': dict(zip(nodes, ['webone', 'webtwo', 'webthree']))})
        app = {'authentication': auth, 'channel': 'APP.SVRCONN', 'users': ['appuser']}
        policy = root / 'policy.yml'
        save(policy, {'queue_managers': {'TESTQM': {'application': app, 'web_channel': 'WEB.SVRCONN',
            'client_endpoints': {n: n + '.example.org' for n in nodes}}}})
        import json
        report = root / 'report.json'
        report.write_text(json.dumps({'queue_managers': {'TESTQM': {'ha': 'healthy',
            'web_registration': dict.fromkeys(nodes, 'missing'), 'web_source_state': dict.fromkeys(nodes, 'read'),
            'active_observation': {'channels': [{'CHANNEL': 'APP.SVRCONN', 'CHLTYPE': 'SVRCONN',
                'SSLCIPH': 'ANY_TLS12', 'SSLCAUTH': 'REQUIRED' if auth == 'mtls' else 'OPTIONAL'}],
                'qmgr': {'CHLAUTH': 'ENABLED'}, 'auth': {'AUTHTYPE': 'IDPWOS'},
                'rules': [{'CHLAUTH': 'APP.SVRCONN', 'TYPE': 'SSLPEERMAP' if auth == 'mtls' else 'USERMAP',
                           'MCAUSER': 'appuser', 'USERSRC': 'MAP', 'CLNTUSER': 'appuser',
                           'SSLPEER': 'CN=appuser'}]}}}}))
        roles = ('replication', 'application_server', 'application_client', 'remote_admin')
        ca = root / 'ca.yml'
        save(ca, {role: {'certificate': str(root / (role + '.pem')), 'sha256': 'a' * 64} for role in roles})
        public = root / 'public'
        public.mkdir(mode=0o700)
        out = root / 'out'
        out.mkdir(mode=0o700)
        vault = root / 'vault'
        vault.write_text('$ANSIBLE_VAULT;1.1;AES256\n')
        return SimpleNamespace(inventory=inv, policy=policy, report=report, ca_config=ca,
            schema=root / 'schema', vault=vault, output=out, public_certs=public,
            qm='TESTQM', allow_legacy_identities=False, approve_request=False)

    def test_both_auth_modes_and_refuse_existing_web(self):
        for auth in ('os_password', 'mtls'):
            with self.subTest(auth=auth), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                args = self.fixture(root, auth)
                now = datetime.now(timezone.utc)
                class Cert:
                    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'remote-ca')])
                    not_valid_before_utc = now - timedelta(days=1)
                    not_valid_after_utc = now + timedelta(days=1)
                    def __init__(self, path):
                        import hashlib
                        self.pin = (hashlib.sha256(path.name.encode()).hexdigest()
                                    if path.parent == args.public_certs else 'a' * 64)
                    def verify_directly_issued_by(self, ca):
                        pass
                with patch.object(mod, 'private_file'), patch.object(mod, 'private_dir'), \
                     patch.object(mod, 'public_file', side_effect=lambda p: p), \
                     patch.object(mod, 'read', side_effect=Cert), patch.object(mod, 'check_ca'), \
                     patch.object(mod, 'fingerprint', side_effect=lambda c: c.pin):
                    mod.prepare(args)
                    result = yaml.safe_load((args.output / 'TESTQM/app-contract.yml').read_text())
                    self.assertEqual(result['authentication'], auth)
                    self.assertFalse(yaml.safe_load((args.output / 'TESTQM/web-draft.yml').read_text())['authorize_registration'])
                    import json
                    report = json.loads(args.report.read_text())
                    report['queue_managers']['TESTQM']['web_registration']['node1'] = 'present'
                    args.report.write_text(json.dumps(report))
                    with self.assertRaises(ValueError):
                        mod.prepare(args)


if __name__ == '__main__':
    unittest.main()

"""Local PKI and guard tests. No MQ or SSH access is used."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]


class ExternalWebBootstrap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(ROOT / 'bin'))
        spec = importlib.util.spec_from_file_location('external_web_pki', ROOT / 'bin/external-web-pki.py')
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def test_wrappers_parse(self):
        for name in ('bootstrap-existing-web.sh', 'complete-existing-qm.sh'):
            subprocess.run(['bash', '-n', str(ROOT / 'bin' / name)], check=True)

    def test_build_validates_complete_draft(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            root.chmod(0o700)
            def save(path, data):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data)
                path.chmod(0o600)
            from pki_policy import fingerprint
            now = datetime.now(timezone.utc)
            ca_config = {}
            for role in ('replication', 'application_server', 'application_client', 'remote_admin'):
                key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
                subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, role)])
                ca = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                      .public_key(key.public_key()).serial_number(x509.random_serial_number())
                      .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=365))
                      .add_extension(x509.BasicConstraints(True, None), True)
                      .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
                      .sign(key, hashes.SHA256()))
                cert = root / (role + '.crt')
                save(cert, ca.public_bytes(serialization.Encoding.PEM).decode())
                ca_config[role] = {'certificate': str(cert), 'private_key': str(root / (role + '.key')),
                                   'sha256': fingerprint(ca)}
            save(root / 'ca.yml', yaml.safe_dump(ca_config))
            inv = root / 'inventory'
            nodes = {'node1': {}, 'node2': {}, 'node3': {}}
            save(inv / 'hosts.yml', yaml.safe_dump({'all': {'vars': {'ansible_user': 'operator'},
                'children': {'mq_nodes': {'hosts': nodes}}}}))
            save(inv / 'group_vars/all/site.yml', yaml.safe_dump({
                'mq_queue_managers': [{'name': 'TESTQM', 'listener_port': 14100}],
                'remote_admin_identities': dict(zip(nodes, ['webone', 'webtwo', 'webthree']))}))
            state = root / 'state'
            state.mkdir(mode=0o700)
            save(root / 'schema.json', '{}')
            save(root / 'vault.yml', '$ANSIBLE_VAULT;1.1;AES256\n00\n')
            cfg = {'authorize_registration': True, 'queue_manager': 'TESTQM', 'state_dir': str(state),
                   'ca_config': str(root / 'ca.yml'), 'schema': str(root / 'schema.json'),
                   'web': {'authorize_web': True, 'authorize_security_refresh': True,
                           'channel_name': 'TEST.WEB.SVRCONN', 'issuer_cn': 'remote_admin',
                           'remote_ca_sha256': ca_config['remote_admin']['sha256'],
                           'server_ca_sha256': ca_config['application_server']['sha256'],
                           'client_ca_sha256': ca_config['application_client']['sha256'],
                           'node_client_sha256': {}, 'node_server_sha256': dict(zip(nodes, ['1'*64, '2'*64, '3'*64])),
                           'client_endpoints': {n: n + '.example.org' for n in nodes},
                           'vault_file': str(root / 'vault.yml')}}
            draft, contract = root / 'draft.yml', root / 'contract.yml'
            save(draft, yaml.safe_dump(cfg))
            save(contract, yaml.safe_dump({'authentication': 'os_password',
                'application_channel': 'TEST.APP.SVRCONN', 'application_users': ['appuser']}))
            plan = self.mod.build(inv, draft, contract, 31)
            self.assertEqual(plan['qm'], 'TESTQM')
            cfg['authorize_registration'] = False
            save(draft, yaml.safe_dump(cfg))
            with self.assertRaises(ValueError):
                self.mod.build(inv, draft, contract, 31)

    def test_sign_rejects_wrong_identity_and_uses_existing_ca(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            root.chmod(0o700)
            state = root / 'state'
            state.mkdir(mode=0o700)
            stage = state / 'bootstrap'
            stage.mkdir(mode=0o700)
            (stage / 'csr').mkdir(mode=0o700)
            key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
            now = datetime.now(timezone.utc)
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'test-ca')])
            ca = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                  .public_key(key.public_key()).serial_number(x509.random_serial_number())
                  .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=365))
                  .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
                  .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
                  .sign(key, hashes.SHA256()))
            def save(path, data):
                path.write_bytes(data)
                path.chmod(0o600)
            cert_path, key_path = root / 'ca.crt', root / 'ca.key'
            save(cert_path, ca.public_bytes(serialization.Encoding.PEM))
            save(key_path, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()))
            from pki_policy import fingerprint
            pin = fingerprint(ca)
            ca_config = root / 'ca.yml'
            save(ca_config, yaml.safe_dump({
                'remote_admin': {'certificate': str(cert_path), 'private_key': str(key_path), 'sha256': pin},
                'application_server': {'certificate': str(cert_path)},
            }).encode())
            draft = root / 'draft.yml'
            save(draft, yaml.safe_dump({'web': {'server_ca_sha256': pin}}).encode())
            leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
            csr_path = stage / 'csr/node1.csr'
            def csr(cn):
                return (x509.CertificateSigningRequestBuilder()
                        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
                        .sign(leaf_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM))
            plan = {'state': str(state), 'draft': str(draft), 'ca_config': str(ca_config),
                    'identities': {'node1': 'webuser'}, 'qm': 'QMTEST', 'days': 31}
            save(csr_path, csr('wronguser'))
            with self.assertRaises(ValueError):
                self.mod.sign(plan)
            self.assertFalse((stage / 'bundle').exists())
            save(csr_path, csr('webuser'))
            self.mod.sign(plan)
            leaf = (stage / 'bundle/issued/node1.crt').read_bytes()
            final = yaml.safe_load((stage / 'approved-web.yml').read_text())
            self.assertEqual(final['web']['node_client_sha256']['node1'],
                             fingerprint(x509.load_pem_x509_certificate(leaf)))
            x509.load_pem_x509_certificate(leaf).verify_directly_issued_by(ca)
            with self.assertRaises(ValueError):
                self.mod.sign(plan)


if __name__ == '__main__':
    unittest.main()

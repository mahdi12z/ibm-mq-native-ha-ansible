#!/usr/bin/env python3
"""Web registration plan and read-only safety gates; vendor subprocesses are fixtures."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
from add_qm_plan import load, plan
import register_remote


class WebPlan(unittest.TestCase):
    def setUp(self):
        inv = ROOT / "inventories/example"
        self.inv = load(inv / "hosts.yml")
        self.site = load(inv / "group_vars/all/site.yml")
        self.nodes = self.inv["all"]["children"]["mq_nodes"]["hosts"]
        for index, n in enumerate(self.nodes.values(), 1):
            n["mq_client_connection_host"] = f"mq-{index}.example.invalid"
        req = load(ROOT / "add-qm.example.yml")
        req["replication_ca_sha256"] = "d" * 64
        self.base = plan(self.inv, self.site, req)
        self.config = {
            "authorize_web": False,
            "channel_name": "FOURVM.WEB.SVRCONN",
            "issuer_cn": "FourVM remote-admin-QM02",
            "remote_ca_sha256": "a" * 64,
            "server_ca_sha256": "b" * 64,
            "client_ca_sha256": "c" * 64,
            "node_client_sha256": {n: str(i + 1) * 64 for i, n in enumerate(self.nodes)},
            "node_server_sha256": {n: str(i + 4) * 64 for i, n in enumerate(self.nodes)},
            "vault_file": "/private/mq-vault.yml",
        }
        self.base["ca_sha256"] = "d" * 64

    def test_stable_ccdt_all_three_hosts_no_active_dependency(self):
        from add_qm_web import web_plan, ccdt
        p = web_plan(self.base, self.config)
        old = copy.deepcopy(self.base)
        old["nodes"] = dict(reversed(list(old["nodes"].items())))
        self.assertEqual(ccdt(p), ccdt(web_plan(old, self.config)))
        entry = ccdt(p)["channel"][0]
        self.assertEqual(entry["name"], self.config["channel_name"])
        self.assertEqual(entry["clientConnection"]["queueManager"], self.base["qm"]["name"])
        self.assertEqual(len(entry["clientConnection"]["connection"]), 3)
        self.assertEqual(entry["transmissionSecurity"]["cipherSpecification"], "ANY_TLS12")

    def test_reject_incomplete_or_reused_pins(self):
        from add_qm_web import web_plan
        bad = copy.deepcopy(self.config)
        bad["node_client_sha256"].pop(next(iter(self.nodes)))
        with self.assertRaises(ValueError):
            web_plan(self.base, bad)
        bad = copy.deepcopy(self.config)
        bad["remote_ca_sha256"] = bad["server_ca_sha256"]
        with self.assertRaises(ValueError):
            web_plan(self.base, bad)

    def test_reject_unsafe_web_channel_and_dns(self):
        from add_qm_web import web_plan
        for channel in ("SYSTEM.ADMIN.SVRCONN", "APP') STOP QMGR", "*"):
            with self.assertRaises(ValueError):
                web_plan(self.base, dict(self.config, channel_name=channel))
        bad = copy.deepcopy(self.base)
        del next(iter(bad["nodes"].values()))["mq_client_connection_host"]
        with self.assertRaises(ValueError):
            web_plan(bad, self.config)


class Readback(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        path = Path(self.temp.name)
        self.args = SimpleNamespace(
            name="QM02-remote", qm="QM02", remote_dir=path,
            bin_dir=path, config=path / "remoteqmgrs.json")
        self.entry = {
            "uniqueName": self.args.name, "qmgrName": self.args.qm,
            "ccdtURL": str(path / "ccdt.json"),
            "keyStorePath": str(path / "client.jks"),
            "trustStorePath": str(path / "trust.jks"),
            "visibility": "console", "enableMutualTLS": True,
            "keyStorePassword": "encrypted-placeholder",
            "trustStorePassword": "encrypted-placeholder",
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_certificate_only_refuses_existing_mq_password(self):
        entry = dict(self.entry, username="mqm", password="encrypted-placeholder")
        self.assertTrue(register_remote.verify_definition(entry, self.args))
        self.assertEqual(register_remote.verify_definition(self.entry, self.args), [])

    def test_alternate_unique_name_is_conflict_not_missing(self):
        self.args.config.write_text(json.dumps({
            "connections": [dict(self.entry, uniqueName="alternate-QM02")]}))
        with patch.object(register_remote, "inspect", return_value=SimpleNamespace(
                returncode=0, stdout=b"alternate-QM02")):
            self.assertEqual(register_remote.verify_existing(self.args), 5)


class RemotePKIImportValidation(unittest.TestCase):
    def test_signed_leaf_must_match_csr_key_and_expected_bridge_cn(self):
        from datetime import datetime, timedelta, timezone
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
        from remote_pki_validate import validate_remote_identity
        from pki_policy import fingerprint

        now = datetime.now(timezone.utc)
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Remote CA")])
        ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
              .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
              .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=365))
              .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
              .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
                  key_encipherment=False, data_encipherment=False, key_agreement=False,
                  key_cert_sign=True, crl_sign=True, encipher_only=None, decipher_only=None), critical=True)
              .sign(ca_key, hashes.SHA256()))
        identity_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "mqrweb1")])
        csr = x509.CertificateSigningRequestBuilder().subject_name(subject).sign(identity_key, hashes.SHA256())
        leaf = (x509.CertificateBuilder().subject_name(subject).issuer_name(ca_name)
                .public_key(identity_key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=180))
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
                    key_encipherment=True, data_encipherment=False, key_agreement=False,
                    key_cert_sign=False, crl_sign=False, encipher_only=None, decipher_only=None), critical=True)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
                .sign(ca_key, hashes.SHA256()))
        csr_pem = csr.public_bytes(serialization.Encoding.PEM)
        leaf_pem = leaf.public_bytes(serialization.Encoding.PEM)
        result = validate_remote_identity(csr_pem, leaf_pem, ca, "mqrweb1", fingerprint(leaf), now)
        self.assertEqual(result["certificate_sha256"], fingerprint(leaf))
        with self.assertRaisesRegex(ValueError, "Remote leaf pin mismatch"):
            validate_remote_identity(csr_pem, leaf_pem, ca, "mqrweb1", "0" * 64, now)
        other_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        wrong_csr = x509.CertificateSigningRequestBuilder().subject_name(subject).sign(other_key, hashes.SHA256())
        with self.assertRaisesRegex(ValueError, "CSR and certificate key mismatch"):
            validate_remote_identity(wrong_csr.public_bytes(serialization.Encoding.PEM), leaf_pem,
                                     ca, "mqrweb1", fingerprint(leaf), now)
        with self.assertRaisesRegex(ValueError, "subject or CSR signature mismatch"):
            validate_remote_identity(csr_pem, leaf_pem, ca, "wrong-cn", fingerprint(leaf), now)

    def test_remote_bundle_paths_match_the_import_tasks(self):
        from pathlib import Path
        from remote_pki_validate import remote_bundle_paths
        plan = {"base": {"qm": {"name": "QM_TEST"}}, "state_dir": "/private/state/web"}
        paths = remote_bundle_paths(plan, Path("/private/state/web/bundle"), "mq-node-a")
        self.assertEqual(paths["remote_ca"], Path("/private/state/web/bundle/ca/remote-admin-QM_TEST.crt"))
        self.assertEqual(paths["server_ca"], Path("/private/state/web/bundle/ca/application-server-QM_TEST.crt"))
        self.assertEqual(paths["leaf"], Path("/private/state/web/bundle/issued/mq-node-a.crt"))
        self.assertEqual(paths["csr"], Path("/private/state/web/csr/mq-node-a.csr"))
        receive = (ROOT / "tasks/remote-receive.yml").read_text()
        self.assertIn("bundle/ca/{{ endpoint.value.trust_domain }}.crt", receive)
        self.assertIn("bundle/issued/{{ endpoint.key }}.crt", receive)
        self.assertIn("bundle/ca/application-server-{{ endpoint_qm }}.crt", receive)

    def test_pki_import_preflight_precedes_all_mq_node_mutations(self):
        import yaml
        playbook = yaml.safe_load((ROOT / "add-qm-web-pki.yml").read_text())
        self.assertEqual(playbook[0]["hosts"], "localhost")
        names = [task.get("name", "") for task in playbook[0]["tasks"]]
        validation = next(i for i, name in enumerate(names) if "Validate every signed remote-admin" in name)
        self.assertLess(validation, len(names))
        self.assertEqual(playbook[1]["hosts"], "mq_nodes")
        self.assertIn("remote_pki_validate.py", str(playbook[0]["tasks"][validation]))
        source = (ROOT / "add-qm-web-pki.yml").read_text()
        for literal in ("mq_install_path == '/opt/mqm'", "mq_data_root == '/var/mqm'", "mq_installation == 'Installation1'"):
            self.assertIn(literal, source)
        contract = (ROOT / "bin/check_contract.py").read_text()
        for literal in ("mq_install_path", "mq_data_root", "mq_installation"):
            self.assertIn(literal, contract)


class RegistrationLock(unittest.TestCase):
    def test_lock_is_shared_by_all_qms_and_released(self):
        with tempfile.TemporaryDirectory() as d:
            config = Path(d) / "remoteqmgrs.json"
            with register_remote.registration_lock(config):
                with self.assertRaises(BlockingIOError):
                    with register_remote.registration_lock(config):
                        self.fail("overlapping registration")
            with register_remote.registration_lock(config):
                pass


class WebProperties(unittest.TestCase):
    def test_mismatched_remote_key_or_disabled_support_stops(self):
        from add_qm_web_verify import verify_properties
        output = "setmqweb properties -k remoteKeyfile -v /approved/key\n" \
                 "setmqweb properties -k mqConsoleRemoteSupportEnabled -v true\n"
        verify_properties(output, "/approved/key")
        with self.assertRaises(ValueError):
            verify_properties(output, "/other/key")
        with self.assertRaises(ValueError):
            verify_properties(output.replace("true", "false"), "/approved/key")

    def test_dedicated_tls_channel_only(self):
        from add_qm_web_verify import verify_channel
        channel = "FOURVM.WEB.SVRCONN"
        good = f"CHANNEL({channel}) CHLTYPE(SVRCONN) TRPTYPE(TCP) SSLCIPH(ANY_TLS12) SSLCAUTH(REQUIRED) MCAUSER(nobody)"
        verify_channel(good, channel)
        for bad in (good.replace("REQUIRED", "OPTIONAL"), good.replace("nobody", "mqm")):
            with self.assertRaises(ValueError):
                verify_channel(bad, channel)



class InventoryRuntimePaths(unittest.TestCase):
    def test_runtime_paths_are_inventory_driven(self):
        from add_qm_web_verify import validate_runtime_paths
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mq_bin = root / "mq-custom" / "bin"
            data_root = root / "mq-data"
            mq_bin.mkdir(parents=True)
            data_root.mkdir()
            actual_bin, actual_data = validate_runtime_paths(str(mq_bin), str(data_root), "Install_A-2")
            self.assertEqual(actual_bin, mq_bin)
            self.assertEqual(actual_data, data_root)

    def test_runtime_paths_reject_relative_or_traversal_values(self):
        from add_qm_web_verify import validate_runtime_paths
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            data_root = root / "mq-data"
            data_root.mkdir()
            with self.assertRaises(ValueError):
                validate_runtime_paths("opt/mqm/bin", str(data_root), "Installation1")
            with self.assertRaises(ValueError):
                validate_runtime_paths(str(root), str(data_root), "../escape")


if __name__ == "__main__":
    unittest.main(verbosity=2)

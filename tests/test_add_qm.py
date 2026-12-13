#!/usr/bin/env python3
import copy
import sys
import unittest
import tempfile
import hashlib
import base64
from unittest.mock import patch
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"bin"))
from add_qm_plan import plan, load
from add_qm_verify_ini import verify
from add_qm_verify_cms import verify as verify_cms

class AddQM(unittest.TestCase):
    def setUp(self):
        inv = ROOT/"inventories/example"
        self.inv = load(inv/"hosts.yml")
        self.site = load(inv/"group_vars/all/site.yml")
        self.req = load(ROOT/"add-qm.example.yml")
        self.req["replication_ca_sha256"] = "a"*64
    def test_isolated_and_stable(self):
        before = copy.deepcopy(self.site)
        p = plan(self.inv, self.site, self.req)
        self.assertEqual(self.site, before)
        self.assertEqual(p, plan(self.inv, self.site, self.req))
        self.assertEqual(p["qm"]["name"], "QM02")
    def test_underscore_qm(self):
        self.req["queue_manager"]["name"]="ORDER_QM"
        self.req["monitoring_ports"]["ORDER_QM"]=self.req["monitoring_ports"].pop("QM02")
        self.assertEqual(plan(self.inv,self.site,self.req)["qm"]["name"],"ORDER_QM")
        self.req["queue_manager"]["name"]="../QM"
        with self.assertRaises(ValueError):plan(self.inv,self.site,self.req)
    def test_collision(self):
        self.req["queue_manager"]["listener_port"] = self.site["mq_queue_managers"][0]["listener_port"]
        with self.assertRaises(ValueError):
            plan(self.inv, self.site, self.req)
    def test_monitoring_collision(self):
        self.req["monitoring_ports"]["QM02"] = self.req["queue_manager"]["replication_port"]
        with self.assertRaises(ValueError):
            plan(self.inv, self.site, self.req)
    def test_existing_name(self):
        self.req["queue_manager"]["name"] = "QM01"
        with self.assertRaises(ValueError):
            plan(self.inv, self.site, self.req)
    def test_unknown_key(self):
        self.req["unsafe_override"] = True
        with self.assertRaises(ValueError):
            plan(self.inv, self.site, self.req)
    def test_insufficient_log_capacity(self):
        self.req["min_free_mib"] = 1
        with self.assertRaises(ValueError):
            plan(self.inv, self.site, self.req)
    def test_ini(self):
        p = plan(self.inv, self.site, self.req)
        nodes = p["nodes"]
        local = next(iter(nodes))
        repo = "/var/mqm/qmgrs/QM02/ssl/nativeha/keystore"
        text = f"NativeHALocalInstance:\n Name={local}\n KeyRepository={repo}\n CertificateLabel=qm-replication\n CipherSpec=ANY_TLS12\n"
        for name, v in nodes.items():
            text += f'NativeHAInstance:\n Name={name}\n ReplicationAddress={v["replication_address"]}(9502)\n'
        verify(text, local, repo, nodes, 9502)
        with self.assertRaises(ValueError):
            verify(text.replace("ANY_TLS12", ""), local, repo, nodes, 9502)
        with self.assertRaises(ValueError):
            verify(text, local, repo, nodes, 9503)

    def test_duplicate_yaml_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/"duplicate.yml"
            path.write_text("queue_manager:\\n  name: QM01\\n  name: QM02\\n".replace("\\n", "\n"))
            with self.assertRaisesRegex(ValueError, "Duplicate YAML"):
                load(path)

    def test_cms_pin_readback_and_drift(self):
        # Mock only the IBM extraction command; no MQ runtime exists in CI.
        # These are opaque bytes to exercise fingerprint comparison, not valid certificates.
        ca = b"fixture-ca-public"
        leaf = b"fixture-leaf-public"
        expected = {"ca_der": hashlib.sha256(ca).hexdigest(),
                    "leaf_der": hashlib.sha256(leaf).hexdigest()}
        def extract(argv, **kwargs):
            self.assertIn("-extract", argv)
            self.assertNotIn("-export", argv)
            payload = ca if argv[argv.index("-label")+1] == "site-ca" else leaf
            pem = "-----BEGIN CERTIFICATE-----\n"+base64.b64encode(payload).decode()+"\n-----END CERTIFICATE-----\n"
            Path(argv[argv.index("-target")+1]).write_text(pem)
        with tempfile.TemporaryDirectory() as work:
            directory = Path(work)
            (directory/"keystore.kdb").touch()
            (directory/"keystore.sth").touch()
            with patch("add_qm_verify_cms.subprocess.run", side_effect=extract) as run:
                verify_cms("/fixture/runmqakm", directory, expected)
                self.assertEqual(run.call_count, 2)
                with self.assertRaisesRegex(ValueError, "CMS certificate mismatch"):
                    verify_cms("/fixture/runmqakm", directory, {**expected, "leaf_der":"0"*64})
            (directory/"keystore.sth").unlink()
            (directory/"keystore.sth").symlink_to(directory/"keystore.kdb")
            with self.assertRaisesRegex(ValueError, "unsafe CMS"):
                verify_cms("/fixture/runmqakm", directory, expected)

if __name__ == "__main__":
    unittest.main()

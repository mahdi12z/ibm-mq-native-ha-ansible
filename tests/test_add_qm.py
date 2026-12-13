#!/usr/bin/env python3
import copy
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"bin"))
from add_qm_plan import plan, load
from add_qm_verify_ini import verify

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

if __name__ == "__main__":
    unittest.main()

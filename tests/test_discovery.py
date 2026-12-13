import importlib.util
import ipaddress
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "monitoring" / "discovery.py"
SPEC = importlib.util.spec_from_file_location("mq_discovery", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

ACTIVE = """QMNAME(FRA_FDCS) ROLE(Active) INSTANCE(fra02) INSYNC(yes) QUORUM(3/3) GRPLSN(<0:0:20:10578>)
 INSTANCE(fra02) ROLE(Active) REPLADDR(mq02.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra03) ROLE(Replica) REPLADDR(mq03.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
"""

REPLICA = """QMNAME(FRA_FDCS) ROLE(Replica) INSTANCE(fra01) INSYNC(yes) QUORUM(3/3) GRPLSN(<0:0:20:10578>)
 INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra02) ROLE(Active) REPLADDR(mq02.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra03) ROLE(Replica) REPLADDR(mq03.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
"""


class Discovery(unittest.TestCase):
    def test_remote_acl_preserves_loopback_and_rejects_other_networks(self):
        config = {"qms": [{"name": "QM01", "port": 9157}],
                  "advertise_address": "mq.example.invalid",
                  "allowed_cidrs": ["192.0.2.10/32"]}
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "discovery.json"
            path.write_text(json.dumps(config))
            _, networks = MODULE.load_config(path)
        self.assertTrue(any(ipaddress.ip_address("127.0.0.1") in n for n in networks))
        self.assertTrue(any(ipaddress.ip_address("192.0.2.10") in n for n in networks))
        self.assertFalse(any(ipaddress.ip_address("192.0.2.11") in n for n in networks))

    def test_active_role(self):
        state = MODULE.parse_nativeha(ACTIVE, "FRA_FDCS")
        self.assertEqual(state["role"], "Active")
        self.assertTrue(state["healthy"])

    def test_replica_role_is_not_published(self):
        state = MODULE.parse_nativeha(REPLICA, "FRA_FDCS")
        self.assertEqual(state["role"], "Replica")
        self.assertTrue(state["healthy"])

    def test_quorum_loss_is_rejected(self):
        with self.assertRaises(ValueError):
            MODULE.parse_nativeha(ACTIVE.replace("QUORUM(3/3)", "QUORUM(1/3)"), "FRA_FDCS")

    def test_wrong_local_instance_is_rejected(self):
        with self.assertRaises(ValueError):
            MODULE.parse_nativeha(ACTIVE.replace("INSTANCE(fra02) ROLE(Active)", "INSTANCE(other) ROLE(Active)"), "FRA_FDCS")

    def test_http_sd_publishes_only_local_active_qm(self):
        config = {
            "mq_bin": "/opt/mqm/bin",
            "advertise_address": "mq02.example.net",
            "cluster": "test-cluster",
            "qms": [{"name": "FRA_FDCS", "port": 9157}],
        }
        with patch.object(MODULE, "read_state", return_value={"role": "Active", "healthy": True, "quorum_members": 3, "quorum_total": 3}):
            groups, metrics = MODULE.collect(config)
        self.assertEqual(groups[0]["targets"], ["mq02.example.net:9157"])
        self.assertEqual(groups[0]["labels"]["qmgr"], "FRA_FDCS")
        self.assertIn("mq_http_sd_qmgr_active{qmgr=\"FRA_FDCS\"} 1", metrics)

    def test_proxy_targets_and_nonactive_denial(self):
        config={"mq_bin":"/opt/mqm/bin","advertise_address":"mq02.example.net",
                "cluster":"test-cluster","qms":[{"name":"FRA_FDCS","port":9157}],
                "proxy_exporters":True,"discovery_port":9160}
        with patch.object(MODULE,"read_state",return_value={"role":"Active","healthy":True}):
            groups,_=MODULE.collect(config)
        self.assertEqual(groups[0]["targets"],["mq02.example.net:9160"])
        self.assertEqual(groups[0]["labels"]["__metrics_path__"],"/qmgr/FRA_FDCS/metrics")
        self.assertEqual(groups[0]["labels"]["instance"],"mq02.example.net:9157")
        with patch.object(MODULE,"read_state",return_value={"role":"Replica","healthy":True}):
            with self.assertRaises(ValueError):MODULE.proxy_metrics(config,"FRA_FDCS")
        with self.assertRaises(KeyError):MODULE.proxy_metrics(config,"OTHER")
    def test_exact_preempted(self):
        raw="QMNAME(FRA_FDCS) ROLE(Unknown) INSTANCE(fra01) INSYNC(no) QUORUM(0/3)"
        status="QMNAME(FRA_FDCS) STATUS(Ended preemptively)"
        self.assertTrue(MODULE.known_preempted(raw,status,"FRA_FDCS"))
        self.assertFalse(MODULE.known_preempted(raw,status.replace("preemptively","unexpectedly"),"FRA_FDCS"))
        self.assertFalse(MODULE.known_preempted(raw.replace("0/3","1/3"),status,"FRA_FDCS"))
    def test_replica_returns_empty_target_groups(self):
        config = {
            "mq_bin": "/opt/mqm/bin",
            "advertise_address": "mq01.example.net",
            "cluster": "test-cluster",
            "qms": [{"name": "FRA_FDCS", "port": 9157}],
        }
        with patch.object(MODULE, "read_state", return_value={"role": "Replica", "healthy": True, "quorum_members": 3, "quorum_total": 3}):
            groups, metrics = MODULE.collect(config)
        self.assertEqual(groups, [])
        self.assertIn("mq_http_sd_qmgr_active{qmgr=\"FRA_FDCS\"} 0", metrics)


if __name__ == "__main__":
    unittest.main(verbosity=2)

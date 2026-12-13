import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "monitoring-v2" / "reconcile-mq.py"
spec = importlib.util.spec_from_file_location("reconcile_mq_v2", SOURCE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

ACTIVE = """QMNAME(FRA_FDCS) ROLE(Active) INSTANCE(fra02) INSYNC(yes) QUORUM(3/3)
 INSTANCE(fra02) ROLE(Active) REPLADDR(mq02) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra03) ROLE(Replica) REPLADDR(mq03) BACKLOG(0) HASTATUS(Normal)
"""
REPLICA = """QMNAME(FRA_FDCS) ROLE(Replica) INSTANCE(fra01) INSYNC(yes) QUORUM(3/3)
 INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01) BACKLOG(0) HASTATUS(Normal)
"""
ENDED = """QMNAME(FRA_FDCS) ROLE(Unknown) INSTANCE(fra01) INSYNC(no) QUORUM(0/3)
 INSTANCE(fra01) ROLE(Unknown) REPLADDR(mq01) CONNACTV(no) INSYNC(Unknown) BACKLOG(Unknown) HASTATUS(Unknown)
 INSTANCE(fra02) ROLE(Unknown) REPLADDR(mq02) CONNACTV(Unknown) INSYNC(Unknown) BACKLOG(Unknown) HASTATUS(Unknown)
 INSTANCE(fra03) ROLE(Unknown) REPLADDR(mq03) CONNACTV(Unknown) INSYNC(Unknown) BACKLOG(Unknown) HASTATUS(Unknown)
"""

class MonitoringV2(unittest.TestCase):
    def test_active(self):
        state = mod.parse_ha("FRA_FDCS", ACTIVE, "Running")
        self.assertEqual(state["active"], 1)
        self.assertEqual(state["ha_state_valid"], 1)

    def test_replica(self):
        state = mod.parse_ha("FRA_FDCS", REPLICA, "Replica")
        self.assertEqual(state["active"], 0)
        self.assertEqual(state["local_qm_running"], 1)

    def test_ended_preemptively_is_safe_inactive(self):
        state = mod.parse_ha("FRA_FDCS", ENDED, "Ended preemptively")
        self.assertEqual(state["active"], 0)
        self.assertEqual(state["quorum_members"], 0)
        self.assertEqual(state["ha_state_valid"], 0)
        self.assertEqual(state["local_qm_running"], 0)

    def test_unknown_state_without_explicit_stopped_status_fails_closed(self):
        with self.assertRaises(ValueError):
            mod.parse_ha("FRA_FDCS", ENDED, "Replica")

    def test_discover_status_retains_status(self):
        rows = mod.discover_status("QMNAME(QM01) STATUS(Replica)\nQMNAME(FRA_FDCS) STATUS(Ended preemptively)\n")
        self.assertEqual(rows["FRA_FDCS"]["STATUS"], "Ended preemptively")

    def test_duplicate_or_invalid_qm_rejected(self):
        with self.assertRaises(ValueError):
            mod.discover_status("QMNAME(BAD NAME) STATUS(Running)\n")
        with self.assertRaises(ValueError):
            mod.discover_status("QMNAME(QM01) STATUS(Running)\nQMNAME(QM01) STATUS(Running)\n")

    def test_dns_advertise_host(self):
        self.assertEqual(mod.valid_advertise_host("mq01.example.internal"), "mq01.example.internal")
        self.assertEqual(mod.valid_advertise_host("10.10.246.34"), "10.10.246.34")
        with self.assertRaises(ValueError):
            mod.valid_advertise_host("http://mq01")

    def test_all_reconcile_succeeds_for_ended_preemptively_local_instance(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state_dir, text_dir = root / "state", root / "text"
            state_dir.mkdir(); text_dir.mkdir()
            with mock.patch.object(mod, "STATE", state_dir), \
                 mock.patch.object(mod, "PORTS", state_dir / "ports.json"), \
                 mock.patch.object(mod, "SNAPSHOT", state_dir / "snapshot.json"), \
                 mock.patch.object(mod, "TEXT", text_dir), \
                 mock.patch.object(mod, "legacy_ports", return_value={}), \
                 mock.patch.object(mod, "dspmq", side_effect=["QMNAME(FRA_FDCS) STATUS(Ended preemptively)\n", ENDED]), \
                 mock.patch.object(mod, "port_free", return_value=True), \
                 mock.patch.object(mod, "action"):
                self.assertEqual(mod.reconcile_all(), 0)
            state = mod.read_json(state_dir / "snapshot.json")["qms"]["FRA_FDCS"]["state"]
            self.assertEqual(state["collection_success"], 1)
            self.assertEqual(state["control_success"], 1)
            self.assertEqual(state["ha_state_valid"], 0)

    def test_port_collision_refuses_exporter_start(self):
        with mock.patch.object(mod, "dspmq", return_value=ACTIVE), \
             mock.patch.object(mod, "starting_or_running", return_value=False), \
             mock.patch.object(mod, "port_free", return_value=False), \
             mock.patch.object(mod, "action") as action, \
             mock.patch.object(mod, "publish"):
            state = mod.reconcile_one("FRA_FDCS", "ibm-mq-prometheus-auto@FRA_FDCS.service",
                                      port=19157, local_status="Running")
        self.assertEqual(state["control_success"], 0)
        action.assert_called_once_with("ibm-mq-prometheus-auto@FRA_FDCS.service", "stop")

    def test_all_templates_render_and_allowlist_is_applied(self):
        env = Environment(loader=FileSystemLoader(str(ROOT)), undefined=StrictUndefined)
        context = {
            "monitoring_v2_mq_bin": "/opt/mqm/bin/dspmq",
            "monitoring_v2_exporter_bin": "/opt/mq-exporter/mq_prometheus",
            "monitoring_v2_textfile_dir": "/var/lib/ibm-mq-monitoring/textfile",
            "monitoring_v2_state_dir": "/var/lib/ibm-mq-monitoring/discovery",
            "monitoring_v2_advertise_host": "mq01.example.internal",
            "inventory_hostname": "mq01",
            "monitoring_v2_discovery_bind": "0.0.0.0",
            "monitoring_v2_discovery_port": 9160,
            "monitoring_v2_interval_seconds": 15,
            "monitoring_v2_max_age_seconds": 90,
            "monitoring_v2_dynamic_port_first": 19157,
            "monitoring_v2_dynamic_port_last": 20156,
            "monitoring_v2_allowed_sources": ["192.0.2.10/32"],
            "monitoring_v2_legacy_ports": {"QM01": 9157},
            "monitoring_v2_queues": "*,!SYSTEM.*",
            "monitoring_v2_channels": "*",
            "monitoring_v2_include_legacy": False,
            "monitoring_v2_user": "mqmetrics",
            "monitoring_v2_group": "mqmetrics",
            "monitoring_v2_reconcile_timeout": "60s",
            "monitoring_nginx_status_bind": "0.0.0.0",
            "monitoring_nginx_status_port": 18080,
            "groups": {"mq_nodes": ["mq01", "mq02", "mq03"]},
            "hostvars": {f"mq0{i}": {"monitoring_v2_advertise_host": f"mq0{i}.example.internal"}
                         for i in range(1, 4)},
        }
        names = [
            "monitoring-v2/templates/ibm-mq-discovery.env.j2",
            "monitoring-v2/templates/ibm-mq-discovery.service.j2",
            "monitoring-v2/templates/ibm-mq-discovery.timer.j2",
            "monitoring-v2/templates/ibm-mq-discovery-http.service.j2",
            "monitoring-v2/templates/ibm-mq-prometheus-auto@.service.j2",
            "monitoring-v2/templates/nginx-stub-status.conf.j2",
            "monitoring-v2/templates/prometheus-jobs.yml.j2",
        ]
        rendered = {name: env.get_template(name).render(**context) for name in names}
        self.assertIn("MQ_LEGACY_PORTS=QM01=9157", rendered[names[0]])
        self.assertIn("MQ_ADVERTISE_HOST=mq01.example.internal", rendered[names[0]])
        self.assertIn("allow 192.0.2.10/32;", rendered[names[5]])
        self.assertIn("deny all;", rendered[names[5]])
        self.assertIn("mq02.example.internal:9160", rendered[names[6]])

if __name__ == "__main__":
    unittest.main(verbosity=2)

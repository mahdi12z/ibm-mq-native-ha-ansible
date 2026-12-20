"""Regression cases for local role-to-exporter handoff and 27-QM HTTP discovery."""
import importlib.util
import json
import pathlib
import tempfile
import time
import unittest
from unittest.mock import patch

from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "monitoring" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


discovery = load("discovery")
reconcile = load("reconcile")


def collector_file(directory, name, now, **overrides):
    values = {"active": 1, "in_sync": 1, "quorum_members": 3, "quorum_total": 3,
              "normal": 1, "backlog_kilobytes": 0, "collection_success": 1,
              "last_collection_timestamp_seconds": now}
    values.update(overrides)
    path = pathlib.Path(directory) / f"ibm_mq_nativeha_{name}.prom"
    path.write_text("# boot_id " + pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip() + "\n" + "".join(f'# TYPE mq_nativeha_{k} gauge\nmq_nativeha_{k}{{qmgr="{name}"}} {v}\n'
                            for k, v in values.items()))
    return path


class MultiQM(unittest.TestCase):
    def config(self, path, count=1):
        return {"mq_bin": "/opt/mqm/bin", "advertise_address": "mq01.example.invalid",
                "cluster": "fixture",
                "qms": [{"name": f"QM{i:02}", "port": 9200+i} for i in range(count)],
                "collector_textdir": str(path), "collector_max_age_seconds": 60}

    def test_27_mixed_roles_and_failure_publish_only_fresh_active(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory, 27)
            now = int(time.time())
            for i in range(27):
                collector_file(directory, f"QM{i:02}", now, active=int(i % 3 == 0))
            collector_file(directory, "QM03", now-61)
            collector_file(directory, "QM06", now, collection_success=0)
            collector_file(directory, "QM09", now, in_sync=0)
            collector_file(directory, "QM12", now, quorum_members=1)
            pathlib.Path(directory, "ibm_mq_nativeha_QM15.prom").unlink()
            # External MQ is unavailable: upgraded discovery uses only the collector.
            with patch.object(discovery, "read_state", side_effect=RuntimeError("no MQ in fixture")):
                groups, metrics = discovery.collect(config)
            self.assertEqual([x["labels"]["qmgr"] for x in groups], ["QM00", "QM18", "QM21", "QM24"])
            self.assertIn("mq_http_sd_up 0\n", metrics)
            self.assertIn('mq_http_sd_qmgr_collection_success{qmgr="QM03"} 0', metrics)
            self.assertIn('mq_http_sd_qmgr_collection_success{qmgr="QM01"} 1', metrics)

    def test_fail_closed_future_duplicate_wrong_label_and_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory)
            now = int(time.time())
            with patch.object(discovery, "read_state", side_effect=RuntimeError("must not fall back")):
                path = collector_file(directory, "QM00", now+5)
                groups, _ = discovery.collect(config)
                self.assertEqual(groups, [])
                path = collector_file(directory, "QM00", now)
                with path.open("a") as out:
                    out.write('mq_nativeha_active{qmgr="QM00"} 0\n')
                groups, _ = discovery.collect(config)
                self.assertEqual(groups, [])
                path = collector_file(directory, "QM00", now)
                path.write_text(path.read_text().replace('qmgr="QM00"', 'qmgr="OTHER"'))
                groups, _ = discovery.collect(config)
                self.assertEqual(groups, [])
                path.unlink()
                other = collector_file(directory, "QM01", now)
                path.symlink_to(other)
                groups, _ = discovery.collect(config)
                self.assertEqual(groups, [])

    def test_post_reboot_file_does_not_restore_stale_active(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory)
            path = collector_file(directory, "QM00", int(time.time()))
            self.assertEqual(len(discovery.collect(config)[0]), 1)
            boot_id = pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            path.write_text(path.read_text().replace(boot_id, "00000000-0000-0000-0000-000000000000"))
            groups, metrics = discovery.collect(config)
            self.assertEqual(groups, [])
            self.assertIn("mq_http_sd_up 0\n", metrics)

    def test_rollout_template_enables_snapshot_reader(self):
        env = Environment(loader=FileSystemLoader(ROOT / "roles/mq_monitoring/templates"),
                          undefined=StrictUndefined)
        env.filters["to_json"] = json.dumps
        rendered = env.get_template("mq-discovery.json.j2").render(
            mq_install_path="/opt/mqm", ansible_host="192.0.2.10",
            monitoring_discovery_proxy_exporters=True, monitoring_discovery_port=9160,
            monitoring_cluster="fixture", monitoring_discovery_allowed_cidrs=[],
            mon_plan={"qms": [{"name": "QM00", "port": 9200}]})
        config = json.loads(rendered)
        self.assertEqual(config["collector_textdir"], "/var/lib/ibm-mq-monitoring/textfile")
        self.assertEqual(config["collector_max_age_seconds"], 60)

    def test_gateway_denies_stale_collector_even_if_live_role_active(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory)
            collector_file(directory, "QM00", int(time.time()) - 61)
            with patch.object(discovery, "read_state", return_value={"role": "Active", "healthy": True}), \
                    patch.object(discovery.http.client, "HTTPConnection", side_effect=AssertionError("gateway must not contact exporter")):
                with self.assertRaises(ValueError):
                    discovery.proxy_metrics(config, "QM00")

    def test_role_change_and_failed_collection_never_reuse_previous_target(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory)
            now = int(time.time())
            with patch.object(discovery, "read_state", side_effect=RuntimeError("must not fall back")):
                collector_file(directory, "QM00", now)
                self.assertEqual(len(discovery.collect(config)[0]), 1)
                collector_file(directory, "QM00", now, active=0)
                self.assertEqual(discovery.collect(config)[0], [])
                collector_file(directory, "QM00", now)
                self.assertEqual(len(discovery.collect(config)[0]), 1)
                collector_file(directory, "QM00", now, collection_success=0)
                self.assertEqual(discovery.collect(config)[0], [])


class RoleGating(unittest.TestCase):
    def test_active_must_be_in_sync_and_normal_before_start(self):
        good = {"active": 1, "in_sync": 1, "normal": 1, "quorum_members": 2, "quorum_total": 3}
        self.assertEqual(reconcile.desired_action(good), "start")
        for changed in ({"in_sync": 0}, {"normal": 0}, {"quorum_members": 1}, {"active": 0}):
            with self.subTest(changed=changed):
                self.assertEqual(reconcile.desired_action(good | changed), "stop")

    def test_duplicate_nativeha_header_is_invalid(self):
        sample = ('QMNAME(QM00) ROLE(Active) INSTANCE(a) INSYNC(yes) QUORUM(3/3)\n'
                  ' INSTANCE(a) ROLE(Active) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)\n')
        with self.assertRaises(ValueError):
            reconcile.parse(sample + sample.splitlines()[0], "QM00")

    def test_start_rejected_reports_failure_and_stops_exporter(self):
        sample = ('QMNAME(QM00) ROLE(Active) INSTANCE(a) INSYNC(yes) QUORUM(3/3)\n'
                  ' INSTANCE(a) ROLE(Active) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)\n')
        actions = []
        def external(argv, timeout):
            if any(arg.endswith("/dspmq") for arg in argv):
                return sample
            action = argv[-2]
            actions.append(action)
            if action == "start":
                raise RuntimeError("systemctl refused")
            return ""
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(reconcile, "TEXTDIR", pathlib.Path(directory)), patch.object(reconcile, "command", side_effect=external):
                with self.assertRaises(RuntimeError):
                    reconcile.main("/opt/mqm", "QM00")
                state = pathlib.Path(directory, "ibm_mq_nativeha_QM00.prom").read_text()
            self.assertIn('mq_nativeha_collection_success{qmgr="QM00"} 0', state)
        self.assertEqual(actions, ["start", "stop"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

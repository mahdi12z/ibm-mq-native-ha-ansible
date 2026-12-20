#!/usr/bin/env python3
"""Multi-QM maintenance gates; no MQ processes or hosts are contacted."""
import importlib.util
import pathlib
import json
import sys
import subprocess
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_add_qm", ROOT / "acceptance/check-add-qm.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

NODES = ["mq-a", "mq-b", "mq-c"]
QMS = [f"QM{i:02}" for i in range(1, 28)]


def roles(active, absent=None):
    return {n: ("Active" if n == active else "Replica") for n in NODES if n != absent}


def view(qm, local, active, absent=None):
    live = roles(active, absent)
    return "\n".join(
        [f"QMNAME({qm}) ROLE({live[local]}) INSTANCE({local}) INSYNC(yes) QUORUM({len(live)}/3)"]
        + [f" INSTANCE({node}) ROLE({role}) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)"
           for node, role in live.items()]
    )


def inventory_views(active_for, outage_qm=None, absent=None):
    """Fixture of three independently collected local outputs after verification."""
    return {n: {q: roles(active_for(q), absent if q == outage_qm else None)
                for q in QMS if not (q == outage_qm and n == absent)}
            for n in NODES}


class TestNativeHASafety(unittest.TestCase):
    def test_select_one_active_for_a_single_qm_in_mixed_role_cluster(self):
        collected = inventory_views(lambda q: NODES[(int(q[2:]) - 1) % 3])
        merged = module.agree_inventory_views(collected, QMS, NODES)
        self.assertEqual(module.maintenance_target(merged, failover_qm="QM02"), "mq-b")
        self.assertEqual(merged["QM03"]["mq-c"], "Active")
        self.assertEqual(len(merged), 27)

    def test_reboot_rejects_host_active_for_even_one_of_27_qms(self):
        collected = inventory_views(lambda q: "mq-b" if q == "QM27" else "mq-a")
        merged = module.agree_inventory_views(collected, QMS, NODES)
        with self.assertRaises(ValueError):
            module.maintenance_target(merged, reboot_target="mq-b")
        self.assertEqual(module.maintenance_target(merged, reboot_target="mq-c"), "mq-c")

    def test_rejects_target_role_migration_during_approval(self):
        collected = inventory_views(lambda q: "mq-b" if q == "QM02" else "mq-a")
        merged = module.agree_inventory_views(collected, QMS, NODES)
        with self.assertRaises(ValueError):
            module.maintenance_target(merged, failover_qm="QM02", pinned="mq-a")

    def test_rejects_inconsistent_remote_roles_and_missing_qm(self):
        for corrupt in ("disagreement", "missing", "extra"):
            collected = inventory_views(lambda q: "mq-a")
            if corrupt == "disagreement":
                collected["mq-c"]["QM27"] = roles("mq-b")
            elif corrupt == "missing":
                del collected["mq-b"]["QM27"]
            else:
                collected["mq-b"]["UNREGISTERED"] = roles("mq-a")
            with self.subTest(corrupt=corrupt), self.assertRaises(ValueError):
                module.agree_inventory_views(collected, QMS, NODES)

    def test_outage_only_selected_qm_and_two_survivors_have_quorum(self):
        collected = inventory_views(lambda q: "mq-b" if q == "QM01" else "mq-a",
                                    "QM01", "mq-a")
        merged = module.agree_inventory_views(collected, QMS, NODES, "QM01", "mq-a")
        self.assertEqual(merged["QM01"], {"mq-b": "Active", "mq-c": "Replica"})
        self.assertEqual(merged["QM02"], {"mq-a": "Active", "mq-b": "Replica", "mq-c": "Replica"})
        collected["mq-b"]["QM02"] = roles("mq-b", "mq-a")
        with self.assertRaises(ValueError):
            module.agree_inventory_views(collected, QMS, NODES, "QM01", "mq-a")

    def test_controller_cli_honors_reboot_guard_without_mq_or_systemctl(self):
        collected = inventory_views(lambda q: "mq-b" if q == "QM27" else "mq-a")
        cmd = [sys.executable, str(ROOT / "acceptance/check-add-qm.py"),
               "--inventory-qms", json.dumps(QMS), "--nodes", json.dumps(NODES),
               "--views-stdin", "--reboot-target"]
        refused = subprocess.run(cmd + ["mq-b"], input=json.dumps(collected),
                                 capture_output=True, text=True)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("Replica for every QM", refused.stderr)
        allowed = subprocess.run(cmd + ["mq-c"], input=json.dumps(collected),
                                 capture_output=True, text=True)
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertEqual(json.loads(allowed.stdout)["target"], "mq-c")

    def test_unknown_local_queue_manager_blocks_maintenance(self):
        def fake_run(argv):
            if argv[-1] != "/opt/mqm/bin/dspmq":
                raise AssertionError("Unexpected status command after membership mismatch")
            return "\n".join(f"QMNAME({q}) STATUS(Running)" for q in QMS + ["UNREGISTERED"])
        with patch.object(module, "run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "inventory"):
                module.check_inventory(QMS, NODES, "mq-a", "/opt/mqm")

    def test_disruptive_add_qm_acceptance_blocks_hidden_registered_qm(self):
        plan = {"nodes": NODES, "qm": {"name": "QM27"}, "fingerprint": "a" * 64,
                "existing": [{"name": q} for q in QMS[:-1]]}
        def fake_run(argv):
            self.assertEqual(argv[-1], "/opt/mqm/bin/dspmq")
            return "\n".join(f"QMNAME({q}) STATUS(Running)" for q in QMS + ["UNREGISTERED"])
        with patch.object(module, "run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "inventory"):
                module.check(plan, "mq-a", "/opt/mqm", "/var/mqm",
                             require_complete_registry=True)

    def test_monitor_stopped_but_mq_still_running_blocks_outage(self):
        def fake_run(argv):
            if argv[-1] == "/opt/mqm/bin/dspmq":
                return "\n".join(f"QMNAME({q}) STATUS(Running)" for q in QMS)
            raise AssertionError("Unexpected command before stop verification")
        with patch.object(module, "run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "not ended"):
                module.check_inventory(QMS, NODES, "mq-a", "/opt/mqm", "QM01", "mq-a")

    def test_local_outage_readback_checks_every_other_qm(self):
        def fake_run(argv):
            if argv[-1] == "/opt/mqm/bin/dspmq":
                return "\n".join(f"QMNAME({q}) STATUS({'Ended normally' if q == 'QM01' else 'Running'})" for q in QMS)
            if argv[0] == "systemctl":
                expected = "is-enabled" if argv[1] == "is-enabled" else "is-active"
                if argv[1] != expected:
                    raise AssertionError("Unexpected systemctl command")
                return "enabled" if expected == "is-enabled" else "active"
            qm = argv[argv.index("-m")+1]
            return view(qm, "mq-a", "mq-a")
        with patch.object(module, "run", side_effect=fake_run), patch.object(
            subprocess, "run", return_value=subprocess.CompletedProcess([], 3, "inactive\n", "")
        ):
            checked = module.check_inventory(QMS, NODES, "mq-a", "/opt/mqm", "QM01", "mq-a")
        self.assertEqual(len(checked), 26)
        self.assertNotIn("QM01", checked)
        self.assertEqual(checked["QM27"]["mq-a"], "Active")


if __name__ == "__main__":
    unittest.main(verbosity=2)

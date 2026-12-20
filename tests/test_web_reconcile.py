import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "monitoring"))
import autodiscovery

SPEC = importlib.util.spec_from_file_location("web_reconcile", ROOT / "monitoring" / "web_reconcile.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

ACTIVE = """QMNAME(FRA_FDCS) ROLE(Active) INSTANCE(fra02) INSYNC(yes) QUORUM(3/3) GRPLSN(<0:0:20:10578>) GRPROLE(Live)
 INSTANCE(fra02) ROLE(Active) REPLADDR(mq02.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra03) ROLE(Replica) REPLADDR(mq03.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
"""


class WebTestHelpers:
    def policy(self, directory, qmgr="FRA_FDCS"):
        base = {
            "qm": {"name": qmgr},
            "nodes": {"mq01": {}, "mq02": {}, "mq03": {}},
        }
        plan = {"base": base, "config": {"channel_name": "FOURVM.WEB.SVRCONN"}}
        return {
            "approved": True, "qmgr": qmgr, "node": "mq02", "plan": plan,
            "mq_bin": "/custom/mqm/bin",
            "mq_data_root": "/custom/data",
            "mq_installation": "CustomInstall",
            "remote_dir": f"/var/mqm/web/installations/Installation1/servers/mqweb/fourvm-security/remote/{qmgr}",
            "remote_config": "/var/mqm/web/installations/Installation1/remoteqmgrs.json",
            "remote_key": "/var/mqm/web/installations/Installation1/servers/mqweb/fourvm-security/remote-key",
            "verify_helper": "/opt/mq-exporter/add_qm_web_verify.py",
            "register_helper": "/opt/mq-exporter/register_remote.py",
            "state_file": str(pathlib.Path(directory) / "state.json"),
            "checkpoint_dir": str(pathlib.Path(directory) / "checkpoints"),
        }

    def snapshot(self, directory, role="Active", quorum="3/3", status="Normal", observed=None):
        raw = ACTIVE.replace("QUORUM(3/3)", f"QUORUM({quorum})")
        raw = raw.replace("HASTATUS(Normal)", f"HASTATUS({status})", 1)
        item = autodiscovery.parse_nativeha(raw, "FRA_FDCS")
        if role == "Replica":
            raw = ACTIVE.replace("ROLE(Active) INSTANCE(fra02)", "ROLE(Replica) INSTANCE(fra01)")
            raw = raw.replace(" INSTANCE(fra02) ROLE(Active)", " INSTANCE(fra01) ROLE(Replica)")
            raw = raw.replace(" INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01.example.net)",
                              " INSTANCE(fra02) ROLE(Active) REPLADDR(mq02.example.net)", 1)
            item = autodiscovery.parse_nativeha(raw, "FRA_FDCS")
        return {
            "schema_version": 1, "node": "mq02",
            "boot_id": autodiscovery.boot_id(),
            "observed_at_epoch": observed if observed is not None else int(__import__("time").time()),
            "queue_managers": [item],
        }

    def write_snapshot(self, directory, snapshot):
        path = pathlib.Path(directory) / "state.json"
        autodiscovery.atomic_write_state(path, snapshot)
        return path


class WebPolicyTests(WebTestHelpers, unittest.TestCase):
    def test_load_approved_policy_and_reject_node_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            path = pathlib.Path(d) / "policy.json"
            path.write_text(json.dumps(policy))
            path.chmod(0o640)
            loaded = MODULE.load_policy(path, "FRA_FDCS", "mq02", expected_owner_uid=__import__("os").geteuid())
            self.assertTrue(loaded["approved"])
            with self.assertRaises(ValueError):
                MODULE.load_policy(path, "FRA_FDCS", "mq03", expected_owner_uid=__import__("os").geteuid())

    def test_policy_requires_explicit_approval_and_exact_qm(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            policy["approved"] = False
            path = pathlib.Path(d) / "policy.json"
            path.write_text(json.dumps(policy))
            path.chmod(0o640)
            with self.assertRaises(ValueError):
                MODULE.load_policy(path, "FRA_FDCS", "mq02")

    def test_policy_symlink_and_group_writable_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            real = pathlib.Path(d) / "real.json"
            real.write_text(json.dumps(policy))
            real.chmod(0o640)
            link = pathlib.Path(d) / "policy.json"
            link.symlink_to(real)
            with self.assertRaises(ValueError):
                MODULE.load_policy(link, "FRA_FDCS", "mq02")
            link.unlink()
            real.chmod(0o660)
            with self.assertRaises(ValueError):
                MODULE.load_policy(real, "FRA_FDCS", "mq02", expected_owner_uid=__import__("os").geteuid())

    def test_only_fully_healthy_three_member_group_is_eligible(self):
        with tempfile.TemporaryDirectory() as d:
            snap = self.snapshot(d)
            item = MODULE.healthy_nativeha_for_web(snap, "FRA_FDCS")
            self.assertEqual(item["role"], "Active")
            with self.assertRaises(ValueError):
                MODULE.healthy_nativeha_for_web(self.snapshot(d, quorum="2/3"), "FRA_FDCS")
            with self.assertRaises(ValueError):
                MODULE.healthy_nativeha_for_web(self.snapshot(d, status="Synchronizing"), "FRA_FDCS")

    def test_replica_node_can_be_eligible_when_group_view_is_healthy(self):
        with tempfile.TemporaryDirectory() as d:
            item = MODULE.healthy_nativeha_for_web(self.snapshot(d, role="Replica"), "FRA_FDCS")
            self.assertEqual(item["role"], "Replica")

    def test_previous_boot_snapshot_is_rejected_even_when_timestamp_is_fresh(self):
        with tempfile.TemporaryDirectory() as d:
            snapshot = self.snapshot(d)
            snapshot["boot_id"] = "00000000-0000-0000-0000-000000000000"
            with self.assertRaises(ValueError):
                MODULE.healthy_nativeha_for_web(snapshot, "FRA_FDCS")

    def test_stale_qm_in_fresh_snapshot_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            snapshot = self.snapshot(d)
            snapshot["queue_managers"][0]["observed_at_epoch"] = snapshot["observed_at_epoch"] - 120
            with self.assertRaisesRegex(ValueError, "per-QM"):
                MODULE.healthy_nativeha_for_web(snapshot, "FRA_FDCS")

    def test_stale_snapshot_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            old = int(__import__("time").time()) - 600
            with self.assertRaises(ValueError):
                MODULE.healthy_nativeha_for_web(self.snapshot(d, observed=old), "FRA_FDCS")


class WebReconcileTests(WebTestHelpers, unittest.TestCase):
    def test_exact_existing_registration_is_noop_and_checkpointed(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            self.write_snapshot(d, self.snapshot(d))
            preflight = subprocess.CompletedProcess([], 0, b"WEB PREFLIGHT VERIFIED", b"")
            result = subprocess.CompletedProcess([], 0, b"REMOTE REGISTRATION READBACK: PASS", b"")
            with patch.object(MODULE, "read_credential", return_value=b"a" * 64), patch.object(MODULE, "helper", side_effect=[preflight, result]) as run:
                self.assertEqual(MODULE.reconcile(policy, "/credential"), "already_registered")
                self.assertEqual(run.call_count, 2)
            checkpoint = pathlib.Path(d) / "checkpoints" / "FRA_FDCS.json"
            self.assertTrue(checkpoint.is_file())
            with patch.object(MODULE, "helper") as run:
                self.assertEqual(MODULE.reconcile(policy, "/missing/credential"), "cooldown")
                run.assert_not_called()

    def test_missing_registration_runs_preflight_then_add_and_readback(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            self.write_snapshot(d, self.snapshot(d))
            preflight = subprocess.CompletedProcess([], 0, b"WEB PREFLIGHT VERIFIED", b"")
            missing = subprocess.CompletedProcess([], 10, b"REMOTE DEFINITION ABSENT", b"")
            added = subprocess.CompletedProcess([], 0, b"REMOTE REGISTRATION READBACK: PASS", b"")
            with patch.object(MODULE, "read_credential", return_value=b"a" * 64), \
                 patch.object(MODULE, "helper", side_effect=[preflight, missing, added]) as run:
                self.assertEqual(MODULE.reconcile(policy, "/credential"), "registered")
                self.assertEqual(run.call_count, 3)
                args = run.call_args_list[0].args[0]
                self.assertIn("--active", args)
                for flag, value in (("--mq-bin", "/custom/mqm/bin"),
                                    ("--mq-data-root", "/custom/data"),
                                    ("--mq-installation", "CustomInstall")):
                    self.assertEqual(args[args.index(flag) + 1], value)

    def test_registration_busy_is_retryable_without_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            self.write_snapshot(d, self.snapshot(d))
            preflight = subprocess.CompletedProcess([], 0, b"WEB PREFLIGHT VERIFIED", b"")
            busy = subprocess.CompletedProcess([], 11, b"", b"")
            with patch.object(MODULE, "read_credential", return_value=b"a" * 64), patch.object(MODULE, "helper", side_effect=[preflight, busy]):
                self.assertEqual(MODULE.reconcile(policy, "/credential"), "registration_busy")
            self.assertFalse((pathlib.Path(d) / "checkpoints" / "FRA_FDCS.json").exists())

    def test_conflicting_existing_definition_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            self.write_snapshot(d, self.snapshot(d))
            preflight = subprocess.CompletedProcess([], 0, b"WEB PREFLIGHT VERIFIED", b"")
            conflict = subprocess.CompletedProcess([], 5, b"READBACK_STOP=identifier_mismatch", b"")
            with patch.object(MODULE, "read_credential", return_value=b"a" * 64), patch.object(MODULE, "helper", side_effect=[preflight, conflict]) as run:
                with self.assertRaisesRegex(RuntimeError, "existing_remote_definition_conflict"):
                    MODULE.reconcile(policy, "/credential")
                self.assertEqual(run.call_count, 2)

    def test_missing_registration_on_unhealthy_group_does_not_mutate(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            self.write_snapshot(d, self.snapshot(d, quorum="2/3"))
            missing = subprocess.CompletedProcess([], 10, b"REMOTE DEFINITION ABSENT", b"")
            with patch.object(MODULE, "helper", return_value=missing) as run:
                with self.assertRaises(ValueError):
                    MODULE.reconcile(policy, "/credential")
                run.assert_not_called()

    def test_preflight_failure_never_attempts_remote_registration(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            self.write_snapshot(d, self.snapshot(d))
            failed_preflight = subprocess.CompletedProcess([], 1, b"WEB_PREFLIGHT_STOP=truststore", b"")
            with patch.object(MODULE, "read_credential", return_value=b"a" * 64):
                with patch.object(MODULE, "helper", return_value=failed_preflight) as run:
                    with self.assertRaisesRegex(RuntimeError, "web_preflight_failed"):
                        MODULE.reconcile(policy, "/credential")
                    self.assertEqual(run.call_count, 1)
            self.assertFalse((pathlib.Path(d) / "checkpoints" / "FRA_FDCS.json").exists())

    def test_add_failure_does_not_checkpoint_or_claim_success(self):
        with tempfile.TemporaryDirectory() as d:
            policy = self.policy(d)
            self.write_snapshot(d, self.snapshot(d))
            preflight = subprocess.CompletedProcess([], 0, b"WEB PREFLIGHT VERIFIED", b"")
            missing = subprocess.CompletedProcess([], 10, b"REMOTE DEFINITION ABSENT", b"")
            failed_add = subprocess.CompletedProcess([], 1, b"REGISTER_STOP=command_failed", b"")
            with patch.object(MODULE, "read_credential", return_value=b"a" * 64):
                with patch.object(MODULE, "helper", side_effect=[preflight, missing, failed_add]) as run:
                    with self.assertRaisesRegex(RuntimeError, "web_registration_failed"):
                        MODULE.reconcile(policy, "/credential")
                    self.assertEqual(run.call_count, 3)
            self.assertFalse((pathlib.Path(d) / "checkpoints" / "FRA_FDCS.json").exists())

    def test_credential_symlink_and_bad_secret_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            real = pathlib.Path(d) / "real"
            real.write_bytes(b"a" * 64)
            real.chmod(0o400)
            link = pathlib.Path(d) / "cred"
            link.symlink_to(real)
            with self.assertRaises(ValueError):
                MODULE.read_credential(link)
            link.unlink()
            real.chmod(0o600)
            real.write_bytes(b"not-a-secret")
            with self.assertRaises(ValueError):
                MODULE.read_credential(real)


if __name__ == "__main__":
    unittest.main(verbosity=2)

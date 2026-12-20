import importlib.util
import json
import pathlib
import tempfile
import subprocess
import signal
import threading
from unittest.mock import patch
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("autodiscovery", ROOT / "monitoring" / "autodiscovery.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

ACTIVE = """QMNAME(FRA_FDCS) ROLE(Active) INSTANCE(fra02) INSYNC(yes) QUORUM(3/3) GRPLSN(<0:0:20:10578>)
 INSTANCE(fra02) ROLE(Active) REPLADDR(mq02.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
 INSTANCE(fra03) ROLE(Replica) REPLADDR(mq03.example.net) CONNACTV(yes) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)
"""


class DiscoveryParserTests(unittest.TestCase):
    def test_parse_multiple_qms_sorted(self):
        self.assertEqual(MODULE.parse_local_qm_listing(
            "QMNAME(ZETA) STATUS(Running)\nQMNAME(QM01) STATUS(Ended normally)\n"
        ), ["QM01", "ZETA"])

    def test_empty_listing_is_valid(self):
        self.assertEqual(MODULE.parse_local_qm_listing(""), [])

    def test_duplicate_and_invalid_qm_names_rejected(self):
        for output in ("QMNAME(QM01) STATUS(Running)\nQMNAME(QM01) STATUS(Running)",
                       "QMNAME(bad-name) STATUS(Running)"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                MODULE.parse_local_qm_listing(output)

    def test_active_nativeha_view(self):
        state = MODULE.parse_nativeha(ACTIVE, "FRA_FDCS")
        self.assertEqual(state["role"], "Active")
        self.assertTrue(state["healthy_local_active"])
        self.assertEqual(state["quorum_members"], 3)
        self.assertEqual(len(state["members"]), 3)

    def test_replica_nativeha_view(self):
        raw = ACTIVE.replace("ROLE(Active) INSTANCE(fra02)", "ROLE(Replica) INSTANCE(fra01)")
        raw = raw.replace(" INSTANCE(fra02) ROLE(Active)", " INSTANCE(fra01) ROLE(Replica)")
        raw = raw.replace(" INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01.example.net)",
                          " INSTANCE(fra02) ROLE(Active) REPLADDR(mq02.example.net)", 1)
        state = MODULE.parse_nativeha(raw, "FRA_FDCS")
        self.assertEqual(state["role"], "Replica")
        self.assertFalse(state["healthy_local_active"])

    def test_reject_incomplete_or_conflicting_nativeha_views(self):
        cases = [
            ACTIVE.replace("INSTANCE(fra03) ROLE(Replica)", "INSTANCE(fra02) ROLE(Replica)"),
            ACTIVE.replace("HASTATUS(Normal)", "HASTATUS(Bogus)", 1),
            ACTIVE.replace("ROLE(Replica)", "ROLE(Bogus)", 1),
            ACTIVE.replace("BACKLOG(0)", "BACKLOG(-1)", 1),
        ]
        for raw in cases:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                MODULE.parse_nativeha(raw, "FRA_FDCS")

    def test_quorum_loss_is_observed_but_never_marked_healthy(self):
        state = MODULE.parse_nativeha(ACTIVE.replace("QUORUM(3/3)", "QUORUM(1/3)"), "FRA_FDCS")
        self.assertEqual(state["quorum_members"], 1)
        self.assertFalse(state["healthy_local_active"])

    def test_documented_not_configured_role_is_classified_explicitly(self):
        raw = "QMNAME(LOCALQM) ROLE(Not configured) INSTANCE() INSYNC() QUORUM() GRPLSN() GRPNAME() GRPROLE(Not configured)"
        state = MODULE.parse_nativeha(raw, "LOCALQM")
        self.assertEqual(state["classification"], "not_nativeha")
        self.assertEqual(state["state"], "not_nativeha")

    def test_documented_transitional_health_and_case_insensitive_sync(self):
        raw = ACTIVE.replace("INSYNC(yes)", "INSYNC(Yes)").replace("HASTATUS(Normal)", "HASTATUS(Synchronizing)", 1)
        state = MODULE.parse_nativeha(raw, "FRA_FDCS")
        self.assertEqual(state["ha_status"], "Synchronizing")
        self.assertFalse(state["healthy_local_active"])

    def test_group_lsn_is_optional_observation(self):
        state = MODULE.parse_nativeha(ACTIVE.replace("GRPLSN(<0:0:20:10578>)", ""), "FRA_FDCS")
        self.assertIsNone(state["group_lsn"])

    def test_reject_wrong_qm_and_unknown_role(self):
        with self.assertRaises(ValueError):
            MODULE.parse_nativeha(ACTIVE, "OTHER")
        unknown = "QMNAME(FRA_FDCS) ROLE(Unknown) INSTANCE(fra03) INSYNC(no) QUORUM(0/3) GRPLSN() GRPNAME() GRPROLE(Live)"
        state = MODULE.parse_nativeha(unknown, "FRA_FDCS")
        self.assertEqual(state["role"], "Unknown")
        self.assertFalse(state["healthy_local_active"])



class DiscoveryExecutionTests(unittest.TestCase):
    def test_discovers_each_local_qm_and_classifies_non_nativeha(self):
        listing = subprocess.CompletedProcess([], 5, "QMNAME(QM01) STATUS(Running)\nQMNAME(QM02) STATUS(Running)\n", "")
        nativeha = subprocess.CompletedProcess([], 5, ACTIVE.replace("FRA_FDCS", "QM01"), "")
        not_nativeha = subprocess.CompletedProcess([], 5,
            "QMNAME(QM02) ROLE(Not configured) INSTANCE() INSYNC() QUORUM() GRPLSN() GRPNAME() GRPROLE(Not configured)", "")
        with patch.object(MODULE.Path, "is_file", return_value=True), patch.object(MODULE, "run_command", side_effect=[listing, nativeha, not_nativeha]), patch.object(MODULE, "boot_id", return_value="12345678-1234-1234-1234-123456789abc"), patch.object(MODULE.socket, "gethostname", return_value="mq02"), patch.object(MODULE.time, "time", return_value=1700000000):
            state = MODULE.discover("/opt/mqm/bin")
        self.assertEqual([x["qmgr"] for x in state["queue_managers"]], ["QM01", "QM02"])
        self.assertEqual(state["queue_managers"][0]["role"], "Active")
        self.assertEqual(state["queue_managers"][1]["classification"], "not_nativeha")
        self.assertEqual(state["queue_managers"][1]["state"], "not_nativeha")

    def test_27_queue_managers_each_get_independent_observation(self):
        names = [f"QM{i:02d}" for i in range(1, 28)]
        listing = subprocess.CompletedProcess([], 5, "".join(f"QMNAME({name}) STATUS(Running)\n" for name in names), "")
        results = [listing] + [subprocess.CompletedProcess([], 5, ACTIVE.replace("FRA_FDCS", name), "") for name in names]
        with patch.object(MODULE.Path, "is_file", return_value=True), patch.object(MODULE, "run_command", side_effect=results) as run:
            state = MODULE.discover("/opt/mqm/bin")
        MODULE.validate_state(state)
        self.assertEqual([x["qmgr"] for x in state["queue_managers"]], names)
        self.assertEqual(run.call_count, 28)
        self.assertTrue(all(x["classification"] == "nativeha" for x in state["queue_managers"]))

    def test_one_timeout_does_not_hide_other_queue_managers(self):
        listing = subprocess.CompletedProcess([], 5, "QMNAME(QM01) STATUS(Running)\nQMNAME(QM02) STATUS(Running)\n", "")
        nativeha = subprocess.CompletedProcess([], 5, ACTIVE.replace("FRA_FDCS", "QM02"), "")
        with patch.object(MODULE.Path, "is_file", return_value=True), patch.object(
            MODULE, "run_command", side_effect=[listing, subprocess.TimeoutExpired(["dspmq"], 8), nativeha]
        ):
            state = MODULE.discover("/opt/mqm/bin")
        MODULE.validate_state(state)
        first, second = state["queue_managers"]
        self.assertEqual(first["classification"], "unknown")
        self.assertEqual(second["role"], "Active")
        self.assertIn("observed_at_epoch", second)

    def test_run_command_uses_argv_and_bounded_timeout_without_shell(self):
        result = subprocess.CompletedProcess([], 0, "ok", "")
        argv = ["/opt/mqm/bin/dspmq", "-o", "all"]
        with patch.object(MODULE.subprocess, "run", return_value=result) as run:
            self.assertEqual(MODULE.run_command(argv, 8).stdout, "ok")
        args, kwargs = run.call_args
        self.assertEqual(args[0], argv)
        self.assertEqual(kwargs["timeout"], 8)
        self.assertNotIn("shell", kwargs)

    def test_run_command_timeout_is_propagated(self):
        with patch.object(MODULE.subprocess, "run", side_effect=subprocess.TimeoutExpired(["dspmq"], 8)):
            with self.assertRaises(subprocess.TimeoutExpired):
                MODULE.run_command(["/opt/mqm/bin/dspmq"], 8)

    def test_shutdown_event_stops_before_partial_snapshot_write(self):
        stop = threading.Event()
        stop.set()
        listing = subprocess.CompletedProcess([], 5, "QMNAME(QM01) STATUS(Running)\n", "")
        with patch.object(MODULE.Path, "is_dir", return_value=True):
            with patch.object(MODULE.Path, "is_file", return_value=True):
                with patch.object(MODULE, "run_command", return_value=listing) as run:
                    with self.assertRaises(InterruptedError):
                        MODULE.discover("/opt/mqm/bin", stop_event=stop)
                    self.assertEqual(run.call_count, 1)

    def test_main_exits_cleanly_on_sigterm(self):
        with tempfile.TemporaryDirectory() as d:
            config = {"mq_bin": "/opt/mqm/bin", "state_file": str(pathlib.Path(d) / "state.json"),
                      "poll_interval_seconds": 10}
            def trigger_signal(cfg, stop_event=None):
                signal.raise_signal(signal.SIGTERM)
                return {"queue_managers": []}
            with patch.object(MODULE, "load_config", return_value=config):
                with patch.object(MODULE, "poll_once", side_effect=trigger_signal):
                    with patch.object(MODULE.sys, "argv", ["autodiscovery.py", "--config", "unused"]):
                        self.assertEqual(MODULE.main(), 0)

    def test_main_rejects_second_instance_lock(self):
        with tempfile.TemporaryDirectory() as d:
            config = {"mq_bin": "/opt/mqm/bin", "state_file": str(pathlib.Path(d) / "state.json"),
                      "poll_interval_seconds": 10}
            with patch.object(MODULE, "load_config", return_value=config):
                with patch.object(MODULE.fcntl, "flock", side_effect=BlockingIOError):
                    with patch.object(MODULE.sys, "argv", ["autodiscovery.py", "--config", "unused"]):
                        with self.assertRaises(SystemExit):
                            MODULE.main()

    def test_enumeration_failure_aborts_without_partial_state(self):
        failed = subprocess.CompletedProcess([], 1, "", "sensitive raw output")
        with patch.object(MODULE.Path, "is_file", return_value=True), \
             patch.object(MODULE, "run_command", return_value=failed):
            with self.assertRaises(RuntimeError):
                MODULE.discover("/opt/mqm/bin")


class ApprovedWebPolicyTests(unittest.TestCase):
    def test_only_root_owned_node_scoped_approved_policy_is_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            directory = pathlib.Path(d) / "web-policy"
            directory.mkdir(mode=0o750)
            policy = {"approved": True, "qmgr": "FRA_FDCS", "node": "mq02"}
            (directory / "FRA_FDCS.json").write_text(json.dumps(policy))
            (directory / "FRA_FDCS.json").chmod(0o640)
            self.assertEqual(MODULE.load_approved_qms(directory, "mq02", expected_owner_uid=__import__("os").geteuid()), ["FRA_FDCS"])
            self.assertEqual(MODULE.load_approved_qms(directory, "mq03", expected_owner_uid=__import__("os").geteuid()), [])

    def test_symlink_and_invalid_policy_are_never_approved(self):
        with tempfile.TemporaryDirectory() as d:
            directory = pathlib.Path(d) / "web-policy"
            directory.mkdir(mode=0o750)
            target = pathlib.Path(d) / "target.json"
            target.write_text(json.dumps({"approved": True, "qmgr": "QM01", "node": "mq02"}))
            (directory / "QM01.json").symlink_to(target)
            (directory / "bad.json").write_text("{bad")
            (directory / "bad.json").chmod(0o640)
            self.assertEqual(MODULE.load_approved_qms(directory, "mq02", expected_owner_uid=__import__("os").geteuid()), [])


class ReconciliationStateTests(unittest.TestCase):
    def observation(self, qm="FRA_FDCS", role="Active", observed=1700000000,
                    boot="12345678-1234-1234-1234-123456789abc"):
        raw = ACTIVE.replace("FRA_FDCS", qm)
        if role == "Replica":
            raw = raw.replace("ROLE(Active) INSTANCE(fra02)", "ROLE(Replica) INSTANCE(fra01)")
            raw = raw.replace(" INSTANCE(fra02) ROLE(Active)", " INSTANCE(fra01) ROLE(Replica)")
            raw = raw.replace(" INSTANCE(fra01) ROLE(Replica) REPLADDR(mq01.example.net)",
                              " INSTANCE(fra02) ROLE(Active) REPLADDR(mq02.example.net)", 1)
        item = MODULE.parse_nativeha(raw, qm)
        return {"schema_version": 1, "node": "mq02", "boot_id": boot,
                "observed_at_epoch": observed, "queue_managers": [item]}

    def test_new_qm_is_pending_approval_by_default(self):
        current = self.observation()
        events = MODULE.reconcile_observation(None, current)
        qmgr_event = next(x for x in events if x["qmgr"] == "FRA_FDCS")
        self.assertEqual(qmgr_event["event"], "discovered_pending_approval")
        self.assertEqual(qmgr_event["policy"], "pending_approval")

    def test_approved_qm_still_requires_web_prerequisites(self):
        current = self.observation()
        events = MODULE.reconcile_observation(None, current, ["FRA_FDCS"])
        qmgr_event = next(x for x in events if x["qmgr"] == "FRA_FDCS")
        self.assertEqual(qmgr_event["event"], "approved_qm_discovered")
        self.assertEqual(qmgr_event["policy"], "web_prerequisites_required")

    def test_role_change_is_reported_without_mutation(self):
        previous = self.observation(role="Active")
        current = self.observation(role="Replica", observed=1700000030)
        events = MODULE.reconcile_observation(previous, current, ["FRA_FDCS"])
        qmgr_event = next(x for x in events if x["qmgr"] == "FRA_FDCS")
        self.assertEqual(qmgr_event["event"], "role_changed")
        self.assertEqual((qmgr_event["previous_role"], qmgr_event["current_role"]),
                         ("Active", "Replica"))

    def test_reboot_stale_state_and_removed_qm_block_mutations(self):
        previous = self.observation(observed=1700000000)
        current = self.observation(qm="QM02", observed=1700004000,
                                   boot="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        events = MODULE.reconcile_observation(previous, current, ["QM02"])
        event_names = {x["event"] for x in events}
        self.assertIn("node_rebooted", event_names)
        self.assertIn("previous_observation_stale", event_names)
        self.assertIn("not_seen_in_current_enumeration", event_names)
        self.assertTrue(all(x["policy"] in {"block_mutations", "web_prerequisites_required",
                                            "pending_approval"} for x in events))

    def test_different_node_observations_cannot_be_merged_locally(self):
        previous = self.observation()
        current = self.observation()
        current["node"] = "mq03"
        with self.assertRaises(ValueError):
            MODULE.reconcile_observation(previous, current)


class StateStoreTests(unittest.TestCase):
    def sample(self):
        return {
            "schema_version": 1, "node": "mq01", "boot_id": "12345678-1234-1234-1234-123456789abc",
            "observed_at_epoch": 1700000000,
            "queue_managers": [{"qmgr": "QM01", "classification": "unknown",
                                "state": "unknown", "reason": "nativeha_query_failed"}]
        }

    def test_atomic_write_and_load_private_file(self):
        with tempfile.TemporaryDirectory() as d:
            target = pathlib.Path(d) / "state.json"
            MODULE.atomic_write_state(target, self.sample())
            self.assertEqual(MODULE.load_state(target), self.sample())
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_missing_state_returns_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(MODULE.load_state(pathlib.Path(d) / "missing.json"))

    def test_reject_symlink_and_permissive_file(self):
        with tempfile.TemporaryDirectory() as d:
            target = pathlib.Path(d) / "state.json"
            real = pathlib.Path(d) / "real.json"
            real.write_text(json.dumps(self.sample()))
            target.symlink_to(real)
            with self.assertRaises(ValueError):
                MODULE.load_state(target)
            target.unlink()
            target.write_text(json.dumps(self.sample()))
            target.chmod(0o644)
            with self.assertRaises(ValueError):
                MODULE.load_state(target)

    def test_reject_corrupt_or_invalid_schema(self):
        with tempfile.TemporaryDirectory() as d:
            target = pathlib.Path(d) / "state.json"
            target.write_text("{bad")
            target.chmod(0o600)
            with self.assertRaises(ValueError):
                MODULE.load_state(target)
            with self.assertRaises(ValueError):
                MODULE.validate_state({"schema_version": 99})

    def test_reject_corrupt_nativeha_fields_in_persisted_state(self):
        valid = MODULE.parse_nativeha(ACTIVE, "FRA_FDCS")
        valid.update(state="observed")
        state = {"schema_version": 1, "node": "mq02",
                 "boot_id": "12345678-1234-1234-1234-123456789abc",
                 "observed_at_epoch": 1700000000, "queue_managers": [valid]}
        MODULE.validate_state(state)
        broken = json.loads(json.dumps(state))
        broken["queue_managers"][0]["quorum_total"] = 9
        with self.assertRaises(ValueError):
            MODULE.validate_state(broken)

    def test_reject_duplicate_qm_and_invalid_classification(self):
        data = self.sample()
        data["queue_managers"].append(dict(data["queue_managers"][0]))
        with self.assertRaises(ValueError):
            MODULE.validate_state(data)
        data = self.sample()
        data["queue_managers"][0]["classification"] = "standalone"
        with self.assertRaises(ValueError):
            MODULE.validate_state(data)

    def test_reject_invalid_node_identity(self):
        with tempfile.TemporaryDirectory() as d:
            target = pathlib.Path(d) / "config.json"
            target.write_text(json.dumps({
                "mq_bin": "/opt/mqm/bin", "state_file": "/var/lib/mq/state.json",
                "poll_interval_seconds": 30, "node_identity": "../mq01"
            }))
            target.chmod(0o600)
            with self.assertRaises(ValueError):
                MODULE.load_config(str(target))

    def test_reject_relative_web_policy_directory(self):
        with tempfile.TemporaryDirectory() as d:
            target = pathlib.Path(d) / "config.json"
            target.write_text(json.dumps({
                "mq_bin": "/opt/mqm/bin", "state_file": "/var/lib/mq/state.json",
                "poll_interval_seconds": 30, "web_policy_dir": "relative/policies"
            }))
            target.chmod(0o600)
            with self.assertRaises(ValueError):
                MODULE.load_config(str(target))

    def test_reject_config_with_unsafe_poll_interval(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "config.json"
            p.write_text(json.dumps({"mq_bin": "/opt/mqm/bin", "state_file": "/var/lib/mq/state.json",
                                     "poll_interval_seconds": 1}))
            p.chmod(0o600)
            with self.assertRaises(ValueError):
                MODULE.load_config(str(p))


if __name__ == "__main__":
    unittest.main(verbosity=2)

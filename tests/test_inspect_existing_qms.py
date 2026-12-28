import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "audit", Path(__file__).resolve().parents[1] / "bin/inspect_existing_qms.py")
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def fixture():
    nodes = {"node-a": "instance-a", "node-b": "instance-b", "node-c": "instance-c"}
    peers = [{"INSTANCE": instance, "ROLE": "Active" if n == "node-b" else "Replica",
              "INSYNC": "yes", "BACKLOG": "0", "HASTATUS": "Normal"}
             for n, instance in nodes.items()]
    views = {}
    for node, instance in nodes.items():
        header = {"QMNAME": "EXAMPLE", "INSTANCE": instance,
                  "ROLE": "Active" if node == "node-b" else "Replica",
                  "QUORUM": "3/3", "INSYNC": "yes"}
        views[node] = {"node": node, "instance": instance, "registry_ok": True,
                       "web": {"state": "read", "entries": []},
                       "qms": {"EXAMPLE": {"status": "Running" if node == "node-b" else "Replica",
                                           "native": {"header": header, "peers": copy.deepcopy(peers)}}}}
    active = views["node-b"]["qms"]["EXAMPLE"]
    active.update(qmgr={"CHLAUTH": "ENABLED", "CONNAUTH": "AUTH"},
                  auth={"AUTHTYPE": "IDPWOS", "ADOPTCTX": "YES"},
                  channels=[{"CHANNEL": "APP.SVRCONN", "CHLTYPE": "SVRCONN",
                             "SSLCAUTH": "OPTIONAL", "SSLCIPH": "TLS"},
                            {"CHANNEL": "WEB.SVRCONN", "CHLTYPE": "SVRCONN",
                             "SSLCAUTH": "REQUIRED", "SSLCIPH": "TLS"}],
                  rules=[{"CHLAUTH": "APP.SVRCONN", "TYPE": "USERMAP",
                          "CHCKCLNT": "REQUIRED", "USERSRC": "MAP"},
                         {"CHLAUTH": "WEB.SVRCONN", "TYPE": "SSLPEERMAP",
                          "USERSRC": "MAP"}])
    return {"nodes": nodes, "views": views, "expectations": {
        "EXAMPLE": {"application_channels": ["APP.SVRCONN"], "web_channels": ["WEB.SVRCONN"]}}}


class AuditTests(unittest.TestCase):
    def test_healthy_password_app_and_missing_web(self):
        p = fixture()
        p["views"]["node-b"]["qms"]["EXAMPLE"]["channels"].pop()
        result = audit.evaluate(p)["queue_managers"]["EXAMPLE"]
        self.assertEqual(result["ha"], "healthy")
        self.assertEqual(result["application_policy"]["APP.SVRCONN"], "os_password_rule_observed")
        self.assertEqual(result["next_review"], "review_web_only_enrollment")

    def test_multiple_active_qms_on_different_nodes(self):
        p = fixture()
        for node, view in p["views"].items():
            second = copy.deepcopy(view["qms"]["EXAMPLE"])
            second["native"]["header"]["QMNAME"] = "SECOND"
            for peer in second["native"]["peers"]:
                peer["ROLE"] = "Active" if peer["INSTANCE"] == p["nodes"]["node-a"] else "Replica"
            second["native"]["header"]["ROLE"] = "Active" if node == "node-a" else "Replica"
            view["qms"]["SECOND"] = second
        result = audit.evaluate(p)["queue_managers"]
        self.assertEqual(result["SECOND"]["active_nodes"], ["node-a"])
        self.assertEqual(result["EXAMPLE"]["active_nodes"], ["node-b"])

    def test_degraded_and_split_brain_never_recommend_enrollment(self):
        for change in ("quorum", "split", "missing"):
            p = fixture()
            if change == "quorum":
                p["views"]["node-a"]["qms"]["EXAMPLE"]["native"]["header"]["QUORUM"] = "2/3"
            elif change == "split":
                p["views"]["node-a"]["qms"]["EXAMPLE"]["native"]["header"]["ROLE"] = "Active"
            else:
                del p["views"]["node-a"]["qms"]["EXAMPLE"]
            result = audit.evaluate(p)["queue_managers"]["EXAMPLE"]
            self.assertNotEqual(result["ha"], "healthy")
            self.assertEqual(result["next_review"], "review_ha_before_changes")

    def test_registration_is_not_proof_of_web_connection(self):
        p = fixture()
        for v in p["views"].values():
            v["web"]["entries"] = [{"qm": "EXAMPLE", "name": "remote", "mutual_tls": True}]
        self.assertEqual(audit.evaluate(p)["queue_managers"]["EXAMPLE"]["next_review"],
                         "verify_live_web_and_application")
        p["views"]["node-a"]["web"]["entries"][0]["mutual_tls"] = False
        self.assertEqual(audit.evaluate(p)["queue_managers"]["EXAMPLE"]["next_review"],
                         "review_partial_web_configuration")

    def test_unknown_and_duplicate_registration(self):
        p = fixture()
        p["views"]["node-a"]["web"]["state"] = "unknown"
        self.assertEqual(audit.evaluate(p)["queue_managers"]["EXAMPLE"]["next_review"],
                         "review_web_registration")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "remoteqmgrs.json"
            path.write_text(json.dumps({"connections": [
                {"qmgrName": "EXAMPLE", "uniqueName": "remote", "password": "secret"}]}))
            result = audit.web_registrations(path)
            self.assertNotIn("secret", json.dumps(result))
            path.write_text('{"connections": [{"qmgrName": "EXAMPLE"}]}')
            self.assertEqual(audit.web_registrations(path)["state"], "unknown")

    def test_mqsc_invocation_is_read_only(self):
        prefix = ["runuser", "-u", "mqm", "--", "/approved/bin/runmqsc"]
        with patch.object(audit, "invoke", return_value="All valid MQSC commands were processed.") as invoke:
            self.assertIsNotNone(audit.mqsc(prefix, "EXAMPLE", "DISPLAY QMGR CHLAUTH"))
        invoke.assert_called_once_with(prefix + ["EXAMPLE"], "DISPLAY QMGR CHLAUTH\n")

    def test_collect_uses_active_only_for_mqsc_and_redacts(self):
        calls = []
        native = ("QMNAME(EXAMPLE) ROLE(Active) INSTANCE(node-a) INSYNC(yes) QUORUM(3/3)\n"
                  "INSTANCE(node-a) ROLE(Active) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)\n")
        def invoke(argv, stdin=None):
            calls.append((argv, stdin))
            if argv[-1] == "/mq/bin/dspmq":
                return "QMNAME(EXAMPLE) STATUS(Running)\n"
            if "nativeha" in argv:
                return native
            if "systemctl" in argv:
                return "LoadState=loaded\nActiveState=active\nUnitFileState=enabled"
            if stdin and stdin.startswith("DISPLAY QMGR"):
                return "QMNAME(EXAMPLE) CHLAUTH(ENABLED) CONNAUTH(AUTH) SSLKEYR(private-path)\nAll valid MQSC commands were processed."
            if stdin and stdin.startswith("DISPLAY AUTHINFO"):
                return "AUTHTYPE(IDPWOS) CHCKCLNT(REQDADM) ADOPTCTX(YES)\nAll valid MQSC commands were processed."
            if stdin and stdin.startswith("DISPLAY CHANNEL"):
                return "CHANNEL(APP.SVRCONN) CHLTYPE(SVRCONN) SSLCIPH(TLS) SSLCAUTH(OPTIONAL)\nAll valid MQSC commands were processed."
            if stdin and stdin.startswith("DISPLAY CHLAUTH"):
                return "CHLAUTH(APP.SVRCONN) TYPE(USERMAP) CHCKCLNT(REQUIRED) USERSRC(MAP)\nAll valid MQSC commands were processed."
            return None
        with tempfile.TemporaryDirectory() as tmp, patch.object(audit, "invoke", side_effect=invoke):
            result = audit.collect("/mq/bin", "mqm", "node-a", "node-a",
                                   str(Path(tmp) / "missing.json"), "monitor@{qm}.service")
        self.assertEqual(result["qms"]["EXAMPLE"]["auth"]["AUTHTYPE"], "IDPWOS")
        self.assertNotIn("private-path", json.dumps(result))
        self.assertTrue(all(command is None or command.startswith("DISPLAY ") for _, command in calls))

    def test_identity_mismatch_rejected(self):
        p = fixture()
        p["views"]["node-a"]["instance"] = "other"
        with self.assertRaises(ValueError):
            audit.evaluate(p)


if __name__ == "__main__":
    unittest.main()

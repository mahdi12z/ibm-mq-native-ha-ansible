"""Offline guards for resuming an interrupted Web security enrollment."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import add_qm_web_verify as verifier


def rule(channel, **fields):
    return "CHLAUTH(" + channel + ") " + " ".join(f"{k}({v})" for k, v in fields.items())


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.channel = "TEST.WEB"
        self.cfg = {"channel_name": self.channel, "issuer_cn": "Remote CA",
                    "bridge_users": {str(i): "bridge" + str(i) for i in range(3)}}
        self.plan = {"base": {"qm": {"name": "QM"}}, "application_channel": "TEST.APP",
                     "application_issuer": "CN=App CA", "application_users": ["app"]}
        self.rules = [rule(c, TYPE="ADDRESSMAP", ADDRESS="*", USERSRC="NOACCESS")
                      for c in ("*", "SYSTEM.*", "SYSTEM.ADMIN.SVRCONN",
                                "SYSTEM.DEF.SVRCONN", "TEST.APP", self.channel)]
        self.rules.append(rule("TEST.APP", TYPE="SSLPEERMAP", SSLPEER="CN=app",
                               SSLCERTI="CN=App CA", MCAUSER="app", USERSRC="MAP", CHCKCLNT="ASQMGR"))
        self.rules.extend(rule(self.channel, TYPE="SSLPEERMAP", SSLPEER="CN="+u,
                               SSLCERTI="CN=Remote CA", MCAUSER=u, USERSRC="MAP", CHCKCLNT="ASQMGR")
                          for u in self.cfg["bridge_users"].values())

    def check(self, resume, channels="CHANNEL(TEST.APP) CHANNEL(SYSTEM.DEF.SVRCONN)"):
        def mqsc(command):
            return channels if command.startswith("DISPLAY CHANNEL") else "\n".join(self.rules)
        with patch.object(verifier, "active_context", return_value=(lambda: None, mqsc)), \
             patch.object(verifier, "read_authority", return_value=set()):
            return verifier.fresh_security(self.plan, self.cfg, "node", Path("/mq"), resume=resume)

    def test_exact_partial_rules_only_with_resume(self):
        self.check(True)
        with self.assertRaises(ValueError):
            self.check(False)

    def test_reject_existing_channel_and_changed_mapping(self):
        with self.assertRaises(ValueError):
            self.check(True, "CHANNEL(TEST.APP) CHANNEL(TEST.WEB)")
        self.rules[-1] = self.rules[-1].replace("CN=Remote CA", "CN=Other CA")
        with self.assertRaises(ValueError):
            self.check(True)

    def test_reject_missing_or_extra_web_rule(self):
        self.rules.pop()
        with self.assertRaises(ValueError):
            self.check(True)
        self.rules.append(rule(self.channel, TYPE="BLOCKUSER", USERLIST="*MQADMIN"))
        with self.assertRaises(ValueError):
            self.check(True)


if __name__ == "__main__":
    unittest.main()

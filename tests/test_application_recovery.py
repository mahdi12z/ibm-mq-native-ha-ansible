"""Fail-closed application recovery regression tests."""

import unittest
from unittest.mock import patch

import test_add_qm_application
import add_qm_app_objects as objects


class Recovery(unittest.TestCase):

    def setUp(self):
        self.fixture = test_add_qm_application.Application()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.p = self.fixture.prepared()
        self.node = next(iter(self.p["base"]["nodes"]))
        self.mq_bin = str(self.fixture.mq_bin)
        self.data_root = str(self.fixture.data_root)
        self.installation = "InstallTest"

    def rules(self):
        cfg = self.p["config"]
        channel = cfg["channel_name"]

        rows = [
            f"CHLAUTH({name}) TYPE(ADDRESSMAP) "
            "ADDRESS(*) USERSRC(NOACCESS) WARN(NO)"
            for name in (
                "*", "SYSTEM.*", "SYSTEM.ADMIN.SVRCONN",
                "SYSTEM.DEF.SVRCONN", channel
            )
        ]

        rows.append(
            "CHLAUTH(*) TYPE(BLOCKUSER) USERLIST(*MQADMIN) WARN(NO)"
        )

        for user in cfg["clients"]:
            name = user["name"]
            rows.append(
                f"CHLAUTH({channel}) TYPE(SSLPEERMAP) "
                f"SSLPEER(CN={name}) "
                f"SSLCERTI({self.p['client_issuer']}) "
                f"USERSRC(MAP) MCAUSER({name}) "
                "CHCKCLNT(ASQMGR) ADDRESS( )"
            )

        return "\n".join(rows)

    def verify_rules(self, raw):
        with patch.object(objects, "mqsc", return_value=raw):
            objects.verify_recovery_chlauth(self.p, self.node)

    def test_exact_rules_accepted(self):
        self.verify_rules(self.rules())

    def test_warning_only_deny_rejected(self):
        raw = self.rules().replace("WARN(NO)", "WARN(YES)", 1)
        with self.assertRaises(ValueError):
            self.verify_rules(raw)

    def test_restricted_mapping_address_rejected(self):
        raw = self.rules().replace("ADDRESS( )", "ADDRESS(10.*)")
        with self.assertRaises(ValueError):
            self.verify_rules(raw)

    def test_duplicate_fields_rejected(self):
        with self.assertRaises(ValueError):
            objects.fields("ROLE(Replica) ROLE(Active)")

    def test_extra_wildcard_allow_rejected(self):
        raw = self.rules() + (
            "\nCHLAUTH(APP.*) TYPE(ADDRESSMAP) "
            "ADDRESS(*) USERSRC(MAP) MCAUSER(nobody)"
        )
        with self.assertRaises(ValueError):
            self.verify_rules(raw)

    def test_wrong_issuer_rejected(self):
        raw = self.rules().replace(
            self.p["client_issuer"], "CN=unknown CA"
        )
        with self.assertRaises(ValueError):
            self.verify_rules(raw)

    def test_missing_privileged_block_rejected(self):
        raw = self.rules().replace(
            "USERLIST(*MQADMIN)", "USERLIST(nobody)"
        )
        with self.assertRaises(ValueError):
            self.verify_rules(raw)

    def test_duplicate_mapping_rejected(self):
        raw = self.rules()
        raw += "\n" + raw.splitlines()[-1]
        with self.assertRaises(ValueError):
            self.verify_rules(raw)

    def test_apply_never_implicitly_recovers(self):
        with patch.object(objects, "active"), \
             patch.object(objects, "verify_registered_installation"), \
             patch.object(objects, "check_conn_auth"), \
             patch.object(objects, "check_fresh",
                          side_effect=ValueError("Existing objects")), \
             patch.object(objects, "recover_existing") as recover, \
             patch.object(objects, "mqsc") as mqsc:

            with self.assertRaises(ValueError):
                objects.configure(self.p, self.node, "apply", self.mq_bin, self.data_root, self.installation)

            recover.assert_not_called()
            mqsc.assert_not_called()

    def test_failed_recovery_never_starts_listener(self):
        with patch.object(objects, "active"), \
             patch.object(objects, "verify_registered_installation"), \
             patch.object(objects, "check_conn_auth"), \
             patch.object(objects, "recover_existing",
                          side_effect=ValueError("Checkpoint mismatch")), \
             patch.object(objects, "mqsc") as mqsc:

            with self.assertRaises(ValueError):
                objects.configure(self.p, self.node, "recover", self.mq_bin, self.data_root, self.installation)

            mqsc.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)

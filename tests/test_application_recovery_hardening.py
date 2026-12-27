"""Regression tests for effective authority and rollback failures."""

import unittest
from unittest.mock import patch

import test_add_qm_application
import add_qm_app_objects as objects


class Hardening(unittest.TestCase):

    def setUp(self):
        self.fixture = test_add_qm_application.Application()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.p = self.fixture.prepared()
        self.node = next(iter(self.p["base"]["nodes"]))
        self.mq_bin = str(self.fixture.mq_bin)
        self.data_root = str(self.fixture.data_root)
        self.installation = "InstallTest"

    def test_effective_authority_rejects_excess_permissions(self):

        def run(command, *args, **kwargs):
            rights = ["connect", "inq"]

            if "-p" in args:
                rights.append("altusr")

            return (
                "following authorizations\n"
                + "\n".join("    " + x for x in rights)
                + "\n"
            )

        with patch.object(objects, "active"), \
             patch.object(objects, "run", side_effect=run):

            with self.assertRaisesRegex(ValueError, "least privilege"):
                objects.grant_or_verify(self.p, self.node, False)

    def test_unknown_authority_output_rejected(self):

        with patch.object(objects, "active"), \
             patch.object(objects, "run", return_value="unknown"):

            with self.assertRaisesRegex(ValueError, "Unknown OAM"):
                objects.grant_or_verify(self.p, self.node, False)

    def test_rollback_attempts_stop_even_if_alter_fails(self):

        events = []

        def mqsc(qm, node, statement):
            events.append(statement)

            if statement.startswith("ALTER LISTENER") \
                    and "CONTROL(MANUAL)" in statement:
                raise RuntimeError("Rollback ALTER failed")

        def verify(p, node, control):
            if control == "QMGR":
                raise ValueError("Final verification failed")

        with patch.object(objects, "active"), \
             patch.object(objects, "verify_registered_installation"), \
             patch.object(objects, "check_conn_auth"), \
             patch.object(objects, "recover_existing"), \
             patch.object(objects, "mqsc", side_effect=mqsc), \
             patch.object(objects, "verify", side_effect=verify), \
             patch.object(objects, "running"):

            with self.assertRaisesRegex(
                    RuntimeError, "rollback incomplete"):
                objects.configure(self.p, self.node, "recover", self.mq_bin, self.data_root, self.installation)

        self.assertIn(
            "STOP LISTENER('APP.LISTENER')",
            events
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

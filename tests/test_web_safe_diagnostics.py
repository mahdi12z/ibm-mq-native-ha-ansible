"""Regression tests for sanitized Web security diagnostics."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import add_qm_web_verify as web


class SafeDiagnostics(unittest.TestCase):
    def test_vendor_failure_never_contains_command_or_output(self):
        result = SimpleNamespace(returncode=10, stdout=b"AMQ8147E: sensitive object",
                                 stderr=b"secret credential")
        with patch.object(web.subprocess, "run", return_value=result):
            with self.assertRaises(web.VendorFailure) as caught:
                web.run(["runmqsc", "secret argument"])
        self.assertEqual(str(caught.exception), "MQ command failed")
        self.assertEqual(web.SAFE_FAILURE, "vendor_rc_10_amq8147e")

    def test_signal_and_unrecognized_output_are_sanitized(self):
        web.VendorFailure(-9, b"password=secret")
        self.assertEqual(web.SAFE_FAILURE, "vendor_rc_signal")

    def test_task_yaml_and_safe_assertion(self):
        import yaml
        tasks = yaml.safe_load((ROOT / "tasks/remote-security-enrollment.yml").read_text())
        active = next(t for t in tasks if t.get("register") == "web_active_enrollment")
        self.assertTrue(active["no_log"])
        self.assertFalse(active["failed_when"])
        report = next(t for t in tasks if t.get("name") == "Require Active enrollment success without exposing credentials")
        self.assertIn("WEB_FAILURE=", report["ansible.builtin.assert"]["fail_msg"])


if __name__ == "__main__":
    unittest.main()

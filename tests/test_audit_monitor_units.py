import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "inspect_existing_qms", Path(__file__).resolve().parents[1] / "bin/inspect_existing_qms.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class MonitorUnitTests(unittest.TestCase):
    def test_timer_and_service(self):
        for suffix in ("timer", "service"):
            with patch.object(audit, "invoke", return_value="LoadState=loaded\nActiveState=active\nUnitFileState=enabled\n") as call:
                result = audit.monitor_state("ibm-mq-monitoring@{qm}." + suffix, "QMTEST")
                self.assertEqual(result["state"], "observed")
                self.assertEqual(result["ActiveState"], "active")
                self.assertEqual(call.call_args.args[0][-1], "ibm-mq-monitoring@QMTEST." + suffix)

    def test_invalid_templates_never_execute(self):
        with patch.object(audit, "invoke") as call:
            for template in ("ibm@.timer", "ibm@{qm}.socket", "ibm@{qm};bad.timer"):
                self.assertEqual(audit.monitor_state(template, "QMTEST")["state"], "unknown")
            self.assertEqual(audit.monitor_state("", "QMTEST")["state"], "not_requested")
            call.assert_not_called()


if __name__ == "__main__":
    unittest.main()

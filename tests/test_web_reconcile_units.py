import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class SystemdWebReconcileUnitTests(unittest.TestCase):
    def test_autodiscovery_and_web_timer_units_parse(self):
        analyzer = shutil.which("systemd-analyze")
        if not analyzer:
            self.skipTest("systemd-analyze is not installed")
        with tempfile.TemporaryDirectory() as directory:
            temp = pathlib.Path(directory)
            (temp / "ibm-mq-autodiscovery.service").write_text(
                "[Unit]\nDescription=Test autodiscovery dependency\n"
                "[Service]\nType=oneshot\nExecStart=/usr/bin/true\n"
            )
            shutil.copyfile(
                ROOT / "roles/mq_monitoring/templates/ibm-mq-autodiscovery.service.j2",
                temp / "ibm-mq-autodiscovery-template.service",
            )
            shutil.copyfile(
                ROOT / "roles/mq_monitoring/templates/ibm-mq-web-reconcile@.service.j2",
                temp / "ibm-mq-web-reconcile@.service",
            )
            shutil.copyfile(
                ROOT / "roles/mq_monitoring/templates/ibm-mq-web-reconcile@.timer.j2",
                temp / "ibm-mq-web-reconcile@.timer",
            )
            result = subprocess.run(
                [analyzer, "verify",
                 str(temp / "ibm-mq-autodiscovery.service"),
                 str(temp / "ibm-mq-web-reconcile@.service"),
                 str(temp / "ibm-mq-web-reconcile@.timer")],
                capture_output=True, text=True, timeout=30, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)

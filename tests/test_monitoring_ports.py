import importlib.util
import pathlib
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATH = ROOT / "monitoring" / "check-ports.py"

spec = importlib.util.spec_from_file_location("check_ports", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PortOwnership(unittest.TestCase):

    def setUp(self):
        self.listeners = [
            'LISTEN 0 5 127.0.0.1:9160 0.0.0.0:* '
            'users:(("python3",pid=1001,fd=3))',
            'LISTEN 0 4096 127.0.0.1:9157 0.0.0.0:* '
            'users:(("mq_prometheus",pid=1002,fd=6))',
        ]

    def test_discovery_accepts_its_own_pid(self):
        mod.validate_port(self.listeners, 9160, {1001})

    def test_exporter_accepts_its_own_pid(self):
        mod.validate_port(self.listeners, 9157, {1002})

    def test_discovery_rejects_unknown_pid(self):
        with self.assertRaises(RuntimeError):
            mod.validate_port(self.listeners, 9160, {9999})

    def test_exporter_rejects_unknown_pid(self):
        with self.assertRaises(RuntimeError):
            mod.validate_port(self.listeners, 9157, {9999})

    def test_rejects_listener_without_process_identity(self):
        line = (
            'LISTEN 0 5 127.0.0.1:9160 '
            '0.0.0.0:* users:(("python3",fd=3))'
        )
        with self.assertRaises(RuntimeError):
            mod.validate_port([line], 9160, {1001})

    def test_rejects_listener_when_service_has_no_pid(self):
        with self.assertRaises(RuntimeError):
            mod.validate_port(self.listeners, 9160, set())

    def test_rejects_mixed_authorized_and_unauthorized_pids(self):
        line = (
            'LISTEN 0 5 127.0.0.1:9160 '
            '0.0.0.0:* users:(("python3",pid=1001,fd=3),'
            '("other",pid=2001,fd=4))'
        )
        with self.assertRaises(RuntimeError):
            mod.validate_port([line], 9160, {1001})

    def test_allows_unoccupied_port(self):
        mod.validate_port(self.listeners, 9161, set())

    @patch.object(mod.subprocess, "check_output")
    def test_main_accepts_discovery_and_active_exporter(self, command):
        def fake(argv, text=True):
            if argv[:3] == ["ss", "-H", "-lntp"]:
                return "\n".join(self.listeners)
            if "systemctl" in argv:
                unit = argv[2]
                return {
                    "ibm-mq-prometheus@QM01.service": "1002\n",
                    "ibm-mq-discovery.service": "1001\n",
                }[unit]
            raise AssertionError(argv)

        command.side_effect = fake

        mod.main(
            [{"name": "QM01", "port": 9157}],
            False,
            [9160],
            {"9160": "ibm-mq-discovery.service"},
        )

    @patch.object(mod.subprocess, "check_output")
    def test_main_rejects_wrong_discovery_owner(self, command):
        def fake(argv, text=True):
            if argv[:3] == ["ss", "-H", "-lntp"]:
                return "\n".join(self.listeners)
            if "systemctl" in argv:
                return "9999\n"
            raise AssertionError(argv)

        command.side_effect = fake

        with self.assertRaises(RuntimeError):
            mod.main(
                [{"name": "QM01", "port": 9157}],
                False,
                [9160],
                {"9160": "ibm-mq-discovery.service"},
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)

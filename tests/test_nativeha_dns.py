import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "roles" / "nativeha_prepare" / "files" / "configure-peers.py"
SPEC = importlib.util.spec_from_file_location("configure_peers", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class NativeHADNS(unittest.TestCase):
    def test_dns_peer_names_are_accepted(self):
        peers = {"mq01": "mq01.example.net(15102)", "mq02": "mq02.example.net(15102)", "mq03": "mq03.example.net(15102)"}
        MODULE.expected_peers(peers, "mq02")

    def test_ip_literals_are_rejected(self):
        peers = {"mq01": "10.10.0.1(15102)", "mq02": "mq02.example.net(15102)", "mq03": "mq03.example.net(15102)"}
        with self.assertRaisesRegex(ValueError, "DNS"):
            MODULE.expected_peers(peers, "mq02")

    def test_duplicate_dns_endpoints_are_rejected(self):
        peers = {"mq01": "mq01.example.net(15102)", "mq02": "mq01.example.net(15102)", "mq03": "mq03.example.net(15102)"}
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            MODULE.expected_peers(peers, "mq02")

    def test_invalid_dns_label_is_rejected(self):
        peers = {"mq01": "bad_name.example.net(15102)", "mq02": "mq02.example.net(15102)", "mq03": "mq03.example.net(15102)"}
        with self.assertRaisesRegex(ValueError, "DNS"):
            MODULE.expected_peers(peers, "mq02")


if __name__ == "__main__":
    unittest.main(verbosity=2)

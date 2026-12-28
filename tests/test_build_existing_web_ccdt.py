import importlib.util
from pathlib import Path
import unittest

p = Path(__file__).resolve().parents[1] / "bin" / "build-existing-web-ccdt.py"
spec = importlib.util.spec_from_file_location("builder", p)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Tests(unittest.TestCase):
    def setUp(self):
        self.c = dict(queue_manager="EXAMPLE", channel="EXAMPLE.WEB", port=12345,
                      nodes={"a": "a.example", "b": "b.example", "c": "c.example"})

    def test_three_endpoints(self):
        result = m.build(self.c)["channel"][0]["clientConnection"]
        self.assertEqual(result["queueManager"], "EXAMPLE")
        self.assertEqual(len(result["connection"]), 3)

    def test_duplicates_and_loopback(self):
        for host in ("a.example", "127.2.3.4", "localhost"):
            self.c["nodes"]["c"] = host
            with self.assertRaises(ValueError):
                m.build(self.c)

    def test_invalid_port_and_channel(self):
        self.c["port"] = 0
        with self.assertRaises(ValueError):
            m.build(self.c)
        self.c["port"] = 12345
        self.c["channel"] = "SYSTEM.BAD"
        with self.assertRaises(ValueError):
            m.build(self.c)

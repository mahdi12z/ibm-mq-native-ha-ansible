import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "mq_hosts", Path(__file__).resolve().parents[1] / "bin/mq-validate-hosts.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ManagedHostsTests(unittest.TestCase):
    def setUp(self):
        self.entries = [{"name": "mq.example.test", "address": "192.0.2.1"}]

    def test_existing_unmanaged_conflict(self):
        with self.assertRaises(ValueError):
            module.validate({"entries": self.entries, "existing": "192.0.2.2 mq.example.test"})

    def test_managed_block_can_change(self):
        existing = module.BEGIN + "\n192.0.2.2 mq.example.test\n" + module.END
        self.assertEqual(module.validate({"entries": self.entries, "existing": existing}),
                         {"mq.example.test": "192.0.2.1"})

    def test_malformed_block_rejected(self):
        with self.assertRaises(ValueError):
            module.validate({"entries": self.entries, "existing": module.BEGIN})

    def test_duplicate_requested_mapping_rejected(self):
        with self.assertRaises(ValueError):
            module.validate({"entries": self.entries + [
                {"name": "MQ.example.test", "address": "192.0.2.2"}], "existing": ""})

    def test_invalid_name_or_address_rejected(self):
        for entry in [{"name": "bad name", "address": "192.0.2.1"},
                      {"name": "mq.example.test", "address": "::1"}]:
            with self.assertRaises(ValueError):
                module.validate({"entries": [entry], "existing": ""})


if __name__ == "__main__":
    unittest.main()

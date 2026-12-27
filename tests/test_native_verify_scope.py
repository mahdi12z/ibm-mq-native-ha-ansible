import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class NativeScope(unittest.TestCase):
    def test_native_failover_uses_native_verification_twice(self):
        source = (ROOT / 'acceptance/native-failover.yml').read_text()
        self.assertEqual(source.count('import_playbook: ../native-verify.yml'), 2)
        self.assertNotIn('import_playbook: ../verify.yml', source)
        self.assertIn('Type HAFAIL', source)
        self.assertIn('always:', source)
        self.assertIn('tasks/native-ha-health.yml', source)

    def test_remote_delegation_has_explicit_connection(self):
        task = (ROOT / 'acceptance/tasks/native-ha-health.yml').read_text()
        failover = (ROOT / 'acceptance/native-failover.yml').read_text()
        self.assertIn("hostvars[ha_node].ansible_connection", task)
        self.assertEqual(failover.count("hostvars[ha_pinned_active].ansible_connection"), 3)

    def test_native_scope_and_full_web_verification(self):
        native = (ROOT / 'native-verify.yml').read_text()
        full = (ROOT / 'verify.yml').read_text()
        for required in ('QUORUM(3/3)', 'mqmonitor@', 'role cardinality'):
            self.assertIn(required, native)
        for excluded in ('dspmqweb', 'remote-readback.yml', 'nginx'):
            self.assertNotIn(excluded, native)
        self.assertIn('remote-readback.yml', full)
        self.assertIn('nginx', full)

if __name__ == '__main__':
    unittest.main()

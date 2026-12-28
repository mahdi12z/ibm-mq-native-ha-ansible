import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]

class RollingReloadTests(unittest.TestCase):
    def test_explicit_scope_and_confirmation(self):
        play = (ROOT / "acceptance/rolling-qm-reload.yml").read_text()
        yaml.safe_load(play)
        self.assertIn("rolling_qm not in early_adopt_protected_qms", play)
        self.assertIn("rolling_approved | default(false) | bool", play)
        self.assertIn("consent.user_input | trim == 'RELOAD'", play)
        self.assertIn("selectattr('value','equalto','Replica')", play)

    def test_single_unit_and_recovery(self):
        step = (ROOT / "acceptance/tasks/rolling-qm-step.yml").read_text()
        yaml.safe_load(step)
        self.assertIn('name: "mqmonitor@{{ rolling_qm }}.service"', step)
        self.assertIn("always:", step)
        self.assertIn("ha_agreement.roles == initial_roles", step)
        self.assertIn("native-ha-health.yml", step)
        self.assertNotIn("ansible.builtin.reboot", step)

if __name__ == "__main__":
    unittest.main()

import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
spec = importlib.util.spec_from_file_location('web_verify', ROOT / 'bin/add_qm_web_verify.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ResumeTests(unittest.TestCase):
    def test_existing_channel_requires_explicit_resume(self):
        plan = {'base': {'qm': {'name': 'TESTQM'}}, 'application_channel': 'APP.SVRCONN'}
        config = {'channel_name': 'WEB.SVRCONN'}
        class ReachedRules(Exception):
            pass
        def mqsc(command):
            if command.startswith('DISPLAY CHANNEL'):
                return 'CHANNEL(APP.SVRCONN) CHANNEL(WEB.SVRCONN)'
            raise ReachedRules()
        with patch.object(module, 'active_context', return_value=(lambda: None, mqsc)):
            with self.assertRaises(ValueError):
                module.fresh_security(plan, config, 'node', Path('/var/mqm'))
            with self.assertRaises(ReachedRules):
                module.fresh_security(plan, config, 'node', Path('/var/mqm'), resume=True)


if __name__ == '__main__':
    unittest.main()

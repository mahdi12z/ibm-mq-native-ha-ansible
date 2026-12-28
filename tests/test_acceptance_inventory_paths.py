import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('health', ROOT/'acceptance/check-add-qm.py')
health = importlib.util.module_from_spec(spec)
spec.loader.exec_module(health)


class Paths(unittest.TestCase):
    def test_canonical_roots(self):
        for path in ('/srv/ibm/mq', '/data/mq', '/opt/mqm'):
            self.assertTrue(health.canonical_root(path))
        for path in ('/', 'relative/mq', '/a/../mq', '/a//mq', '/a/', '/a/./mq'):
            self.assertFalse(health.canonical_root(path))

    def test_inventory_probe_uses_custom_install_root(self):
        # Stop at the first remote command; argv is the contract under test.
        with patch.object(health, 'run', side_effect=RuntimeError('probe')) as run:
            with self.assertRaises(RuntimeError):
                health.check_inventory(['CUSTOM_QM'], ['node-a','node-b','node-c'],
                                       'node-a', '/srv/ibm/mq')
            self.assertEqual(run.call_args.args[0][-1], '/srv/ibm/mq/bin/dspmq')


if __name__ == '__main__':
    unittest.main()

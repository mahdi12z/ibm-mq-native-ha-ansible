import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'web_identity_state', Path(__file__).resolve().parents[1] / 'bin/web-identity-state.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class IdentityStateTests(unittest.TestCase):
    def test_rejects_invalid_names_before_lookup(self):
        for name in ('root', 'mqm', 'bad;command', '../name'):
            with self.assertRaises(ValueError):
                module.state(name)

    def test_absent(self):
        with patch.object(module.pwd, 'getpwnam', side_effect=KeyError), \
             patch.object(module.grp, 'getgrnam', side_effect=KeyError):
            self.assertEqual(module.state('webuser'), 'absent')

    def test_existing_shared_group_is_rejected(self):
        user = SimpleNamespace(pw_uid=900, pw_gid=900, pw_shell='/usr/sbin/nologin')
        group = SimpleNamespace(gr_gid=900, gr_mem=['other'])
        with patch.object(module.pwd, 'getpwnam', return_value=user), \
             patch.object(module.grp, 'getgrnam', return_value=group), \
             patch.object(module.os, 'getgrouplist', return_value=[900]):
            with self.assertRaises(ValueError):
                module.state('webuser')


if __name__ == '__main__':
    unittest.main()

import importlib.util
import pathlib
import unittest
from unittest.mock import patch
from types import SimpleNamespace
ROOT=pathlib.Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module
apt=load('offline','bin/install-offline-debs.py')
adopt=load('adopt','bin/check-preinstalled-mq.py')
class Recovery(unittest.TestCase):
    def test_removal_rejected(self):
        with self.assertRaises(ValueError): apt.validate_plan('Remv systemd [1]')
    def test_downgrade_rejected(self):
        with patch.object(apt,'run',return_value=SimpleNamespace(returncode=0)):
            with self.assertRaises(ValueError): apt.validate_plan('Inst example [2] (1 local)')
    def test_noop(self):
        self.assertFalse(apt.validate_plan('0 upgraded, 0 newly installed'))
    def test_install(self):
        self.assertTrue(apt.validate_plan('Inst example (1 local)\nConf example (1 local)'))
    def test_mq_primary_parse(self):
        self.assertEqual(adopt.field('Primary:     No\n','Primary'),['No'])
    def test_source_hash_not_required(self):
        self.assertNotIn('sha256sum --check --quiet SHA256SUMS',(ROOT/'bin/run').read_text())
if __name__=='__main__': unittest.main(verbosity=2)

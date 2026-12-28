import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import yaml

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
import existing_qm_web as ew


class Plan(unittest.TestCase):
    def test_local_schema_only(self):
        ew.local_schema({'properties':{'ref':{'$ref':'#/definitions/foo'}}})
        with self.assertRaises(ValueError):
            ew.local_schema({'allOf':[{'$ref':'https://example.invalid/schema'}]})

    def test_playbook_never_provisions_app_or_restarts(self):
        plays=yaml.safe_load((ROOT/'existing-qm-web.yml').read_text())
        self.assertEqual([p['hosts'] for p in plays],['localhost','mq_nodes'])
        source=(ROOT/'existing-qm-web.yml').read_text()
        for forbidden in ('runmqsc','REFRESH SECURITY','systemd_service:', 'endmqm','crtmqm','setmqaut'):
            self.assertNotIn(forbidden,source)
        self.assertIn('--inventory-qms',source)
        self.assertIn('existing_web_phase',source)

    def test_schema_guard_before_registration(self):
        source=(ROOT/'existing-qm-web.yml').read_text()
        self.assertLess(source.index('Verify live security'),source.index('Install only absent CCDT'))
        self.assertLess(source.index('Check selected registration'),source.index('Install only absent CCDT'))


if __name__=='__main__':
    unittest.main()

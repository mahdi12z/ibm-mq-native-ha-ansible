import hashlib
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
from add_qm_web import web_identities, web_plan
import test_add_qm_web

class RemotePKIIdentityIntegration(unittest.TestCase):
    def test_legacy_fingerprint_unchanged(self):
        fixture = test_add_qm_web.WebPlan(); fixture.setUp()
        p = web_plan(fixture.base, fixture.config)
        expected = {'base': fixture.base, 'config': {k:v for k,v in fixture.config.items() if k != 'authorize_web'}, 'state_dir': str(Path(fixture.base['state_dir']) / 'web')}
        self.assertEqual(p['fingerprint'], hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest())
    def test_order_and_closed_gate(self):
        p = {'base': {'nodes': {'z': {}, 'a': {}, 'b': {}}}, 'config': {}}
        self.assertEqual(web_identities(p), {'a':'mqrweb1','b':'mqrweb2','z':'mqrweb3'})
        p['config']['identities'] = {'a':'bridgea','b':'bridgeb','z':'bridgez'}
        with self.assertRaises(ValueError): web_identities(p)

import copy
import unittest
import test_add_qm_application as fixture_module
import add_qm_app_objects as objects
from add_qm_app import application_plan, remote_users

class IdentitySecurity(unittest.TestCase):
    def setUp(self):
        fixture=fixture_module.Application();fixture.setUp();self.fixture=fixture
    def test_controller_collision_and_unchanged_plan(self):
        f=self.fixture
        p=application_plan(f.base,f.cfg)
        self.assertNotIn('remote_admin_identities',p)
        cfg=copy.deepcopy(f.cfg)
        cfg['clients'][0]['name']=next(iter(remote_users(f.base).values()))
        with self.assertRaises(ValueError):application_plan(f.base,cfg)
    def test_target_rejects_missing_duplicate_and_collision(self):
        p=self.fixture.prepared()
        for mapping in (None, {n:'duplicate' for n in p['base']['nodes']},
                        {n:v for n,v in zip(p['base']['nodes'],['orderapp','bridge_b','bridge_c'])}):
            q=dict(p,remote_admin_identities=mapping)
            with self.assertRaises(ValueError):objects.commands(q, '/tmp')
    def test_target_accepts_valid_dynamic_mapping(self):
        p=self.fixture.prepared()
        p['remote_admin_identities']={n:v for n,v in zip(p['base']['nodes'],['bridge_a','bridge_b','bridge_c'])}
        with self.assertRaises(ValueError): objects.commands(p, '/tmp')
        p['base']=dict(p['base'], remote_admin_identities=p['remote_admin_identities'])
        self.assertIn('SSLCAUTH(REQUIRED)','\n'.join(objects.commands(p, '/tmp')))

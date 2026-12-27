import copy
import sys
import unittest
from pathlib import Path
import yaml
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
from remote_identity_inventory import candidate
from check_contract import validate

class InventoryIdentityTests(unittest.TestCase):
    def setUp(self):
        self.inv = yaml.safe_load((ROOT/'inventories/example/hosts.yml').read_text())
        self.site = yaml.safe_load((ROOT/'inventories/example/group_vars/all/site.yml').read_text())
        self.nodes = self.inv['all']['children']['mq_nodes']['hosts']
        self.mapping = dict(zip(sorted(self.nodes), ['bridge_e','bridge_w','bridge_c']))

    def test_candidate_no_mutation(self):
        self.site['remote_admin_identities'] = self.mapping
        before = copy.deepcopy((self.inv,self.site))
        self.assertEqual(candidate(self.inv,self.site),self.mapping)
        self.assertEqual((self.inv,self.site),before)
        validate(self.inv,self.site)

    def test_legacy_explicit(self):
        with self.assertRaises(ValueError): candidate(self.inv,self.site)
        self.assertEqual(set(candidate(self.inv,self.site,legacy=True)),set(self.nodes))

    def test_invalid_and_collision(self):
        for mapping in (None, {}, dict.fromkeys(self.nodes,'same')):
            self.site['remote_admin_identities']=mapping
            with self.assertRaises(ValueError): candidate(self.inv,self.site,legacy=True)
        self.site['remote_admin_identities']=self.mapping
        with self.assertRaises(ValueError): candidate(self.inv,self.site,occupied=['bridge_e'])

    def test_safety_gate_preserved(self):
        self.site['remote_admin_identities']=self.mapping
        self.site['mq_application_mtls_required']=False
        with self.assertRaises(ValueError): candidate(self.inv,self.site)

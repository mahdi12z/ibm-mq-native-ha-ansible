import copy
import sys
import unittest
from pathlib import Path
import yaml
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
from prepare import plan
from remote_identity import resolve

class InitialIdentityPlan(unittest.TestCase):
    def setUp(self):
        self.inv = yaml.safe_load((ROOT/'inventories/example/hosts.yml').read_text())
        self.site = yaml.safe_load((ROOT/'inventories/example/group_vars/all/site.yml').read_text())
        self.sec = yaml.safe_load((ROOT/'security.example.yml').read_text())
        self.nodes = self.inv['all']['children']['mq_nodes']['hosts']

    def test_legacy_plan_and_order(self):
        p = plan(self.inv,self.site,self.sec)
        for qm in self.site['mq_queue_managers']:
            for node, identity in resolve(self.nodes,legacy=True).items():
                self.assertEqual(p['endpoints'][f"remote-{qm['name']}-{node}"]['cn'],identity)
        inv = copy.deepcopy(self.inv)
        inv['all']['children']['mq_nodes']['hosts'] = dict(reversed(list(self.nodes.items())))
        self.assertEqual(p,plan(inv,self.site,self.sec))

    def test_reserved_collision(self):
        for field in ('client_identities','web_accounts'):
            sec = copy.deepcopy(self.sec)
            sec[field][0]['name'] = next(iter(resolve(self.nodes,legacy=True).values()))
            if field == 'client_identities':
                sec[field][0]['certificate_dn'] = 'CN='+sec[field][0]['name']
            with self.assertRaises(ValueError): plan(self.inv,self.site,sec)

    def test_custom_map_drives_initial_certificates(self):
        mapping = dict(zip(sorted(self.nodes), ['bridge_a','bridge_b','bridge_c']))
        self.site['remote_admin_identities'] = mapping
        p = plan(self.inv,self.site,self.sec)
        for qm in self.site['mq_queue_managers']:
            for node, identity in mapping.items():
                self.assertEqual(p['endpoints'][f"remote-{qm['name']}-{node}"]['cn'], identity)
        self.site['remote_admin_identities'] = dict.fromkeys(self.nodes, 'duplicate')
        with self.assertRaises(ValueError): plan(self.inv,self.site,self.sec)

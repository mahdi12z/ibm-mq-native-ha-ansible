import unittest
from pathlib import Path
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from test_release import fixture
from prepare import plan, resolve_plan_identities
ROOT=Path(__file__).resolve().parents[1]
class Consumers(unittest.TestCase):
    def test_plan_mapping_and_drift(self):
        inv,site,sec=fixture(); p=plan(inv,site,sec)
        mapping=resolve_plan_identities(p)
        self.assertEqual(set(mapping),set(inv['all']['children']['mq_nodes']['hosts']))
        endpoint=next(v for v in p['endpoints'].values() if v['trust_domain'].startswith('remote-admin-'))
        p['endpoints']['extra']=dict(endpoint,cn='different')
        with self.assertRaises(ValueError): resolve_plan_identities(p)
    def test_template_dynamic_and_fail_closed(self):
        inv,site,sec=fixture(); env=Environment(loader=FileSystemLoader(ROOT/'templates'),undefined=StrictUndefined)
        t=env.get_template('application.mqsc.j2'); kwargs=dict(qm=site['mq_queue_managers'][0],mq_data_root='/var/mqm',security_inputs=sec,release_lab_queue='LAB.TEST')
        mapping={'z':'bridgez','a':'bridgea','b':'bridgeb'}
        result=t.render(**kwargs,hostvars={'localhost':{'approved_remote_identities':mapping}})
        for name in mapping.values(): self.assertIn("MCAUSER('"+name+"')",result)
        self.assertNotIn('mqrweb',result)
        with self.assertRaises(Exception): t.render(**kwargs)
    def test_consumers_and_gate(self):
        for name in ('site.yml','audit.yml','tasks/remote-oam.yml','templates/application.mqsc.j2'):
            s=(ROOT/name).read_text(); self.assertNotIn('mqrweb',s); self.assertIn('approved_remote_identities',s)
            if name.endswith('.yml'): yaml.safe_load(s)
        gate=(ROOT/'controller-gate.yml').read_text(); yaml.safe_load(gate)
        self.assertLess(gate.index('--identity-output'),gate.index('release_controller_approved: true'))

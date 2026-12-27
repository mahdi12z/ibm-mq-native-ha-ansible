"""Approved late DNS overlay preserves legacy Add plans and all signed inputs."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
from add_qm_app import application_plan, client_dns, require_same_client_dns, ccdt as app_ccdt
from add_qm_web import web_plan, ccdt as web_ccdt
from add_qm_plan import plan
from sign_add_qm import write_new
import test_bulk_qm
import test_add_qm_web
import bulk_qm
import late_application_plan as late

class LateDNS(unittest.TestCase):
    def setUp(self):
        f=test_bulk_qm.BulkQM(); f.setUp(); self.addCleanup(f.doCleanups)
        f.config['queue_managers']=[{'name':'FUTURE_42'}]
        for host in f.inv['all']['children']['mq_nodes']['hosts'].values():
            host.pop('mq_client_connection_host',None)
        self.result=bulk_qm.build_plan(f.inv,f.site,f.config)
        bulk_qm.initialize(self.result,f.inv)
        self.state=f.state
        self.step=self.result['steps'][0]
        self.base=plan(f.inv,self.step['site'],self.step['request'])
        self.stamp=Path(self.base['state_dir'])/'add-plan.json'
        write_new(self.stamp,json.dumps(self.base).encode())
        bulk_qm.write_progress(self.result,{'FUTURE_42':'complete'})
        self.mapping={n:f'edge-{i}.example.net' for i,n in enumerate(self.base['nodes'])}
        self.app=dict(authorize_application=False,listener_name='TEST.LISTENER',channel_name='TEST.CHANNEL',
                      queues=[dict(name='TEST.QUEUE',max_depth=10)],
                      clients=[dict(name='futureapp',permissions={'TEST.QUEUE':['put']})],
                      server_ca_sha256='b'*64,client_ca_sha256='c'*64,client_endpoints=self.mapping)
        mock=patch.object(late,'verify_certificates'); self.addCleanup(mock.stop); mock.start()

    def test_freeze_existing_batch_without_changing_original_bytes(self):
        paths=[self.state/'plan.json',self.state/'progress.json',self.stamp,self.state/'FUTURE_42/inventory/hosts.yml']
        before=[x.read_bytes() for x in paths]
        p=late.freeze(self.state,'FUTURE_42',self.app)
        self.assertEqual(p['base'],self.base)
        self.assertEqual(p,late.freeze(self.state,'FUTURE_42',self.app))
        self.assertEqual(before,[x.read_bytes() for x in paths])
        self.assertEqual([x['host'] for x in app_ccdt(p)['channel'][0]['clientConnection']['connection']],list(self.mapping.values()))
        with self.assertRaises(ValueError):
            late.freeze(self.state,'FUTURE_42',dict(self.app,client_endpoints={n:'new-'+v for n,v in self.mapping.items()}))

    def test_invalid_missing_duplicate_or_unapproved_dns(self):
        bad=[None,{},dict.fromkeys(self.mapping,'same.example.net'),
             dict(self.mapping,extra='extra.example.net'),
             {n:'127.0.0.1' for n in self.mapping},
             {n:'not-a-fqdn' for n in self.mapping}]
        for mapping in bad:
            with self.subTest(mapping=mapping),self.assertRaises(ValueError):
                application_plan(self.base,dict(self.app,client_endpoints=mapping))
        cfg=dict(self.app); del cfg['client_endpoints']
        with self.assertRaises(ValueError): application_plan(self.base,cfg)

    def test_no_override_of_explicit_inventory(self):
        base=copy.deepcopy(self.base)
        for n,h in base['nodes'].items(): h['mq_client_connection_host']=self.mapping[n]
        cfg=dict(self.app); del cfg['client_endpoints']
        p=application_plan(base,cfg)
        body=dict(p); fp=body.pop('fingerprint')
        self.assertEqual(fp,hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest())
        self.assertNotIn('client_endpoints',p['config'])
        with self.assertRaises(ValueError):
            application_plan(base,dict(cfg,client_endpoints={n:'other-'+v for n,v in self.mapping.items()}))
        del next(iter(base['nodes'].values()))['mq_client_connection_host']
        with self.assertRaises(ValueError): application_plan(base,self.app)

    def test_same_web_contract_and_stable_ccdt(self):
        f=test_add_qm_web.WebPlan();f.setUp()
        cfg=dict(f.config,client_endpoints=self.mapping)
        cfg['node_client_sha256']={n:str(i+1)*64 for i,n in enumerate(self.mapping)}
        cfg['node_server_sha256']={n:str(i+4)*64 for i,n in enumerate(self.mapping)}
        base=copy.deepcopy(self.base);base['ca_sha256']='d'*64
        p=web_plan(base,cfg)
        require_same_client_dns(base,self.app,cfg)
        self.assertEqual({x['host'] for x in web_ccdt(p)['channel'][0]['clientConnection']['connection']},set(self.mapping.values()))
        changed=dict(cfg,client_endpoints={n:'new-'+v for n,v in self.mapping.items()})
        with self.assertRaises(ValueError): require_same_client_dns(base,self.app,changed)
        reordered=dict(self.app,client_endpoints=dict(reversed(list(self.mapping.items()))))
        self.assertEqual(app_ccdt(application_plan(self.base,self.app)),app_ccdt(application_plan(self.base,reordered)))

if __name__=='__main__': unittest.main()

import copy
from unittest.mock import patch
import test_bulk_qm
import bulk_qm
import late_application_plan as late
from add_qm_plan import plan
from sign_add_qm import write_new
import json
import unittest

class LatePlan(unittest.TestCase):
    def setUp(self):
        fixture = test_bulk_qm.BulkQM(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        self.state = fixture.state
        fixture.config['queue_managers'] = [{'name':'FUTURE_42'}]
        # Use explicit DNS for the application contract.
        for name, host in fixture.inv['all']['children']['mq_nodes']['hosts'].items():
            host['mq_client_connection_host'] = name+'.example.test'
        self.result = bulk_qm.build_plan(fixture.inv, fixture.site, fixture.config)
        bulk_qm.initialize(self.result, fixture.inv)
        self.step = self.result['steps'][0]
        base = plan(fixture.inv,self.step['site'],self.step['request'])
        from pathlib import Path
        write_new(Path(base['state_dir'])/'add-plan.json',json.dumps(base).encode())
        bulk_qm.write_progress(self.result,{'FUTURE_42':'complete'})
        self.config = dict(authorize_application=False,listener_name='TEST.LISTENER',channel_name='TEST.CHANNEL',queues=[dict(name='TEST.QUEUE',max_depth=10)],clients=[dict(name='futureapp',permissions={'TEST.QUEUE':['put']})],server_ca_sha256='b'*64,client_ca_sha256='c'*64)
        mock=patch.object(late,'verify_certificates'); self.addCleanup(mock.stop); mock.start()
    def test_freeze_resume_and_drift(self):
        before=[(self.state/n).read_bytes() for n in ('plan.json','progress.json')]
        p=late.freeze(self.state,'FUTURE_42',self.config)
        self.assertEqual(p,late.freeze(self.state,'FUTURE_42',self.config))
        self.assertEqual(before,[(self.state/n).read_bytes() for n in ('plan.json','progress.json')])
        with self.assertRaises(ValueError): late.freeze(self.state,'FUTURE_42',dict(self.config,channel_name='OTHER.CHANNEL'))
    def test_reject_approval_unknown_and_incomplete(self):
        with self.assertRaises(ValueError): late.freeze(self.state,'FUTURE_42',dict(self.config,authorize_application=True))
        with self.assertRaises(ValueError): late.freeze(self.state,'UNKNOWN',self.config)
        bulk_qm.write_progress(self.result,{'FUTURE_42':'pending'})
        with self.assertRaises(ValueError): late.freeze(self.state,'FUTURE_42',self.config)

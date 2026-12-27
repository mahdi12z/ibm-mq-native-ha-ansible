import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
import late_remote_batch as batch
from bulk_qm import write_exact,write_inventory


class Batch(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        d=Path(t.name)
        self.a=SimpleNamespace(batch=d,manifest=d/'manifest.yml',ask_pass=True,ask_become_pass=True)
        self.result={'state_dir':str(d),'inventory':{'hosts':'fixture'},'steps':[]}
        self.cfg={}
        for i,qm in enumerate(('FUTURE_42','PAYMENT_X')):
            q=d/qm; q.mkdir(mode=0o700)
            inv=q/'inventory'; req=q/'request.yml'; site={'fixture':i}
            request={'queue_manager':{'name':qm}}
            write_inventory(inv,self.result['inventory'],site); write_exact(req,request)
            self.result['steps'].append({'inventory_path':str(inv),'request_path':str(req),
                                         'site':site,'request':request,'fingerprint':str(i)})
            write_exact(q/'cert', {'fixture':qm})
            self.cfg[qm]={'application':str(q/'app'),'web':str(q/'web'),'ca_cert':str(q/'cert'),'ca_key':str(q/'key'),'days':90}
        write_exact(d/'plan.json',self.result)
        write_exact(d/'progress.json',{q:'complete' for q in self.cfg},as_json=True)
        m=patch.object(batch,'require_operation_lock'); self.addCleanup(m.stop); m.start()
        m=patch.object(batch,'inputs'); self.addCleanup(m.stop); self.inputs=m.start()
        self.inputs.side_effect=lambda a: ({'fingerprint':str(list(self.cfg).index(a.add.parent.name)), 'qm':{'name':a.add.parent.name}}, {'remote_ca_sha256':a.add.parent.name}, {})
        m=patch.object(batch,'read',side_effect=lambda path:path.parent.name); self.addCleanup(m.stop); self.read=m.start()
        m=patch.object(batch,'spki',side_effect=lambda cert:cert); self.addCleanup(m.stop); self.spki=m.start()

    def manifest(self,choices,approval=True):
        write_exact(self.a.manifest,{'authorize_remote_batch':approval,'queue_managers':choices})

    def test_batch_order_is_original_plan_not_manifest(self):
        self.manifest(dict(reversed(list(self.cfg.items()))))
        result=batch.selection(self.a)
        self.assertEqual([x.add.parent.name for x in result],list(self.cfg))
        self.assertEqual(self.inputs.call_count,2)

    def test_unknown_selection_refuses_all(self):
        self.manifest(dict(self.cfg,UNKNOWN=self.cfg['FUTURE_42']))
        with self.assertRaises(ValueError): batch.selection(self.a)
        self.inputs.assert_not_called()

    def test_no_approval_refuses_all(self):
        self.manifest(self.cfg,False)
        with self.assertRaises(ValueError): batch.selection(self.a)
        self.inputs.assert_not_called()

    def test_snapshot_drift_refuses(self):
        self.manifest(self.cfg)
        (self.a.batch/'PAYMENT_X/request.yml').write_text('queue_manager: {name: WRONG}')
        with self.assertRaises(ValueError): batch.selection(self.a)

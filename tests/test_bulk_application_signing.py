import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import yaml
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bin'))
import bulk_qm

class SigningHook(unittest.TestCase):
    def test_opt_in_and_approval(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            step={'request':{'queue_manager':{'name':'FUTURE_42'},'authorize_add':True},'application_config':{'authorize_application':True},'inventory_path':str(root/'inventory'),'request_path':str(root/'request.yml')}
            with patch.dict(os.environ,{},clear=True), patch.object(bulk_qm.subprocess,'run') as run:
                bulk_qm.sign_application_if_configured(step,[])
                run.assert_not_called()
            cfg={'days':90,'authorize_signing':True}
            for field in ('server-cert','server-key','client-cert','client-key','client-csrs'):
                p=root/field
                if field=='client-csrs': p.mkdir(mode=0o700)
                else: p.touch(mode=0o600)
                cfg[field]=str(p)
            manifest=root/'FUTURE_42.yml'
            with patch.dict(os.environ,{'MQ_APPLICATION_SIGNING_DIR':d}), patch.object(bulk_qm,'require_operation_lock') as lock, patch.object(bulk_qm.subprocess,'run') as run:
                bulk_qm.sign_application_if_configured(step,[])
                run.assert_not_called()
                manifest.touch(mode=0o600)
                manifest.write_text(yaml.safe_dump(cfg))
                bulk_qm.sign_application_if_configured(step,[])
                lock.assert_called_once()
                self.assertIn(str(root/'server-key'),run.call_args.args[0])
                self.assertEqual(run.call_args.kwargs['pass_fds'],(8,))
                cfg['authorize_signing']=False
                manifest.touch(mode=0o600)
                manifest.write_text(yaml.safe_dump(cfg))
                with self.assertRaises(ValueError): bulk_qm.sign_application_if_configured(step,[])
                self.assertEqual(run.call_count,1)

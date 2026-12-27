import json
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import late_application_ca as ca

class Integration(unittest.TestCase):
    def test_prepare_resume_and_reject(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); template=root/'template.json'; output=root/'candidate.json'
            site=root/'DYNAMIC_7/inventory/group_vars/all'; site.mkdir(parents=True)
            (site/'site.yml').write_text('mq_license_profile: developer_lab\n')
            template.write_text(json.dumps({'authorize_application':False})); template.chmod(0o600)
            pins={'server_ca_sha256':'a'*64,'client_ca_sha256':'b'*64}
            with patch.object(ca,'candidate',return_value={'base':{}}), patch.object(ca,'provision',return_value=pins) as provision, patch.object(ca,'freeze',return_value={'fingerprint':'test'}):
                args=(root,'DYNAMIC_7',template,root/'ca',output,365)
                self.assertEqual(ca.prepare(*args),ca.prepare(*args))
                self.assertFalse(json.loads(output.read_text())['authorize_application'])
                self.assertEqual(provision.call_count,2)
                template.write_text(json.dumps({'authorize_application':True}))
                with self.assertRaises(ValueError): ca.prepare(*args)
                self.assertEqual(provision.call_count,2)
                template.write_text(json.dumps({'authorize_application':False}))
                output.write_text('{}')
                with self.assertRaises(ValueError): ca.prepare(*args)

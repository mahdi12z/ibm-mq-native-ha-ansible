import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('roster', ROOT/'mq-observability/scripts/roster.py')
roster = importlib.util.module_from_spec(spec)
spec.loader.exec_module(roster)


class Reconcile(unittest.TestCase):
    def test_preserve_timestamp_until_inventory_changes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mon = root/'monitoring.yml'
            mon.write_text('monitoring_cluster: site-x\n')
            dest = root/'roster.json'
            nodes = ['host-a','host-b','host-c']
            def inventory(names):
                return json.dumps({'mq_nodes': {'hosts': nodes},
                         '_meta': {'hostvars': {node: {'mq_queue_managers': [{'name': n} for n in names]}
                                               for node in nodes}}})
            argv = ['roster','publish','--inventory','/private/hosts.yml',
                    '--monitoring',str(mon),'--output',str(dest),'--preserve-unchanged']
            with patch.object(sys,'argv',argv), patch.object(roster.subprocess,'check_output') as inv:
                inv.return_value = inventory(['DYNAMIC_A'])
                with patch.object(roster.time,'time',return_value=100):
                    roster.main()
                first = dest.read_bytes()
                with patch.object(roster.time,'time',return_value=200):
                    roster.main()
                self.assertEqual(dest.read_bytes(), first)
                inv.return_value = inventory(['DYNAMIC_A','DYNAMIC_B'])
                with patch.object(roster.time,'time',return_value=300):
                    roster.main()
                result = json.loads(dest.read_text())
                self.assertEqual(result['generated_at'],300)
                self.assertEqual(result['qmgrs'],['DYNAMIC_A','DYNAMIC_B'])


if __name__ == '__main__':
    unittest.main()

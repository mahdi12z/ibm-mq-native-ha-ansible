import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'bin'))
spec = importlib.util.spec_from_file_location('lifecycle', ROOT/'bin/bulk-managed-lifecycle.py')
lifecycle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lifecycle)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inv = self.root/'inventory'
        (self.inv/'group_vars/all').mkdir(parents=True)
        self.file(self.inv/'hosts.yml', {'hosts': 'fixture'})
        self.file(self.inv/'group_vars/all/site.yml', {'site': 'fixture'})
        self.work = self.root/'work'
        self.work.mkdir(mode=0o700)
        self.state = self.root/'batch'
        self.state.mkdir(mode=0o700)
        self.manifest = self.root/'bulk.yml'
        self.file(self.manifest, {'authorize_add': True, 'replication_ca_sha256': 'r',
                                  'discovery_port': 9160, 'additional_reserved_ports': [9188]})
        self.ca = {r: {'sha256': v, 'certificate': '/private/'+r+'.crt',
                       'private_key': '/private/'+r+'.key'}
                   for r,v in [('replication','r'),('application_server','s'),
                               ('application_client','c'),('remote_admin','w')]}
        self.file(self.root/'ca.yml', self.ca)
        self.file(self.root/'prom.yml', {'mq_prometheus_cluster': 'site-x',
                                        'mq_prometheus_listen': '127.0.0.1:9090'})
        vault = self.root/'vault.yml'
        vault.write_text('$ANSIBLE_VAULT;1.1;AES256\n')
        vault.chmod(0o600)
        self.policy = self.root/'policy.yml'
        self.config = {'authorize_tls_refresh': True, 'authorize_federation_http': True,
                       'ca_config': str(self.root/'ca.yml'), 'vault': str(vault), 'days': 365,
                       'web_channels': {'FUTURE_A': 'WEB.A', 'FUTURE_B': 'WEB.B'},
                       'work_dir': str(self.work), 'prometheus_config': str(self.root/'prom.yml'),
                       'roster_port': 9188, 'client_csrs': {}}
        self.file(self.policy, self.config)
        self.plan = {'state_dir': str(self.state), 'inventory': {'hosts': 'fixture'},
                     'final_site': {'mq_queue_managers': [{'name': 'FUTURE_A', 'listener_port': 14101,
                                                            'replication_port': 9501},
                                                           {'name': 'FUTURE_B', 'listener_port': 14102,
                                                            'replication_port': 9502}]},
                     'final_monitoring_ports': {'FUTURE_A': 9157, 'FUTURE_B': 9158},
                     'final_monitoring_config': {'monitoring_cluster': 'site-x'},
                     'steps': [{'request': {'queue_manager': {'name': name}},
                                'application_config': {'authorize_application': True, 'authentication': 'os_password',
                                                       'channel_name': 'APP.CH', 'server_ca_sha256': 's',
                                                       'client_ca_sha256': 'c'}}
                               for name in ('FUTURE_A','FUTURE_B')]}
        build = patch.object(lifecycle, 'build_plan', return_value=self.plan)
        build.start()
        self.addCleanup(build.stop)

    def file(self, path, data):
        path.write_text(yaml.safe_dump(data))
        path.chmod(0o600)

    def test_exact_selection_and_port_contract(self):
        lifecycle.prepare(self.inv, self.manifest, self.policy)
        self.config['web_channels'].pop('FUTURE_B')
        self.file(self.policy, self.config)
        with self.assertRaisesRegex(ValueError, 'every new QM'):
            lifecycle.prepare(self.inv, self.manifest, self.policy)

    def test_reject_roster_collision(self):
        self.config['roster_port'] = 9157
        self.file(self.policy, self.config)
        with self.assertRaises(ValueError):
            lifecycle.prepare(self.inv, self.manifest, self.policy)

    def test_reject_missing_mtls_csrs(self):
        self.plan['steps'][0]['application_config']['authentication'] = 'mtls'
        with self.assertRaisesRegex(ValueError,'CSR'):
            lifecycle.prepare(self.inv, self.manifest, self.policy)

    def test_pending_bulk_never_runs_web_or_roster(self):
        with patch.object(lifecycle,'require_operation_lock'), patch.object(lifecycle,'read_progress',
                return_value={'FUTURE_A':'app_prepared','FUTURE_B':'pending'}), patch.object(lifecycle.subprocess,'run') as run:
            with self.assertRaisesRegex(ValueError,'Bulk not complete'):
                lifecycle.execute(self.inv,self.manifest,self.policy,[])
            self.assertEqual(run.call_count,2)

    def test_complete_batch_uses_final_inventory_and_exact_selection(self):
        current = self.state/'final-inventory'
        (current/'group_vars/all').mkdir(parents=True)
        self.file(current/'hosts.yml', self.plan['inventory'])
        self.file(current/'group_vars/all/site.yml', self.plan['final_site'])
        with patch.object(lifecycle,'require_operation_lock'), patch.object(lifecycle,'read_progress',
                return_value={'FUTURE_A':'complete','FUTURE_B':'complete'}), patch.object(lifecycle.subprocess,'run') as run:
            lifecycle.execute(self.inv,self.manifest,self.policy,['--ask-pass'])
            self.assertEqual(run.call_count,5)
            self.assertIn(str(current/'hosts.yml'),run.call_args_list[2].args[0])
            self.assertIn(str(current),run.call_args_list[4].args[0])
            web = yaml.safe_load((self.work/'web-batch.yml').read_text())
            self.assertEqual(set(web['queue_managers']), {'FUTURE_A','FUTURE_B'})
            self.assertEqual(web['queue_managers']['FUTURE_B']['channel'],'WEB.B')
            self.assertEqual(run.call_args_list[1].kwargs['env']['MQ_APPLICATION_SIGNING_DIR'],
                             str(self.work/'application-signing'))

if __name__ == '__main__':
    unittest.main()

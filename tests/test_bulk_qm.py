#!/usr/bin/env python3
import copy
import json
from pathlib import Path
import sys
import subprocess
import os
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
import bulk_qm
from add_qm_plan import load, plan as single_plan


class BulkQM(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / 'batch'
        self.state.mkdir(mode=0o700)
        invdir = ROOT / 'inventories/example'
        self.inv = load(invdir / 'hosts.yml')
        self.site = load(invdir / 'group_vars/all/site.yml')
        self.config = {
            'state_dir': str(self.state),
            'authorize_add': True,
            'replication_ca_sha256': 'a' * 64,
            'monitoring_ports': {'QM01': 9157},
            'discovery_port': 9160,
            'additional_reserved_ports': [9159],
            'port_pools': {'replication': [9501, 9599], 'listener': [14101, 14199],
                           'monitoring': [9157, 9290]},
            'capacity': {'min_free_after_mib': 2048, 'per_qm_data_mib': 512,
                         'max_queue_managers': 100},
            'defaults': {'log_file_pages': 8192, 'log_primary': 10, 'log_secondary': 10},
            'queue_managers': [{'name': f'QM{i:02}'} for i in range(2, 29)],
        }

    def test_27_new_qms_reuse_single_contract_and_do_not_mutate_base(self):
        before = copy.deepcopy(self.site)
        result = bulk_qm.build_plan(self.inv, self.site, self.config)
        self.assertEqual(len(result['steps']), 27)
        self.assertEqual(self.site, before)
        self.assertEqual(len(result['final_site']['mq_queue_managers']), 28)
        self.assertEqual(result['steps'][0]['request']['queue_manager']['replication_port'], 9502)
        allocated = []
        for step in result['steps']:
            request = step['request']
            evidence = single_plan(self.inv, step['site'], request)
            self.assertEqual(step['fingerprint'], evidence['fingerprint'])
            self.assertEqual(len(step['site']['mq_queue_managers']), len(allocated) + 1)
            allocated.append(request['monitoring_ports'][request['queue_manager']['name']])
        self.assertEqual(allocated[:3], [9158, 9161, 9162])
        self.assertEqual(len(set(allocated)), 27)
        self.assertEqual(result['final_monitoring_ports']['QM01'], 9157)
        # 8192 pages x 4KiB x 20 extents = 640MiB per QM.
        self.assertEqual(result['capacity']['planned_log_mib_per_node'], 17280)
        self.assertEqual(result['steps'][0]['request']['min_free_mib'], 33152)
        self.assertEqual(result['steps'][-1]['request']['min_free_mib'], 3200)

    def test_reserves_explicit_ports_before_auto_allocation(self):
        self.config['queue_managers'] = [{'name': 'QM03', 'replication_port': 9502, 'monitoring_port': 9158},
                                         {'name': 'QM02'}]
        steps = bulk_qm.build_plan(self.inv, self.site, self.config)['steps']
        self.assertEqual(steps[0]['request']['queue_manager']['name'], 'QM02')
        self.assertEqual(steps[0]['request']['queue_manager']['replication_port'], 9503)
        self.assertEqual(steps[0]['request']['monitoring_ports']['QM02'], 9161)
        self.assertEqual(steps[1]['request']['queue_manager']['replication_port'], 9502)

    def test_order_independent_plan(self):
        expected = bulk_qm.build_plan(self.inv, self.site, self.config)
        self.config['queue_managers'].reverse()
        self.assertEqual(bulk_qm.build_plan(self.inv, self.site, self.config), expected)

    def test_explicit_and_cross_pool_conflicts_are_rejected(self):
        self.config['queue_managers'] = [{'name': 'QM02', 'listener_port': 14102},
                                         {'name': 'QM03', 'replication_port': 14102}]
        with self.assertRaises(ValueError):
            bulk_qm.build_plan(self.inv, self.site, self.config)
        self.config['queue_managers'] = [{'name': 'QM02', 'monitoring_port': 9160}]
        with self.assertRaises(ValueError):
            bulk_qm.build_plan(self.inv, self.site, self.config)

    def test_port_pool_exhaustion_and_existing_name(self):
        self.config['port_pools']['replication'] = [9501, 9501]
        with self.assertRaises(ValueError):
            bulk_qm.build_plan(self.inv, self.site, self.config)
        self.config['port_pools']['replication'] = [9501, 9599]
        self.config['queue_managers'] = [{'name': 'QM01'}]
        with self.assertRaises(ValueError):
            bulk_qm.build_plan(self.inv, self.site, self.config)

    def test_capacity_limit_and_unknown_override_rejected(self):
        self.config['capacity']['max_queue_managers'] = 27
        with self.assertRaises(ValueError):
            bulk_qm.build_plan(self.inv, self.site, self.config)
        self.config['capacity']['max_queue_managers'] = 100
        self.config['queue_managers'][0]['allow_unsafe'] = True
        with self.assertRaises(ValueError):
            bulk_qm.build_plan(self.inv, self.site, self.config)

    def one_step(self):
        self.config['queue_managers'] = self.config['queue_managers'][:2]
        result = bulk_qm.build_plan(self.inv, self.site, self.config)
        bulk_qm.initialize(result, self.inv)
        return result

    def test_immutable_state_detects_drift(self):
        result = self.one_step()
        request = Path(result['steps'][0]['request_path'])
        request.write_text('{}\n')
        with self.assertRaises(ValueError):
            bulk_qm.initialize(result, self.inv)

    def test_state_plan_changes_are_not_silently_adopted(self):
        self.one_step()
        self.config['queue_managers'][0]['log_primary'] = 11
        modified = bulk_qm.build_plan(self.inv, self.site, self.config)
        with self.assertRaises(ValueError):
            bulk_qm.initialize(modified, self.inv)

    def test_apply_stops_for_pki_and_rechecks_completed_on_resume(self):
        result = self.one_step()
        calls = []
        def remote(step, action, flags):
            calls.append((step['request']['queue_manager']['name'], action))
        with patch.object(bulk_qm, 'run_phase', side_effect=remote), \
             patch.object(bulk_qm, 'signed_ready', return_value=False):
            self.assertEqual(bulk_qm.advance(result, [], validate_only=False), 3)
        self.assertEqual(calls, [('QM02', 'prepare'), ('QM02', 'sign')])
        self.assertEqual(bulk_qm.read_progress(result)['QM02'], 'prepared')
        calls.clear()
        with patch.object(bulk_qm, 'run_phase', side_effect=remote), \
             patch.object(bulk_qm, 'signed_ready', side_effect=[True, False]):
            self.assertEqual(bulk_qm.advance(result, [], validate_only=False), 3)
        self.assertEqual(calls, [('QM02', 'sign'), ('QM02', 'activate'), ('QM02', 'health'), ('QM03', 'prepare'), ('QM03', 'sign')])
        calls.clear()
        with patch.object(bulk_qm, 'run_phase', side_effect=remote), \
             patch.object(bulk_qm, 'signed_ready', return_value=True):
            self.assertEqual(bulk_qm.advance(result, [], validate_only=False), 0)
        self.assertEqual(calls, [('QM02', 'health'), ('QM03', 'sign'), ('QM03', 'activate'), ('QM03', 'health')])
        self.assertEqual(set(bulk_qm.read_progress(result).values()), {'complete'})

    def test_remote_failure_stops_and_resume_replays_only_same_phase(self):
        result = self.one_step()
        calls = []
        def failure(step, action, flags):
            calls.append(action)
            raise RuntimeError('simulated connection failure')
        with patch.object(bulk_qm, 'run_phase', side_effect=failure):
            with self.assertRaises(RuntimeError):
                bulk_qm.advance(result, [], validate_only=False)
        self.assertEqual(calls, ['prepare'])
        self.assertEqual(bulk_qm.read_progress(result), {'QM02': 'preparing', 'QM03': 'pending'})
        with patch.object(bulk_qm, 'run_phase', side_effect=lambda step, action, flags: calls.append(action)), \
             patch.object(bulk_qm, 'signed_ready', return_value=False):
            self.assertEqual(bulk_qm.advance(result, [], validate_only=False), 3)
        self.assertEqual(calls, ['prepare', 'prepare', 'sign'])

    def test_failed_live_health_blocks_later_queue(self):
        result = self.one_step()
        calls = []
        def remote(step, action, flags):
            calls.append((step['request']['queue_manager']['name'], action))
            if action == 'health':
                raise RuntimeError('unhealthy')
        with patch.object(bulk_qm, 'run_phase', side_effect=remote), \
             patch.object(bulk_qm, 'signed_ready', return_value=True):
            with self.assertRaises(RuntimeError):
                bulk_qm.advance(result, [], validate_only=False)
        self.assertEqual(bulk_qm.read_progress(result)['QM02'], 'activating')
        self.assertEqual(calls, [('QM02', 'prepare'), ('QM02', 'sign'), ('QM02', 'activate'), ('QM02', 'health')])

    def test_sign_failure_blocks_activation_and_preserves_prepared_state(self):
        result = self.one_step()
        calls = []

        def remote(step, action, flags):
            calls.append(action)
            if action == 'sign':
                raise RuntimeError('simulated PKI signing failure')

        with patch.object(bulk_qm, 'run_phase', side_effect=remote), \
             patch.object(bulk_qm, 'signed_ready', return_value=True):
            with self.assertRaises(RuntimeError):
                bulk_qm.advance(result, [], validate_only=False)

        self.assertEqual(calls, ['prepare', 'sign'])
        self.assertEqual(
            bulk_qm.read_progress(result)['QM02'],
            'prepared'
        )

    def integrations_fixture(self):
        self.config['queue_managers'] = self.config['queue_managers'][:2]
        hosts = self.inv['all']['children']['mq_nodes']['hosts']
        for node, host in hosts.items():
            host['mq_client_connection_host'] = node + '.example.invalid'
        app = {'authorize_application': True, 'listener_name': 'APP.LISTENER',
               'channel_name': 'APP.CHANNEL', 'queues': [{'name': 'APP.QUEUE', 'max_depth': 100}],
               'clients': [{'name': 'appqm02', 'permissions': {'APP.QUEUE': ['get']}}],
               'server_ca_sha256': 'b'*64, 'client_ca_sha256': 'c'*64}
        web = {'authorize_web': True, 'channel_name': 'WEB.ADMIN', 'issuer_cn': 'Remote CA',
               'remote_ca_sha256': 'd'*64, 'server_ca_sha256': 'b'*64, 'client_ca_sha256': 'c'*64,
               'node_client_sha256': {node: str(i+1)*64 for i, node in enumerate(hosts)},
               'node_server_sha256': {node: str(i+4)*64 for i, node in enumerate(hosts)},
               'vault_file': str(Path(self.temp.name)/'original.vault')}
        app_path, web_path, monitor_path = [Path(self.temp.name)/name for name in ('app.yml','web.yml','monitor.yml')]
        for path, data in [(app_path, app), (web_path, web), (monitor_path, {'monitoring_bundle_dir': '/approved/bundle','monitoring_ports': {'QM01': 9157},'monitoring_discovery_port': 9160})]:
            path.write_text(json.dumps(data)); path.chmod(0o600)
        self.config['integrations'] = {'monitoring_config': str(monitor_path),
              'applications': {'QM02': str(app_path)}, 'web': {'QM02': str(web_path)}}
        return app_path, web_path

    def test_optional_integrations_are_immutable_and_run_before_next_qm(self):
        self.integrations_fixture()
        plan = bulk_qm.build_plan(self.inv, self.site, self.config)
        bulk_qm.initialize(plan, self.inv)
        calls = []
        def remote(step, action, flags):
            calls.append((step['request']['queue_manager']['name'], action))
        with patch.object(bulk_qm, 'run_phase', side_effect=remote), \
             patch.object(bulk_qm, 'signed_ready', return_value=True), \
             patch.object(bulk_qm, 'application_signed_ready', return_value=False):
            self.assertEqual(bulk_qm.advance(plan, [], validate_only=False), 3)
        self.assertEqual(calls, [('QM02','prepare'),('QM02','sign'),('QM02','activate'),('QM02','health'),('QM02','monitor'),('QM02','app_prepare')])
        self.assertEqual(bulk_qm.read_progress(plan)['QM02'], 'app_prepared')
        calls.clear()
        with patch.object(bulk_qm, 'run_phase', side_effect=remote), \
             patch.object(bulk_qm, 'signed_ready', return_value=True), \
             patch.object(bulk_qm, 'application_signed_ready', return_value=True):
            self.assertEqual(bulk_qm.advance(plan, [], validate_only=False), 0)
        self.assertEqual(calls[:5], [('QM02','health'),('QM02','app_activate'),('QM02','app_health'),('QM02','web_apply'),('QM02','web_verify')])
        self.assertIn(('QM03','monitor'), calls)
        self.assertEqual(plan['steps'][1]['monitoring_config']['monitoring_ports'], {'QM01':9157,'QM02':9158})

    def test_shared_identity_requires_explicit_password_mode(self):
        app_path, _ = self.integrations_fixture()
        app = json.loads(app_path.read_text())
        self.config['integrations']['applications']['QM03'] = str(app_path)
        with self.assertRaises(ValueError):
            bulk_qm.build_plan(self.inv, self.site, self.config)
        app['authentication'] = 'os_password'
        app['reuse_existing_users'] = [u['name'] for u in app['clients']]
        app_path.write_text(json.dumps(app))
        plan = bulk_qm.build_plan(self.inv, self.site, self.config)
        self.assertEqual(plan['steps'][0]['application_config']['authentication'], 'os_password')

    def test_explicit_web_security_refresh_precedes_registration(self):
        _, web_path = self.integrations_fixture()
        web = json.loads(web_path.read_text())
        web['authorize_security_refresh'] = True
        web_path.write_text(json.dumps(web))
        plan = bulk_qm.build_plan(self.inv, self.site, self.config)
        bulk_qm.initialize(plan, self.inv)
        calls = []
        def remote(step, action, flags):
            calls.append((step['request']['queue_manager']['name'], action))
        with patch.object(bulk_qm, 'run_phase', side_effect=remote), \
             patch.object(bulk_qm, 'signed_ready', return_value=True), \
             patch.object(bulk_qm, 'application_signed_ready', return_value=True):
            self.assertEqual(bulk_qm.advance(plan, [], validate_only=False), 0)
        self.assertLess(calls.index(('QM02', 'web_secure')), calls.index(('QM02', 'web_apply')))
        self.assertLess(calls.index(('QM02', 'web_apply')), calls.index(('QM02', 'web_verify')))

    def test_completed_integrations_reverify_monitor_and_web(self):
        self.integrations_fixture()
        plan = bulk_qm.build_plan(self.inv, self.site, self.config)
        bulk_qm.initialize(plan, self.inv)
        bulk_qm.write_progress(plan, {'QM02': 'complete', 'QM03': 'complete'})
        calls = []
        with patch.object(bulk_qm, 'run_phase', side_effect=lambda step, action, flags: calls.append((step['request']['queue_manager']['name'], action))):
            self.assertEqual(bulk_qm.advance(plan, [], validate_only=True), 0)
        self.assertEqual(calls, [('QM02','app_health'),('QM02','monitor_verify'),('QM02','web_verify'),('QM03','health'),('QM03','monitor_verify')])

    def test_web_without_application_is_rejected(self):
        self.integrations_fixture()
        self.config['integrations']['applications'] = {}
        with self.assertRaises(ValueError):
            bulk_qm.build_plan(self.inv, self.site, self.config)

    def test_resume_after_isolated_ready_rechecks_live_before_recording_completion(self):
        plan = self.one_step()
        bulk_qm.write_progress(plan, {'QM02': 'isolated_ready', 'QM03': 'pending'})
        with patch.object(bulk_qm, 'run_phase', side_effect=RuntimeError('health drift')) as remote:
            with self.assertRaises(RuntimeError):
                bulk_qm.advance(plan, [], validate_only=False)
        self.assertEqual(remote.call_args.args[0]['request']['queue_manager']['name'], 'QM02')
        self.assertEqual(remote.call_args.args[1], 'health')
        self.assertEqual(bulk_qm.read_progress(plan)['QM02'], 'isolated_ready')

    def test_python_requires_matching_actual_cluster_lock_fd(self):
        command = [sys.executable, '-c',
                   'import sys; sys.path.insert(0,"bin"); from bulk_qm import require_operation_lock; '
                   'from pathlib import Path; require_operation_lock(Path("inventories/example"))']
        env = dict(os.environ, HOME=self.temp.name)
        mismatched = subprocess.run(['bash','-c','exec 8>/dev/null; exec "$@"','bash',*command],
                                    cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertNotEqual(mismatched.returncode, 0)
        self.assertIn('Expected the locked descriptor', mismatched.stderr)
        matched = subprocess.run(['bash','-c',
            'source bin/operation-lock.sh; mq_operation_lock inventories/example && exec "$@"','bash',*command],
            cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(matched.returncode, 0, matched.stderr)

    def late_web_fixture(self):
        _, web_file = self.integrations_fixture()
        self.config['integrations'].pop('web')
        plan = bulk_qm.build_plan(self.inv, self.site, self.config)
        bulk_qm.initialize(plan, self.inv)
        bulk_qm.write_progress(plan, {'QM02': 'complete', 'QM03': 'complete'})
        manifests = Path(self.temp.name) / 'late-web'
        manifests.mkdir(mode=0o700)
        (manifests / 'QM02.yml').write_bytes(web_file.read_bytes())
        (manifests / 'QM02.yml').chmod(0o600)
        return plan, manifests

    def test_late_web_preserves_core_plan_and_progress(self):
        plan, manifests = self.late_web_fixture()
        original_plan = (self.state / 'plan.json').read_bytes()
        original_progress = (self.state / 'progress.json').read_bytes()
        calls = []
        with patch.object(bulk_qm, 'check_late_web_certificates'), \
             patch.object(bulk_qm, 'run_phase', side_effect=lambda step, action, flags: calls.append((step['request']['queue_manager']['name'], action))):
            self.assertEqual(bulk_qm.web_enroll(plan, manifests, []), 0)
            self.assertEqual(bulk_qm.web_enroll(plan, manifests, []), 0)
        expected = [('QM02','app_health'),('QM02','web_apply'),('QM02','web_verify')]
        self.assertEqual(calls, expected * 2)
        self.assertEqual((self.state / 'plan.json').read_bytes(), original_plan)
        self.assertEqual((self.state / 'progress.json').read_bytes(), original_progress)
        self.assertTrue((self.state / 'web-enrollment-inputs/QM02.yml').is_file())
        cfg = json.loads((manifests / 'QM02.yml').read_text())
        cfg['channel_name'] = 'WEB.CHANGED'
        (manifests / 'QM02.yml').write_text(json.dumps(cfg))
        with patch.object(bulk_qm, 'check_late_web_certificates'), \
             patch.object(bulk_qm, 'run_phase') as run:
            with self.assertRaises(ValueError):
                bulk_qm.web_enroll(plan, manifests, [])
            run.assert_not_called()

    def test_late_web_rejects_all_unapproved_inputs_before_remote_mutation(self):
        plan, manifests = self.late_web_fixture()
        (manifests / 'QM03.yml').write_bytes((manifests / 'QM02.yml').read_bytes())
        (manifests / 'QM03.yml').chmod(0o600)
        with patch.object(bulk_qm, 'check_late_web_certificates'), \
             patch.object(bulk_qm, 'run_phase') as run:
            with self.assertRaises(ValueError):
                bulk_qm.web_enroll(plan, manifests, [])
            run.assert_not_called()
        (manifests / 'QM03.yml').unlink()
        bulk_qm.write_progress(plan, {'QM02':'complete','QM03':'pending'})
        with patch.object(bulk_qm, 'run_phase') as run:
            with self.assertRaises(ValueError):
                bulk_qm.web_enroll(plan, manifests, [])
            run.assert_not_called()

    def test_progress_with_impossible_order_rejected(self):
        result = self.one_step()
        progress = self.state / 'progress.json'
        progress.write_text(json.dumps({'QM02': 'pending', 'QM03': 'complete'}))
        with self.assertRaises(ValueError):
            bulk_qm.read_progress(result)


    def _make_signed_readiness_fixture(self):
        result = self.one_step()
        step = result['steps'][0]

        state = Path(step['request']['state_dir'])
        csr_dir = state / 'csr'
        signed_dir = state / 'signed'

        csr_dir.mkdir(mode=0o700)
        signed_dir.mkdir(mode=0o700)

        inv = bulk_qm.load(Path(step['inventory_path']) / 'hosts.yml')
        nodes = inv['all']['children']['mq_nodes']['hosts']

        paths = [
            signed_dir / 'replication-ca.crt',
            signed_dir / 'manifest.json',
            *(signed_dir / (node + '.crt') for node in nodes),
            *(csr_dir / (node + '.csr') for node in nodes),
        ]

        for path in paths:
            path.write_bytes(b'test-fixture')
            path.chmod(0o600)

        return step, signed_dir, csr_dir, nodes

    def test_signed_ready_accepts_complete_structural_bundle(self):
        step, signed, csr, nodes = self._make_signed_readiness_fixture()
        self.assertTrue(bulk_qm.signed_ready(step))

    def test_signed_ready_rejects_missing_manifest(self):
        step, signed, csr, nodes = self._make_signed_readiness_fixture()
        (signed / 'manifest.json').unlink()
        self.assertFalse(bulk_qm.signed_ready(step))

    def test_signed_ready_rejects_missing_node_csr(self):
        step, signed, csr, nodes = self._make_signed_readiness_fixture()
        (csr / (next(iter(nodes)) + '.csr')).unlink()
        self.assertFalse(bulk_qm.signed_ready(step))

    def test_signed_ready_rejects_missing_node_certificate(self):
        step, signed, csr, nodes = self._make_signed_readiness_fixture()
        (signed / (next(iter(nodes)) + '.crt')).unlink()
        self.assertFalse(bulk_qm.signed_ready(step))

    def test_signed_ready_rejects_manifest_symlink(self):
        step, signed, csr, nodes = self._make_signed_readiness_fixture()

        manifest = signed / 'manifest.json'
        target = signed / 'manifest-target'
        manifest.rename(target)
        manifest.symlink_to(target)

        with self.assertRaises(ValueError):
            bulk_qm.signed_ready(step)

    def test_signed_ready_rejects_group_writable_certificate(self):
        step, signed, csr, nodes = self._make_signed_readiness_fixture()

        cert = signed / (next(iter(nodes)) + '.crt')
        cert.chmod(0o620)

        with self.assertRaises(ValueError):
            bulk_qm.signed_ready(step)

    def test_signed_ready_rejects_wrong_file_owner(self):
        if os.geteuid() != 0:
            self.skipTest('Requires root to create a foreign-owned test file')

        step, signed, csr, nodes = self._make_signed_readiness_fixture()

        csr_file = csr / (next(iter(nodes)) + '.csr')
        os.chown(csr_file, 65534, 65534)

        with self.assertRaises(ValueError):
            bulk_qm.signed_ready(step)


if __name__ == '__main__':
    unittest.main()


import copy
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
from add_qm_plan import load
from capacity import evaluate


class Capacity(unittest.TestCase):
    def setUp(self):
        inv = ROOT / 'inventories/example'
        self.inv = load(inv / 'hosts.yml')
        self.site = load(inv / 'group_vars/all/site.yml')
        self.nodes = self.inv['all']['children']['mq_nodes']['hosts']
        self.new = [
            dict(name=f'QM{i:02}', replication_port=9500+i, listener_port=14100+i,
                 log_file_pages=8192, log_primary=10, log_secondary=10)
            for i in range(2, 28)
        ]
        # Arbitrary test-only measured budget, not IBM sizing advice.
        self.policy = dict(active_cpu_millicores=100, active_ram_mib=256,
                           active_fds=100, active_threads=10, data_mib_per_new_qm=200,
                           inode_reserve_per_new_qm=100, host_cpu_reserve_millicores=1000,
                           host_ram_reserve_mib=2048, host_fd_reserve=2000,
                           host_threads_reserve=500, disk_reserve_mib=2048,
                           max_age_seconds=300)
        self.samples = {
            node: dict(hostname=node, captured_at=1000, cpu_millicores=8000,
                       ram_total_mib=32768, ram_available_mib=24000,
                       file_max=100000, file_allocated=10000,
                       threads_max=50000, threads_allocated=1000,
                       data=dict(device=1, free_mib=100000, free_inodes=100000),
                       log=dict(device=1, free_mib=100000, free_inodes=100000))
            for node in self.nodes
        }

    def check(self):
        return evaluate(self.inv, self.site, self.new, self.policy, self.samples, now=1010)

    def test_27_qms_with_all_active_on_one_survivor(self):
        report = self.check()
        self.assertTrue(report['pass'])
        self.assertEqual(report['queue_managers'], 27)
        self.assertEqual(report['instances'], 81)
        self.assertEqual(report['worst_node_required']['cpu_millicores'], 3700)
        self.assertEqual(report['worst_node_required']['ram_mib'], 8960)
        self.assertEqual(report['new_log_mib_per_node'], 16640)

    def test_reject_single_node_capacity_deficit(self):
        self.samples['ibmmq2']['ram_total_mib'] = 8000
        self.samples['ibmmq2']['ram_available_mib'] = 7000
        report = self.check()
        self.assertFalse(report['pass'])
        self.assertIn('ibmmq2', report['failed_nodes'])

    def test_shared_filesystem_counts_data_and_log_together(self):
        for sample in self.samples.values():
            sample['data']['free_mib'] = sample['log']['free_mib'] = 20000
        self.assertFalse(self.check()['pass'])
        for sample in self.samples.values():
            sample['log']['device'] = 2
        self.assertTrue(self.check()['pass'])

    def test_freshness_and_inventory_coverage_fail_closed(self):
        self.samples['ibmmq2']['captured_at'] = 600
        with self.assertRaises(ValueError):
            self.check()
        self.samples.pop('ibmmq2')
        with self.assertRaises(ValueError):
            self.check()

    def test_ports_collide_with_existing(self):
        self.new[-1]['listener_port'] = 14101
        with self.assertRaises(ValueError):
            self.check()

    def test_negative_or_boolean_policy_rejected(self):
        self.policy['active_cpu_millicores'] = True
        with self.assertRaises(ValueError):
            self.check()

    def test_file_handle_headroom(self):
        self.samples['ibmmq2']['file_allocated'] = 97000
        self.assertFalse(self.check()['pass'])

    def test_sample_range_rejected(self):
        self.samples['ibmmq1']['ram_available_mib'] = 32769
        with self.assertRaises(ValueError):
            self.check()


if __name__ == '__main__':
    unittest.main()

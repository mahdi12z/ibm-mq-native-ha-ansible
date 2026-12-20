import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'bin/operation-lock.sh'


class OperationLock(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.temp.name)
        self.inv1 = self.base/'one'
        self.inv2 = self.base/'two'
        shutil.copytree(ROOT/'inventories/example',self.inv1)
        shutil.copytree(self.inv1,self.inv2)
        self.env = dict(os.environ, HOME=str(self.base))

    def tearDown(self):
        self.temp.cleanup()

    def run_script(self, inv, command, *args):
        return subprocess.run(['bash','-c','source "$1"; mq_operation_lock "$2" || exit $?; '+command,
                               'bash',str(SCRIPT),str(inv),*map(str,args)],
                              env=self.env, cwd=ROOT, capture_output=True, text=True, timeout=15)

    def test_expanded_inventory_same_physical_cluster_blocks_parallel_holder(self):
        holder = subprocess.Popen(['bash','-c','source "$1"; mq_operation_lock "$2" || exit $?; echo ready; read -r line',
                                  'bash',str(SCRIPT),str(self.inv1)], env=self.env,cwd=ROOT,
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(),'ready')
            self.assertNotEqual(self.run_script(self.inv2,'true').returncode,0)
        finally:
            holder.communicate(input='release\n',timeout=5)
        self.assertEqual(self.run_script(self.inv2,'true').returncode,0)

    def test_nested_wrapper_reuses_lock(self):
        r=self.run_script(self.inv1,'bash -c \'source "$1"; mq_operation_lock "$2"\' bash "$1" "$3"',self.inv2)
        self.assertEqual(r.returncode,0,r.stderr)

    def test_different_cluster_can_lock(self):
        hosts=self.inv2/'hosts.yml'
        hosts.write_text(hosts.read_text().replace('192.0.2.1','192.0.2.11'))
        r=self.run_script(self.inv1,'bash -c \'source "$1"; mq_operation_lock "$2"\' bash "$1" "$3"',self.inv2)
        self.assertEqual(r.returncode,0,r.stderr)


if __name__ == '__main__':
    unittest.main()

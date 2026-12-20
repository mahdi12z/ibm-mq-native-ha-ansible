import copy
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"bin"))
from add_qm_plan import load
from add_qm_enroll import enrollment

class Enrollment(unittest.TestCase):
    def setUp(self):
        inv = ROOT/"inventories/example"
        self.inv = load(inv/"hosts.yml")
        self.site = load(inv/"group_vars/all/site.yml")
        self.req = load(ROOT/"add-qm.example.yml")
        self.req["replication_ca_sha256"]="a"*64
        self.req["authorize_add"]=True
        self.monitor = load(ROOT/"monitoring.example.yml")

    def test_expanded_without_modifying_input(self):
        original = copy.deepcopy((self.site,self.monitor))
        p, future, cfg = enrollment(self.inv,self.site,self.req,self.monitor)
        self.assertEqual((self.site,self.monitor),original)
        self.assertEqual([q["name"] for q in future["mq_queue_managers"]],["QM01","QM02"])
        self.assertEqual(cfg["monitoring_ports"],p["monitoring_ports"])
        self.assertEqual(cfg["monitoring_ports"]["QM01"],9157)

    def test_reject_changed_existing_port(self):
        self.monitor["monitoring_ports"]={"QM01":9199}
        with self.assertRaises(ValueError):
            enrollment(self.inv,self.site,self.req,self.monitor)

    def test_reject_migration_and_wrong_discovery(self):
        for key,value in (("monitoring_migrate_legacy",True),("monitoring_discovery_port",9199),
                          ("monitoring_manage_oam",False)):
            cfg=dict(self.monitor,**{key:value})
            with self.assertRaises(ValueError):
                enrollment(self.inv,self.site,self.req,cfg)

    def test_preserves_opt_in_autodiscovery_settings(self):
        self.monitor["monitoring_autodiscovery_enabled"] = True
        self.monitor["monitoring_autodiscovery_poll_interval"] = 45
        _, _, cfg = enrollment(self.inv, self.site, self.req, self.monitor)
        self.assertTrue(cfg["monitoring_autodiscovery_enabled"])
        self.assertEqual(cfg["monitoring_autodiscovery_poll_interval"], 45)

    def test_requires_explicit_approval(self):
        self.req["authorize_add"]=False
        with self.assertRaises(ValueError):
            enrollment(self.inv,self.site,self.req,self.monitor)

if __name__ == "__main__":
    unittest.main(verbosity=2)

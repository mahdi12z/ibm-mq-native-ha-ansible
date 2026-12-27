#!/usr/bin/env python3
"""Public plan and mocked command ordering; does not execute IBM MQ."""
import copy
import sys
import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"bin"))
from add_qm_plan import load,plan
from add_qm_app import application_plan,ccdt,remote_users
import add_qm_app_objects as objects

class Application(unittest.TestCase):
    def setUp(self):
        inv=ROOT/"inventories/example"
        self.inv=load(inv/"hosts.yml");self.site=load(inv/"group_vars/all/site.yml")
        for i,node in enumerate(self.inv["all"]["children"]["mq_nodes"]["hosts"].values(),1):
            node["mq_client_connection_host"]=f"client-{i}.example.net"
        self.req=load(ROOT/"add-qm.example.yml");self.req["replication_ca_sha256"]="a"*64
        self.base=plan(self.inv,self.site,self.req)
        self.cfg=load(ROOT/"add-qm-application.example.yml")
        self.cfg.update(server_ca_sha256="b"*64,client_ca_sha256="c"*64)
        self.tmp=tempfile.TemporaryDirectory()
        self.mq_bin=Path(self.tmp.name)/"mq"/"bin"
        self.data_root=Path(self.tmp.name)/"data"
        self.mq_bin.mkdir(parents=True)
        self.data_root.mkdir()
        self.qm_dir=self.data_root/"qmgrs"/"QM02"
        self.qm_dir.mkdir(parents=True)
    def tearDown(self):
        self.tmp.cleanup()
    def prepared(self):
        p=application_plan(self.base,self.cfg)
        p["remote_admin_identities"]=remote_users(self.base)
        p["client_issuer"]="CN=approved client CA"
        return p
    def test_explicit_reuse_only_for_configured_clients(self):
        name = self.cfg["clients"][0]["name"]
        config = dict(self.cfg, reuse_existing_users=[name])
        self.assertEqual(application_plan(self.base, config)["config"]["reuse_existing_users"], [name])
        for invalid in (["unknown"], [name, name], None):
            with self.assertRaises(ValueError):
                application_plan(self.base, dict(self.cfg, reuse_existing_users=invalid))

    def test_dns_ccdt_and_isolation(self):
        saved=copy.deepcopy((self.base,self.cfg))
        p=self.prepared();d=ccdt(p)
        self.assertEqual((self.base,self.cfg),saved)
        self.assertEqual(d["channel"][0]["clientConnection"]["queueManager"],"QM02")
        self.assertEqual(d["channel"][0]["clientConnection"]["connection"][0]["host"],"client-1.example.net")
        self.assertEqual(len(d["channel"][0]["clientConnection"]["connection"]),3)
    def test_runtime_paths_are_explicit_and_canonical(self):
        mq_bin,data_root,installation=objects.validate_runtime_paths(str(self.mq_bin),str(self.data_root),"InstallTest")
        self.assertEqual(mq_bin,self.mq_bin)
        self.assertEqual(data_root,self.data_root)
        self.assertEqual(installation,"InstallTest")
        objects.MQ_BIN=self.mq_bin
        objects.DATA_ROOT=self.data_root
        objects.MQ_INSTALLATION="InstallTest"
        with patch.object(objects,"run",return_value="QueueManager:\n   Name=QM02\n   Directory=QM02\n   Prefix="+str(self.data_root)+"\n   InstallationName=InstallTest\n"):
            self.assertEqual(objects.qm_data_dir("QM02"),self.qm_dir)
        good_install = "\n".join(["InstName: InstallTest", "InstPath: "+str(self.mq_bin.parent), "State: Available"])
        with patch.object(objects,"run",return_value=good_install):
            objects.verify_registered_installation()
        bad_install = "\n".join(["InstName: InstallTest", "InstPath: /wrong/path", "State: Available"])
        with patch.object(objects,"run",return_value=bad_install):
            with self.assertRaises(ValueError):
                objects.verify_registered_installation()
        with self.assertRaises(ValueError):
            objects.validate_runtime_paths("relative/bin",str(self.data_root),"InstallTest")
        with self.assertRaises(ValueError):
            objects.validate_runtime_paths(str(self.mq_bin),str(self.data_root/".."/"data"),"InstallTest")

    def test_no_injection_or_privileged_user(self):
        for value in ("SYSTEM.ADMIN.SVRCONN","APP') START LISTENER('X","*"):
            cfg=copy.deepcopy(self.cfg);cfg["channel_name"]=value
            with self.assertRaises(ValueError):application_plan(self.base,cfg)
        cfg=copy.deepcopy(self.cfg);cfg["clients"][0]["name"]="mqm"
        with self.assertRaises(ValueError):application_plan(self.base,cfg)
    def test_no_ca_reuse_or_missing_dns(self):
        cfg=dict(self.cfg,client_ca_sha256="a"*64)
        with self.assertRaises(ValueError):application_plan(self.base,cfg)
        base=copy.deepcopy(self.base);del next(iter(base["nodes"].values()))["mq_client_connection_host"]
        with self.assertRaises(ValueError):application_plan(base,self.cfg)
    def test_reject_unauthorized_queue_and_permissions(self):
        for grants in ({"SYSTEM.ADMIN.COMMAND.QUEUE":["put"]},{"APP.REQUEST":["alladm"]}):
            cfg=copy.deepcopy(self.cfg);cfg["clients"][0]["permissions"]=grants
            with self.assertRaises(ValueError):application_plan(self.base,cfg)
    def test_commands_secure_and_listener_manual(self):
        statements=objects.commands(self.prepared(),self.data_root/"qmgrs"/"QM02")
        joined="\n".join(statements)
        self.assertIn("SSLCAUTH(REQUIRED)",joined)
        self.assertIn("SSLKEYR('"+str(self.data_root)+"/qmgrs/QM02/ssl/application/keystore')",joined)
        self.assertIn("SSLPEER('CN=orderapp')",joined)
        self.assertIn("SSLCERTI('CN=approved client CA')",joined)
        self.assertIn("CHLAUTH('SYSTEM.ADMIN.SVRCONN') TYPE(ADDRESSMAP) ADDRESS('*') USERSRC(NOACCESS)",joined)
        self.assertIn("DEFPSIST(YES)",joined)
        self.assertIn("CONTROL(MANUAL)",statements[-1])
        self.assertNotIn("START LISTENER",joined)
        self.assertNotIn("CHLAUTH(DISABLED)",joined)
        self.assertNotIn("MCAUSER('mqm')",joined)
    def test_failure_does_not_expose_listener(self):
        p=self.prepared();events=[]
        def mqsc(qm,node,statement):
            self.assertEqual(qm,"QM02");events.append(statement)
        with patch.object(objects,"active"),patch.object(objects,"verify_registered_installation"),patch.object(objects,"qm_data_dir",return_value=self.qm_dir),patch.object(objects,"check_conn_auth"),patch.object(objects,"check_fresh"),patch.object(objects,"mqsc",side_effect=mqsc),patch.object(objects,"grant_or_verify",side_effect=RuntimeError("OAM failed")):
            with self.assertRaises(RuntimeError):objects.configure(p,"ibmmq1","apply",str(self.mq_bin),str(self.data_root),"InstallTest")
        self.assertFalse(any("START LISTENER" in x or "CONTROL(QMGR)" in x for x in events))
    def test_successful_sequence_and_verify_only(self):
        p=self.prepared();events=[]
        def mqsc(qm,node,statement):
            self.assertEqual(qm,"QM02");events.append(statement)
        with patch.object(objects,"active"),patch.object(objects,"verify_registered_installation"),patch.object(objects,"qm_data_dir",return_value=self.qm_dir),patch.object(objects,"check_conn_auth"),patch.object(objects,"check_fresh"),patch.object(objects,"mqsc",side_effect=mqsc),patch.object(objects,"grant_or_verify",side_effect=lambda *a:events.append("OAM")),patch.object(objects,"verify",side_effect=lambda p,n,mode:events.append("VERIFY "+mode)),patch.object(objects,"running",side_effect=lambda *a:events.append("RUNNING")):
            objects.configure(p,"ibmmq1","apply",str(self.mq_bin),str(self.data_root),"InstallTest")
            self.assertLess(events.index("OAM"),events.index("VERIFY MANUAL"))
            self.assertLess(events.index("VERIFY MANUAL"),events.index("START LISTENER('APP.LISTENER')"))
            events.clear();objects.configure(p,"ibmmq2","verify",str(self.mq_bin),str(self.data_root),"InstallTest")
            self.assertEqual(events,["VERIFY QMGR","RUNNING"])
    def test_readback_failure_attempts_safe_listener_stop(self):
        p=self.prepared();events=[]
        def mqsc(qm,node,statement):events.append(statement)
        def verify(p,node,control):
            if control=="QMGR":raise ValueError("readback mismatch")
        with patch.object(objects,"active"),patch.object(objects,"verify_registered_installation"),patch.object(objects,"qm_data_dir",return_value=self.qm_dir),patch.object(objects,"check_conn_auth"),patch.object(objects,"check_fresh"),patch.object(objects,"mqsc",side_effect=mqsc),patch.object(objects,"grant_or_verify"),patch.object(objects,"verify",side_effect=verify),patch.object(objects,"running"):
            with self.assertRaises(ValueError):objects.configure(p,"ibmmq1","apply",str(self.mq_bin),str(self.data_root),"InstallTest")
        self.assertEqual(events[-2:],["ALTER LISTENER('APP.LISTENER') TRPTYPE(TCP) CONTROL(MANUAL)","STOP LISTENER('APP.LISTENER')"])

if __name__=="__main__":
    unittest.main(verbosity=2)

import importlib.util
import pathlib
import unittest

P = pathlib.Path(__file__).resolve().parents[1] / "monitoring" / "reconcile.py"
spec = importlib.util.spec_from_file_location("reconcile", P)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def sample(role="Active", quorum="3/3", sync="yes", backlog=0):
    return (
        f"QMNAME(TESTQM) ROLE({role}) INSTANCE(node-a) INSYNC({sync}) QUORUM({quorum}) GRPLSN(<0:0:1:0>)\n"
        f" INSTANCE(node-a) ROLE({role}) INSYNC({sync}) BACKLOG({backlog}) HASTATUS(Normal)\n"
        " INSTANCE(node-b) ROLE(Replica) INSYNC(yes) BACKLOG(9) HASTATUS(Normal)\n"
        " INSTANCE(node-c) ROLE(Replica) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)\n"
    )

class NativeHA(unittest.TestCase):
    def test_active(self):
        s=mod.parse(sample(),"TESTQM")
        self.assertEqual(s["active"],1)
        self.assertEqual(s["backlog_kilobytes"],0)
    def test_replica_uses_local_not_other_peer(self):
        s=mod.parse(sample("Replica","2/3","no",123),"TESTQM")
        self.assertEqual((s["active"],s["quorum_members"],s["in_sync"],s["backlog_kilobytes"]),(0,2,0,123))
    def test_unknown(self):
        for raw in ("",sample("Unknown"),sample(quorum="4/3"),sample(backlog=-1),sample().replace("INSTANCE(node-a) ROLE(Active)","INSTANCE(node-z) ROLE(Active)")):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    mod.parse(raw,"TESTQM")
    def test_exact_preempted_state(self):
        raw="QMNAME(TESTQM) ROLE(Unknown) INSTANCE(node-a) INSYNC(no) QUORUM(0/3)"
        status="QMNAME(TESTQM) STATUS(Ended preemptively)"
        self.assertTrue(mod.known_preempted(raw,status,"TESTQM"))
        self.assertFalse(mod.known_preempted(raw,status.replace("preemptively","normally"),"TESTQM"))
    def test_wrong_qm(self):
        with self.assertRaises(ValueError):
            mod.parse(sample(),"OTHER")


if __name__ == "__main__":
    unittest.main(verbosity=2)

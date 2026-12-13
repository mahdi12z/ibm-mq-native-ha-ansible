#!/usr/bin/env python3
"""Pure fixtures: validate health and election checks; not a live IBM MQ test."""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_add_qm", ROOT/"acceptance/check-add-qm.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

NODES = ["mq-a", "mq-b", "mq-c"]

def view(local, active, absent=None):
    live = set(NODES) - ({absent} if absent else set())
    role = lambda n: "Active" if n == active else "Replica"
    header = f"QMNAME(QM02) ROLE({role(local)}) INSTANCE({local}) INSYNC(yes) QUORUM({len(live)}/3)"
    return "\n".join([header] + [
        f" INSTANCE({node}) ROLE({role(node)}) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)"
        for node in sorted(live)
    ] + ([f" INSTANCE({absent}) ROLE(Unknown) INSYNC(no) BACKLOG(0) HASTATUS(Unknown)"] if absent else []))

class TestAcceptance(unittest.TestCase):
    def test_full_and_recovered(self):
        for active in NODES:
            maps = [module.parse_view(view(local, active), "QM02", local, NODES) for local in NODES]
            self.assertTrue(all(m == maps[0] for m in maps))
            self.assertEqual(maps[0][active], "Active")

    def test_two_survivors_agree(self):
        first = module.parse_view(view("mq-b", "mq-b", "mq-a"), "QM02", "mq-b", NODES, "mq-a")
        second = module.parse_view(view("mq-c", "mq-b", "mq-a"), "QM02", "mq-c", NODES, "mq-a")
        self.assertEqual(first, second)
        self.assertEqual(first, {"mq-b": "Active", "mq-c": "Replica"})

    def test_double_active(self):
        with self.assertRaises(ValueError):
            module.parse_view(view("mq-a","mq-a").replace("INSTANCE(mq-b) ROLE(Replica)",
                              "INSTANCE(mq-b) ROLE(Active)"), "QM02", "mq-a", NODES)

    def test_wrong_local_or_qm(self):
        for text in (view("mq-b", "mq-a"), view("mq-a","mq-a").replace("QM02","QM03")):
            with self.assertRaises(ValueError):
                module.parse_view(text, "QM02", "mq-a", NODES)

    def test_missing_peer_or_wrong_quorum(self):
        for text in (view("mq-a","mq-a").replace("QUORUM(3/3)","QUORUM(1/3)"),
                     "\n".join(view("mq-a","mq-a").splitlines()[:-1])):
            with self.assertRaises(ValueError):
                module.parse_view(text, "QM02", "mq-a", NODES)

    def test_backlog_and_not_in_sync(self):
        for text in (view("mq-a","mq-a").replace("BACKLOG(0)","BACKLOG(9)"),
                     view("mq-a","mq-a").replace("INSYNC(yes)","INSYNC(no)")):
            with self.assertRaises(ValueError):
                module.parse_view(text,"QM02","mq-a",NODES)

    def test_stopped_instance_still_active(self):
        text = view("mq-b","mq-b","mq-a").replace("INSTANCE(mq-a) ROLE(Unknown)",
                                                  "INSTANCE(mq-a) ROLE(Active)")
        with self.assertRaises(ValueError):
            module.parse_view(text,"QM02","mq-b",NODES,"mq-a")

    def test_duplicate_peer_or_header(self):
        text = view("mq-a","mq-a")
        for extra in (text.splitlines()[0], text.splitlines()[1]):
            with self.assertRaises(ValueError):
                module.parse_view(text+"\n"+extra,"QM02","mq-a",NODES)

if __name__ == "__main__":
    unittest.main(verbosity=2)

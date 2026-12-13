import importlib.util
import pathlib
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("diag",ROOT/"acceptance/mqweb-chlauth-diagnose.py")
diag=importlib.util.module_from_spec(spec);spec.loader.exec_module(diag)
class Diagnostics(unittest.TestCase):
    def test_only_read_only_and_exact_context(self):
        queries=diag.build_queries("ORDER_QM","APP.WEB","192.0.2.1","mqm","CN=bridge","CN=approved CA")
        self.assertTrue(all(x.startswith("DISPLAY ") for x in queries))
        self.assertIn("MATCH(RUNCHECK)",queries[-1])
        self.assertIn("SSLCERTI('CN=approved CA')",queries[-1])
    def test_reject_injection_and_partial_dn(self):
        for name in ("APP') ALTER QMGR", "*","APP\nBAD"):
            with self.assertRaises(ValueError):diag.build_queries("ORDER_QM",name,"192.0.2.1","mqm")
        with self.assertRaises(ValueError):diag.build_queries("ORDER_QM","APP.WEB","192.0.2.1","mqm","CN=bridge")
    def test_sanitized_privileged_mapping(self):
        data=diag.summarize("AMQ9776E MCAUSER(mqm) USERSRC(MAP) PASSWORD(never-print) SSLPEER(CN=internal)")
        self.assertTrue(data["privileged_mapping_observed"])
        self.assertEqual(data["codes"],["AMQ9776E"])
        self.assertNotIn("never-print",str(data))
        self.assertNotIn("CN=internal",str(data))
if __name__=="__main__":unittest.main(verbosity=2)

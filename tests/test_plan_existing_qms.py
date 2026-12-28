import importlib.util
from pathlib import Path
import unittest

p = Path(__file__).resolve().parents[1] / "bin" / "plan-existing-qms.py"
spec = importlib.util.spec_from_file_location("planner", p)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.report = {"read_only": True, "registries_complete": True, "queue_managers": {
            "ONE": {"ha": "healthy", "active_nodes": ["n1"],
                    "web_registration": {"n1": "present", "n2": "present", "n3": "present"},
                    "active_observation": {"channels": [], "rules": [], "auth": {"AUTHTYPE": "IDPWOS"}}}}}

    def test_default_preserves(self):
        q = mod.plan(self.report, {})["queue_managers"]["ONE"]
        self.assertEqual(q["application_auth"], "preserve")
        self.assertFalse(q["deployment_authorized"])

    def test_mixed_policy_and_partial_web(self):
        self.report["queue_managers"]["ONE"]["web_registration"]["n2"] = "missing"
        q = mod.plan(self.report, {"ONE": {"application_auth": "mtls", "web": "enroll_mtls"}})["queue_managers"]["ONE"]
        self.assertIn("review_partial_web_registration", q["blockers"])
        self.assertEqual(q["application_auth"], "mtls")

    def test_unhealthy_and_unknown(self):
        self.report["queue_managers"]["ONE"]["ha"] = "degraded"
        self.assertIn("review_native_ha", mod.plan(self.report, {})["queue_managers"]["ONE"]["blockers"])
        with self.assertRaises(ValueError):
            mod.plan(self.report, {"OTHER": {}})

    def test_incomplete_registry(self):
        self.report["registries_complete"] = False
        with self.assertRaises(ValueError):
            mod.plan(self.report, {})

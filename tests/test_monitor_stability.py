import importlib.util
import subprocess
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "monitor_wait", Path(__file__).resolve().parents[1] / "acceptance/wait-monitor-stable.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class StabilityTests(unittest.TestCase):
    def exercise(self, states, timeout=12, samples=3):
        now = [0]
        seq = iter(states)
        def run(*args, **kwargs):
            state = next(seq, "deactivating")
            return subprocess.CompletedProcess(args[0], 0 if state == "active" else 3, state, "")
        def sleep(seconds):
            now[0] += seconds
        return module.wait(["QM"], timeout, 1, samples, run=run,
                           clock=lambda: now[0], sleep=sleep)

    def test_transient_resets_counter(self):
        ok, states = self.exercise(["active", "deactivating", "active", "active", "active"])
        self.assertTrue(ok)
        self.assertEqual(states["QM"], "active")

    def test_timeout(self):
        ok, states = self.exercise(["deactivating"] * 20, timeout=4)
        self.assertFalse(ok)
        self.assertIn("deactivating", states["QM"])


if __name__ == "__main__":
    unittest.main()

"""Every security phase must receive the explicit resume flag."""
import unittest
from pathlib import Path


class ResumeTaskTests(unittest.TestCase):
    def test_all_security_commands_propagate_resume(self):
        content = (Path(__file__).resolve().parents[1] / "tasks/remote-security-enrollment.yml").read_text()
        for mode in ("--security-preflight", "--cms-enroll", "--authorize-active"):
            with self.subTest(mode=mode):
                self.assertIn(mode, content)
                task = next(part for part in content.split("\n- name:") if mode in part)
                self.assertIn("['--resume-security'] if web_security_resume", task)


if __name__ == "__main__":
    unittest.main()

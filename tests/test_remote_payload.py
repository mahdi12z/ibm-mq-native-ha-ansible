"""Regression coverage for inline remote Python payload separators."""
from pathlib import Path
import re
import unittest
from jinja2 import Environment

ROOT = Path(__file__).resolve().parents[1]


class RemotePayloadTests(unittest.TestCase):
    def test_rendered_payloads_compile(self):
        for name in ("add-qm-web-pki.yml", "add-qm-web.yml",
                     "existing-qm-web.yml", "add-qm-application.yml",
                     "tasks/remote-security-enrollment.yml"):
            with self.subTest(playbook=name):
                source = (ROOT / name).read_text()
                expressions = re.findall(
                    r"lookup\('ansible.builtin.file', playbook_dir \+ '/bin/remote_identity.py'\)"
                    r" ~ .*? ~ lookup\('ansible.builtin.file', playbook_dir \+ '/bin/[^']+'\)",
                    source,
                )
                self.assertTrue(expressions)
                env = Environment()
                env.globals["lookup"] = lambda plugin, path: Path(path).read_text().rstrip()
                for expression in expressions:
                    payload = env.from_string("{{ " + expression + " }}").render(playbook_dir=str(ROOT))
                    compile(payload, name, "exec")


if __name__ == "__main__":
    unittest.main()

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bundle", ROOT / "bin/check-prometheus-bundle.py")
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


class BundleTests(unittest.TestCase):
    def test_digest_version_and_extra_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = b"fixture"
            (root / "prometheus.deb").write_bytes(data)
            (root / "SHA256SUMS").write_text(hashlib.sha256(data).hexdigest() + "  prometheus.deb\n")
            with patch.object(bundle.subprocess, "check_output",
                              return_value="Package: prometheus\nVersion: 1.2\n"):
                bundle.check(root, "1.2")
                with self.assertRaises(ValueError):
                    bundle.check(root, "1.3")
                (root / "extra").write_text("unapproved")
                with self.assertRaises(ValueError):
                    bundle.check(root, "1.2")
                (root / "extra").unlink()
                (root / "prometheus.deb").write_bytes(b"modified")
                with self.assertRaises(ValueError):
                    bundle.check(root, "1.2")

    def test_no_static_qm_list(self):
        template = (ROOT / "roles/mq_prometheus/templates/prometheus.yml.j2").read_text()
        self.assertIn("http_sd_configs:", template)
        self.assertIn("127.0.0.1:$1", template)
        self.assertNotIn("mq_queue_managers", template)


if __name__ == "__main__":
    unittest.main()

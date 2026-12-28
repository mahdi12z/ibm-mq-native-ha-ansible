from pathlib import Path
import runpy
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
SCRIPT = Path(__file__).resolve().parents[1] / "bin/discover-existing-ca.py"
DISCOVER = runpy.run_path(str(SCRIPT))["discover"]
CHECKER = runpy.run_path(str(SCRIPT.with_name("check-existing-ca.py")))


class DiscoveryTests(unittest.TestCase):
    def test_rejects_unapproved_or_duplicate_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            for pins in ({}, dict.fromkeys(CHECKER["ROLES"], "a" * 64)):
                with self.assertRaises(ValueError):
                    DISCOVER([Path(tmp)], pins, CHECKER)

    def test_rejects_symlink_root_and_missing_material(self):
        pins = {role: f"{i:064x}" for i, role in enumerate(CHECKER["ROLES"], 1)}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            link = root / "link"
            link.symlink_to(root, target_is_directory=True)
            for search in (root, link):
                with self.assertRaises(ValueError):
                    DISCOVER([search], pins, CHECKER)

    def test_pinned_certificates_and_matching_keys(self):
        import test_existing_ca as fixtures
        fixtures.ExistingCATest.setUpClass()
        try:
            config = fixtures.ExistingCATest.config
            pins = {role: entry["sha256"] for role, entry in config.items()}
            root = fixtures.ExistingCATest.root
            self.assertEqual(DISCOVER([root], pins, CHECKER), config)
            duplicate = root / "duplicate.crt"
            duplicate.write_bytes(Path(config["replication"]["certificate"]).read_bytes())
            try:
                with self.assertRaises(ValueError):
                    DISCOVER([root], pins, CHECKER)
            finally:
                duplicate.unlink()
        finally:
            fixtures.ExistingCATest.tearDownClass()

import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    'offline_bundle', Path(__file__).resolve().parents[1] / 'bin/prepare-offline-bundle.py')
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


class BundleTests(unittest.TestCase):
    def test_pinned_local_artifact_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'source'
            src.write_bytes(b'approved')
            dst = Path(tmp) / 'dest'
            config = {'source': str(src), 'sha256': bundle.digest(src)}
            bundle.artifact(config, dst)
            self.assertEqual(dst.read_bytes(), b'approved')
            with self.assertRaises(FileExistsError):
                bundle.artifact(config, dst)

    def test_reject_unpinned_and_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / 'dest'
            with self.assertRaises(ValueError):
                bundle.artifact({'source': 'http://example.invalid/file', 'sha256': '0'*64}, dst)
            with self.assertRaises(ValueError):
                bundle.artifact({'source': '/missing', 'sha256': 'bad'}, dst)
            self.assertFalse(dst.exists())

    def test_manifest_relative_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'nested').mkdir()
            (root / 'nested/file').write_bytes(b'data')
            bundle.write_manifest(root)
            self.assertEqual((root / 'SHA256SUMS').read_text(),
                             bundle.digest(root / 'nested/file') + '  nested/file\n')

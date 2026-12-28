"""Offline regression tests for the existing CA preflight."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
spec = importlib.util.spec_from_file_location("existing_ca", ROOT / "bin/check-existing-ca.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ExistingCATest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.config = {}
        now = datetime.now(timezone.utc)
        for role in module.ROLES:
            key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, role)])
            cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                    .public_key(key.public_key()).serial_number(x509.random_serial_number())
                    .not_valid_before(now - timedelta(days=1))
                    .not_valid_after(now + timedelta(days=365))
                    .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                    .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
                        key_encipherment=False, data_encipherment=False, key_agreement=False,
                        key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False),
                        critical=True).sign(key, hashes.SHA256()))
            cp = cls.root / (role + ".crt")
            kp = cls.root / (role + ".key")
            cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            kp.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            kp.chmod(0o600)
            cls.config[role] = dict(certificate=str(cp), private_key=str(kp),
                                    sha256=module.fingerprint(cert))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def copy_config(self):
        return {k: dict(v) for k, v in self.config.items()}

    def test_valid(self):
        self.assertEqual(len(module.validate(self.config)), len(module.ROLES))

    def test_wrong_pin(self):
        c = self.copy_config()
        c["replication"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            module.validate(c)

    def test_wrong_key(self):
        c = self.copy_config()
        c["replication"]["private_key"] = c["remote_admin"]["private_key"]
        with self.assertRaises(ValueError):
            module.validate(c)

    def test_shared_ca_rejected(self):
        c = self.copy_config()
        c["remote_admin"] = dict(c["replication"])
        with self.assertRaises(ValueError):
            module.validate(c)

    def test_public_permissions_and_symlinks_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory) / "key"
            key.write_bytes(Path(self.config["replication"]["private_key"]).read_bytes())
            key.chmod(0o644)
            with self.assertRaises(ValueError):
                module.protected_key(key)
            key.chmod(0o600)
            link = Path(directory) / "link"
            link.symlink_to(key)
            with self.assertRaises(ValueError):
                module.protected_key(link)


if __name__ == "__main__":
    unittest.main()

import importlib.util
from pathlib import Path
import sys
import unittest
from datetime import datetime, timedelta, timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
spec = importlib.util.spec_from_file_location("endpoint_signer", ROOT / "bin/sign-existing-endpoints.py")
signer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(signer)


class EndpointSigningTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        cls.leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test CA")])
        now = datetime.now(timezone.utc)
        cls.ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(cls.ca_key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), True)
            .sign(cls.ca_key, hashes.SHA256()))

    def csr(self, cn):
        return (x509.CertificateSigningRequestBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("unapproved.example")]), False)
            .sign(self.leaf_key, hashes.SHA256()))

    def test_server_uses_only_approved_san(self):
        policy = dict(cn="node.example", dns=["node.example"], ips=[], eku=["serverAuth"])
        cert = signer.issue(self.csr("node.example"), self.ca, self.ca_key, policy)
        signer.check_leaf(cert, self.ca, policy, datetime.now(timezone.utc))

    def test_wrong_subject_rejected(self):
        with self.assertRaises(ValueError):
            signer.issue(self.csr("other.example"), self.ca, self.ca_key,
                dict(cn="node.example", dns=["node.example"], ips=[], eku=["serverAuth"]))

    def test_csr_validation_even_on_retry(self):
        policy = dict(cn="node.example", dns=["node.example"], ips=[], eku=["serverAuth"])
        signer.validate_csr(self.csr("node.example"), policy)
        with self.assertRaises(ValueError):
            signer.validate_csr(self.csr("other.example"), policy)

    def test_client(self):
        policy = dict(cn="bridge", dns=[], ips=[], eku=["clientAuth"])
        cert = signer.issue(self.csr("bridge"), self.ca, self.ca_key, policy)
        signer.check_leaf(cert, self.ca, policy, datetime.now(timezone.utc))


if __name__ == "__main__":
    unittest.main()

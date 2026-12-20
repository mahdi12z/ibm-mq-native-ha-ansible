import pathlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
from cert_expiry import inspect_certificates


class CertExpiry(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=pathlib.Path(self.temp.name)
        self.now=datetime(2026,1,1,tzinfo=timezone.utc)
        self.key=ec.generate_private_key(ec.SECP256R1())

    def tearDown(self):
        self.temp.cleanup()

    def cert(self,name,start,end):
        dn=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,name)])
        cert=(x509.CertificateBuilder().subject_name(dn).issuer_name(dn)
              .public_key(self.key.public_key()).serial_number(x509.random_serial_number())
              .not_valid_before(start).not_valid_after(end).sign(self.key,hashes.SHA256()))
        return cert.public_bytes(serialization.Encoding.PEM)

    def test_earliest_certificate_in_bundle_is_reported(self):
        old=self.cert('ca',self.now-timedelta(days=1),self.now+timedelta(days=10))
        leaf=self.cert('leaf',self.now-timedelta(days=1),self.now+timedelta(days=90))
        path=self.base/'bundle.crt'; path.write_bytes(leaf+old)
        result=inspect_certificates({'remote-admin':str(path)},30,now=self.now)
        self.assertEqual(result['status'],'warning')
        self.assertEqual(result['items']['remote-admin']['minimum_days_remaining'],10)
        self.assertEqual(result['items']['remote-admin']['certificate_count'],2)

    def test_hard_failure_for_not_yet_valid_or_expired(self):
        path=self.base/'leaf.crt'
        path.write_bytes(self.cert('expired',self.now-timedelta(days=40),self.now-timedelta(days=1)))
        self.assertEqual(inspect_certificates({'leaf':str(path)},30,now=self.now)['status'],'invalid')
        path.write_bytes(self.cert('future',self.now+timedelta(hours=1),self.now+timedelta(days=90)))
        self.assertEqual(inspect_certificates({'leaf':str(path)},30,now=self.now)['status'],'invalid')

    def test_reject_private_key_or_symlink_input(self):
        p=self.base/'leaf.crt'; p.write_bytes(self.cert('leaf',self.now-timedelta(days=1),self.now+timedelta(days=90)))
        q=self.base/'link.crt'; q.symlink_to(p)
        with self.assertRaises(ValueError):
            inspect_certificates({'leaf':str(q)},30,now=self.now)
        p.write_bytes(p.read_bytes()+self.key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        with self.assertRaises(ValueError):
            inspect_certificates({'leaf':str(p)},30,now=self.now)

    def test_healthy_bundle(self):
        p=self.base/'leaf.crt'; p.write_bytes(self.cert('leaf',self.now-timedelta(days=1),self.now+timedelta(days=90)))
        result=inspect_certificates({'replication':str(p)},30,now=self.now)
        self.assertEqual(result['status'],'ok')
        self.assertFalse(result['rotation_performed'])


if __name__=='__main__':
    unittest.main()

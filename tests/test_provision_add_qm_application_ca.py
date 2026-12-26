import json, os, sys, tempfile, unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bin'))
from sign_add_qm_application import issue, sign
from sign_add_qm import sign as replication_sign, write_new
from pki_policy import fingerprint
from add_qm_app import application_plan
from provision_add_qm_application_ca import provision

class ApplicationCA(unittest.TestCase):
    def test_provision_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); state=root/'add'; state.mkdir(mode=0o700)
            (state/'csr').mkdir(mode=0o700)
            def ca(name):
                key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
                subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,name)])
                now=datetime.now(timezone.utc)
                cert=(x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=730)).add_extension(x509.BasicConstraints(True,0),True).add_extension(x509.KeyUsage(False,False,False,False,False,True,True,False,False),True).sign(key,hashes.SHA256()))
                cp=root/(name+'.crt'); kp=root/(name+'.key')
                write_new(cp,cert.public_bytes(serialization.Encoding.PEM)); write_new(kp,key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
                return cert,cp,kp
            def csr(path,cn):
                key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
                obj=x509.CertificateSigningRequestBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,cn)])).sign(key,hashes.SHA256())
                write_new(path,obj.public_bytes(serialization.Encoding.PEM)); return obj
            rc,rp,rk=ca('replication')
            nodes={f'host-{i}':{'replication_address':f'r{i}.example.test','mq_client_connection_host':f'a{i}.example.test'} for i in range(3)}
            base={'qm':{'name':'FUTURE_42'},'nodes':nodes,'ca_sha256':fingerprint(rc),'state_dir':str(state)}
            write_new(state/'add-plan.json',json.dumps(base).encode())
            for n,h in nodes.items(): csr(state/'csr'/(n+'.csr'),h['replication_address'])
            replication_sign(state,rp,rk)
            out=root/'new-ca'
            pins=provision(base,out,730)
            self.assertEqual(pins,provision(base,out,730))
            self.assertNotEqual(pins['server_ca_sha256'],pins['client_ca_sha256'])
            self.assertNotIn(base['ca_sha256'],pins.values())
            with self.assertRaises(ValueError): provision(base,out,731)
            with self.assertRaises(ValueError): provision(base,state/'ca',730)
            (out/'client-ca.key').chmod(0o644)
            with self.assertRaises(ValueError): provision(base,out,730)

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

class RemoteCA(unittest.TestCase):
    def test_provision_and_sign(self):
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
            rc,rp,rk=ca('replication'); sc,sp,sk=ca('server'); cc,cp,ck=ca('client')
            nodes={f'host-{i}':{'replication_address':f'r{i}.example.test','mq_client_connection_host':f'a{i}.example.test'} for i in range(3)}
            base={'qm':{'name':'FUTURE_42','listener_port':14123},'nodes':nodes,'ca_sha256':fingerprint(rc),'state_dir':str(state)}
            write_new(state/'add-plan.json',json.dumps(base).encode())
            for n,h in nodes.items(): csr(state/'csr'/(n+'.csr'),h['replication_address'])
            replication_sign(state,rp,rk)
            cfg={'authorize_application':True,'listener_name':'L.TEST','channel_name':'C.TEST','queues':[{'name':'Q.TEST','max_depth':100}],'clients':[{'name':'futureuser','permissions':{'Q.TEST':['put']}}],'server_ca_sha256':fingerprint(sc),'client_ca_sha256':fingerprint(cc)}
            p=application_plan(base,cfg); app=Path(p['state_dir']); app.mkdir(mode=0o700); (app/'csr').mkdir(mode=0o700)
            write_new(app/'app-plan.json',json.dumps(p).encode())
            for n,h in nodes.items(): csr(app/'csr'/('server-'+n+'.csr'),h['mq_client_connection_host'])
            clients=root/'clients'; clients.mkdir(mode=0o700); obj=csr(clients/'client-futureuser.csr','futureuser')
            args=(p,sp,sk,cp,ck,clients,90)
            with self.assertRaises(ValueError): issue(obj,cc,serialization.load_pem_private_key(ck.read_bytes(),None),'wrong',None,'clientAuth',90)
            self.assertEqual(sign(*args),'SIGNING COMPLETE')
            self.assertTrue(sign(*args).startswith('UNCHANGED'))
            with self.assertRaises(ValueError): sign(*args[:-1],91)
            from sign_add_qm_remote import sign as remote_sign
            from provision_add_qm_remote_ca import provision
            out=root/'remote-ca'
            pins=provision(base,out,730)
            self.assertEqual(pins,provision(base,out,730))
            with self.assertRaises(ValueError): provision(base,out,731)
            with self.assertRaises(ValueError): provision(base,state/'ca',730)
            rp2=out/'remote-ca.crt'; rk2=out/'remote-ca.key'
            remote=x509.load_pem_x509_certificate(rp2.read_bytes())
            web=state/'web'; web.mkdir(mode=0o700); (web/'csr').mkdir(mode=0o700)
            identities={n:f'mqrweb{i}' for i,n in enumerate(sorted(nodes),1)}
            for n,cn in identities.items(): csr(web/'csr'/(n+'.csr'),cn)
            import hashlib
            config={'authorize_web':True,'channel_name':'WEB.TEST','issuer_cn':pins['issuer_cn'],'remote_ca_sha256':fingerprint(remote),'server_ca_sha256':fingerprint(sc),'client_ca_sha256':fingerprint(cc),'node_client_sha256':{n:hashlib.sha256(n.encode()).hexdigest() for n in nodes},'node_server_sha256':{n:fingerprint(x509.load_pem_x509_certificate((app/'signed'/('server-'+n+'.crt')).read_bytes())) for n in nodes},'vault_file':str(root/'vault.yml')}
            bad=dict(identities); bad[next(iter(bad))]='wrong'
            with self.assertRaises(ValueError): remote_sign(base,config,bad,rp2,rk2,90)
            self.assertFalse((web/'bundle').exists())
            result=remote_sign(base,config,identities,rp2,rk2,90)
            self.assertEqual(result,remote_sign(base,config,identities,rp2,rk2,90))
            with self.assertRaises(ValueError): remote_sign(base,config,identities,rp2,rk2,91)

            rk2.chmod(0o644)
            with self.assertRaises(ValueError): provision(base,out,730)

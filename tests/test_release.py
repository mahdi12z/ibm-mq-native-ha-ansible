import sys, pathlib, tempfile, json, os, re, subprocess, shutil, xml.etree.ElementTree as ET, unittest, yaml
from datetime import datetime,timedelta,timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jinja2 import Environment,FileSystemLoader,StrictUndefined
ROOT=pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'bin'))
from prepare import plan, verify_controller_keys, verify_signed_state, recover_mode
from pki import sign, name
from pki_policy import valid_dates, validate_bundle, validity_deadline
from types import SimpleNamespace
from nativeha_tls import render
from csr_policy import check_set

def fixture():
    hosts={f'ibmmq{i}':{'ansible_host':f'192.0.2.{i}','replication_address':f'ibmmq{i}.example.internal'} for i in range(1,4)}
    inv={'all':{'vars':{'ansible_user':'dev','ansible_port':22},'children':{'mq_nodes':{'hosts':hosts},'nginx_nodes':{'hosts':{'nginx':{'ansible_host':'192.0.2.4'}}}}}}
    site={k:True for k in ('nginx_domain_only','nginx_verify_backend_tls','mq_replication_tls_required','mq_application_mtls_required','mq_first_start_requires_tls','mq_independent_private_keys','site_offline_required')}
    site.update(nginx_allow_ip_frontend=False,site_deployment_ready=False,mq_storage_mode='independent_local',mq_client_route='direct_ccdt',mqweb_backend_tls_name='ibmmq-backend.internal',nginx_public_fqdn='mq.example.internal',mqweb_port=9443,nginx_https_port=443,mq_queue_managers=[dict(name='QM01',replication_port=9501,listener_port=14101,log_file_pages=8192,log_primary=10,log_secondary=10)],mq_install_path='/opt/mqm',mq_data_root='/var/mqm',mq_installation='Installation1')
    sec=dict(firewall_mode='unmanaged',management_cidrs=[],application_cidrs=[],ssh_cidrs=[],web_accounts=[dict(name='mqadmin',role='MQWebAdmin')],client_identities=[dict(name='mqapp01',queue_manager='QM01',certificate_dn='CN=mqapp01')])
    return inv,site,sec
class Release(unittest.TestCase):
    def test_static(self):
        for p in ROOT.rglob('*.py'): compile(p.read_text(),str(p),'exec')
        for p in ROOT.rglob('*.yml'):
            with self.subTest(path=str(p.relative_to(ROOT))): yaml.safe_load(p.read_text())
        subprocess.run(['bash','-n',str(ROOT/'bin/run')],check=True)
        site=(ROOT/'site.yml').read_text(); self.assertIn('import_playbook: audit.yml',site)
        self.assertLess(site.index('import_playbook: audit.yml'),site.index('Initialize new controller PKI state'))
        self.assertLess(site.index('Record TLS gate'),site.index('Start all Native HA instances'))
        self.assertNotRegex(site,r'\b(iptables|nftables|ufw|firewalld|dltmqm)\b')
    def test_recovery_fresh_and_ambiguous(self):
        inv,site,sec=fixture(); p=plan(inv,site,sec)
        with tempfile.TemporaryDirectory() as td:
            state=pathlib.Path(td)/'state'
            self.assertEqual(recover_mode(state,p),'fresh')
            state.mkdir(mode=0o700)
            (state/'unexpected').touch()
            with self.assertRaises(ValueError): recover_mode(state,p)
    def test_contract(self):
        inv,site,sec=fixture(); p=plan(inv,site,sec); self.assertEqual(len(p['endpoints']),14)
        self.assertEqual(len(set(x['trust_domain'] for x in p['endpoints'].values())),6)
        site['nginx_public_fqdn']='192.0.2.4'
        with self.assertRaises(ValueError): plan(inv,site,sec)
        inv,site,sec=fixture(); sec['management_cidrs']=['192.0.2.0/24']
        with self.assertRaises(ValueError): plan(inv,site,sec)
        inv,site,sec=fixture(); sec['client_identities'][0]['name']='mqm'
        with self.assertRaises(ValueError): plan(inv,site,sec)
    def test_custom_mq_paths_are_inventory_driven(self):
        inv,site,sec=fixture()
        site.update(mq_install_path='/srv/ibm/mq',mq_data_root='/data/ibm-mq',mq_installation='MQProduction')
        plan(inv,site,sec)
        for key,value in (('mq_install_path','relative/mq'),('mq_data_root','/data/../mq'),
                          ('mq_install_path','/'),('mq_installation','../escape')):
            invalid=dict(site); invalid[key]=value
            with self.assertRaises(ValueError):
                plan(inv,invalid,sec)

    def test_certificate_validity_limits(self):
        starts = datetime(2024, 2, 29, 12, 0, tzinfo=timezone.utc)
        ends = datetime(2034, 2, 28, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(validity_deadline(starts), ends)
        cert = SimpleNamespace(not_valid_before_utc=starts, not_valid_after_utc=ends)
        valid_dates(cert, starts)
        cert.not_valid_after_utc = starts + timedelta(days=365)
        valid_dates(cert, starts)
        cert.not_valid_after_utc = ends + timedelta(seconds=1)
        with self.assertRaisesRegex(ValueError, 'exceeds ten calendar years'):
            valid_dates(cert, starts)

    def test_pki_end_to_end_fixture(self):
        inv,site,sec=fixture(); p=plan(inv,site,sec)
        with tempfile.TemporaryDirectory() as td:
            d=pathlib.Path(td); (d/'csr').mkdir(); (d/'client-private').mkdir(mode=0o700); (d/'client-private').chmod(0o700); (d/'plan.json').write_text(json.dumps(p))
            for id,pol in p['endpoints'].items():
                k=rsa.generate_private_key(public_exponent=65537,key_size=3072); c=x509.CertificateSigningRequestBuilder().subject_name(name(pol['cn'])).sign(k,hashes.SHA256()); (d/'csr'/f'{id}.csr').write_bytes(c.public_bytes(serialization.Encoding.PEM))
                if pol['host'] == 'controller':
                    (d/'client-private'/f'{id}.key').write_bytes(k.private_bytes(
                        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                        serialization.NoEncryption()))
                    (d/'client-private'/f'{id}.key').chmod(0o600)
            sign(d); self.assertEqual(len(validate_bundle(p,d/'bundle')),14)

            for key in (d/'ca-private').glob('*.key'):
                self.assertEqual(key.stat().st_mode & 0o777, 0o600)

            for key in (d/'client-private').glob('*.key'):
                self.assertEqual(key.stat().st_mode & 0o777, 0o600)

            self.assertEqual(recover_mode(d,p),'signed')
            schema=d/'ccdt-schema-fixture.json'; schema.write_text('{}')
            self.assertEqual(recover_mode(d,p),'late')
            schema.unlink()
            roots = {path.stem: x509.load_pem_x509_certificate(path.read_bytes())
                     for path in (d/'bundle/ca').glob('*.crt')}
            self.assertEqual(len(roots), 6)
            for ca in roots.values():
                starts = ca.not_valid_before_utc
                day = 28 if (starts.month, starts.day) == (2, 29) else starts.day
                self.assertEqual(ca.not_valid_after_utc,
                                 starts.replace(year=starts.year + 10, day=day))
            for endpoint, policy in p['endpoints'].items():
                cert = x509.load_pem_x509_certificate((d/'bundle/issued'/f'{endpoint}.crt').read_bytes())
                ca = roots[policy['trust_domain']]
                self.assertEqual(cert.not_valid_before_utc, ca.not_valid_before_utc)
                self.assertEqual(cert.not_valid_after_utc, ca.not_valid_after_utc)
            with tempfile.TemporaryDirectory() as restored:
                moved = pathlib.Path(restored) / 'restored-state'
                shutil.copytree(d, moved)
                verify_signed_state(moved, p)
                verify_controller_keys(moved, p)
                key = moved / 'client-private' / 'client-QM01-mqapp01.key'
                key.chmod(0o644)
                with self.assertRaisesRegex(ValueError, 'unprotected key'):
                    verify_controller_keys(moved, p)
            with self.assertRaises(FileExistsError): sign(d)
            f=d/'csr/frontend.csr'; f.write_bytes((d/'csr/web-ibmmq1.csr').read_bytes())
            with self.assertRaises(ValueError): check_set(p,d/'csr')
    def test_tls_transform(self):
        old='NativeHALocalInstance:\n   Name=ibmmq1\nNativeHAInstance:\n   Name=ibmmq2\n   ReplicationAddress=ibmmq2.example.internal(9501)\n'
        new=render(old,'ibmmq1','/var/mqm/qmgrs/QM01/ssl/nativeha/keystore'); self.assertEqual(new,render(new,'ibmmq1','/var/mqm/qmgrs/QM01/ssl/nativeha/keystore'))
        with self.assertRaises(ValueError): render(new,'ibmmq1','/var/mqm/qmgrs/QM02/ssl/nativeha/keystore')
    def test_templates(self):
        inv,s,sec=fixture(); env=Environment(loader=FileSystemLoader(str(ROOT/'templates')),undefined=StrictUndefined)
        nginx=env.get_template('ibmmq-web.conf.j2').render(**s,nginx_tls_dir='/test',nginx_log_dir='/test',mqweb_backend_nodes=[{'address':f'192.0.2.{i}'} for i in range(1,4)])
        self.assertIn('ssl_reject_handshake on',nginx); self.assertIn('proxy_ssl_verify on',nginx); self.assertIn('server_name mq.example.internal',nginx)
        web=env.get_template('mqwebuser.xml.j2').render(**s,mqweb_pki_dir='/test',mqweb_accounts=sec['web_accounts'],mqweb_encoded_passwords={'keystore':'{aes}TEST','mqadmin':'{aes}TEST'},mqweb_bind_address='192.0.2.1'); ET.fromstring(web)
        mqsc=env.get_template('application.mqsc.j2').render(qm=s['mq_queue_managers'][0],mq_data_root='/var/mqm',security_inputs=sec,release_lab_queue='LAB.TEST',hostvars={'localhost':{'approved_remote_identities':{'node-a':'bridgea','node-b':'bridgeb','node-c':'bridgec'}}}); self.assertIn('SSLCAUTH(REQUIRED)',mqsc); self.assertIn('USERSRC(NOACCESS)',mqsc); self.assertNotIn('CHLAUTH(DISABLED)',mqsc); self.assertNotIn("MCAUSER('mqm')",mqsc)
if __name__=='__main__':
    os.umask(0o077); unittest.main(verbosity=2)

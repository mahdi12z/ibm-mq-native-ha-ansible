#!/usr/bin/env python3
"""Sign approved application CSRs; client private keys never enter this tool."""
import argparse
import copy
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from add_qm_app import application_plan, private_dir, validate_signed, client_dns
from add_qm_plan import load, plan, verify_certificates, require
from pki_policy import EKU, check_ca, check_leaf, fingerprint, read, spki, validity_deadline
from sign_add_qm import load_ca, secure_file, write_new, publish_noreplace, fsync_directory


def issue(csr, ca, key, cn, dns, eku, days):
    require(csr.is_signature_valid, 'Invalid CSR signature')
    require(csr.subject == x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]), 'CSR subject mismatch')
    pub = csr.public_key()
    require(isinstance(pub, rsa.RSAPublicKey) and pub.key_size >= 3072, 'Weak CSR key')
    # Never copy untrusted CSR extensions into issued certificates.
    now = datetime.now(timezone.utc).replace(microsecond=0)
    start = max(now - timedelta(minutes=5), ca.not_valid_before_utc)
    end = min(now + timedelta(days=days), validity_deadline(start), ca.not_valid_after_utc)
    builder = (x509.CertificateBuilder().subject_name(csr.subject).issuer_name(ca.subject)
               .public_key(pub).serial_number(x509.random_serial_number())
               .not_valid_before(start).not_valid_after(end)
               .add_extension(x509.BasicConstraints(False, None), True)
               .add_extension(x509.KeyUsage(True, False, True, False, False, False, False, False, False), True)
               .add_extension(x509.ExtendedKeyUsage([EKU[eku]]), False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), False))
    if dns:
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(dns)]), False)
    cert = builder.sign(key, hashes.SHA256())
    check_leaf(cert, ca, {'cn':cn, 'dns':[dns] if dns else [], 'ips':[], 'eku':[eku]}, now)
    return cert


def sign(p, server_cert, server_key, client_cert, client_key, client_csrs, days):
    require(type(days) is int and 31 <= days <= 3650, 'Invalid validity days')
    state = Path(p['state_dir']); root = Path(p['base']['state_dir'])
    require(state.is_absolute() and state.resolve() == state and state == root/'application', 'Unsafe state path')
    password_mode = p['config'].get('authentication', 'mtls') == 'os_password'
    for directory in (root, state, state/'csr'):
        private_dir(directory)
    if not password_mode:
        require(client_csrs is not None, 'Client CSR directory required')
        private_dir(client_csrs)
        require(client_csrs.resolve() == client_csrs, 'Unsafe client CSR directory')
    lock = os.open(state/'.application-sign.lock', os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(lock)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1, 'Unsafe lock')
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(json.loads(secure_file(root/'add-plan.json').read_text()) == p['base'], 'Add checkpoint mismatch')
        require(json.loads(secure_file(state/'app-plan.json').read_text()) == p, 'Application checkpoint mismatch')
        verify_certificates(p['base'])
        sc, sk = load_ca(server_cert, server_key, p['config']['server_ca_sha256'])
        if password_mode:
            cc = read(secure_file(client_cert)); ck = None
            check_ca(cc, datetime.now(timezone.utc))
            require(fingerprint(cc) == p['config']['client_ca_sha256'], 'Client CA pin mismatch')
        else:
            cc, ck = load_ca(client_cert, client_key, p['config']['client_ca_sha256'])
        repl = [x509.load_pem_x509_certificate((root/'signed'/name).read_bytes()) for name in ['replication-ca.crt', *(n+'.crt' for n in p['base']['nodes'])]]
        keys = {spki(c) for c in repl + [sc,cc]}
        require(len(keys)==len(repl)+2, 'Trust or replication key reuse')
        cn = cc.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        require(len(cc.subject)==1 and len(cn)==1 and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._-]{0,62}',cn[0].value), 'Invalid client CA subject')
        specs = []
        for node, host in sorted(p['base']['nodes'].items()):
            require(re.fullmatch(r'[A-Za-z0-9_.-]+',node) and node not in ('.','..'), 'Unsafe node name')
            dns = client_dns(p['base'], p['config'])[node]; name = 'server-'+node
            specs.append((name,state/'csr'/(name+'.csr'),sc,sk,dns,dns,'serverAuth'))
        for user in (p['config']['clients'] if not password_mode else []):
            name = 'client-'+user['name']
            specs.append((name,client_csrs/(name+'.csr'),cc,ck,user['name'],None,'clientAuth'))
        inputs = []
        for name,path,ca,key,cn,dns,eku in specs:
            raw = secure_file(path).read_bytes(); csr = x509.load_pem_x509_csr(raw)
            require(csr.is_signature_valid and csr.subject == x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,cn)]), 'CSR identity mismatch')
            require(spki(csr) not in keys, 'Duplicate CSR key'); keys.add(spki(csr))
            inputs.append((name,raw,csr,ca,key,cn,dns,eku))
        output = state/'signed'
        def manifest(directory):
            result = {'plan_sha256':p['fingerprint'],'validity_days':days,'certificates':{}}
            for name,raw,csr,ca,key,cn,dns,eku in inputs:
                cert = x509.load_pem_x509_certificate(secure_file(directory/(name+'.crt')).read_bytes())
                check_leaf(cert,ca,{'cn':cn,'dns':[dns] if dns else [],'ips':[],'eku':[eku]},datetime.now(timezone.utc))
                require(spki(cert)==spki(csr) and cert.subject==csr.subject,'Certificate CSR mismatch')
                result['certificates'][name]={'csr_sha256':hashlib.sha256(raw).hexdigest(),'certificate_sha256':fingerprint(cert)}
            for name,ca in [('server-ca',sc),('client-ca',cc)]:
                require(fingerprint(x509.load_pem_x509_certificate(secure_file(directory/(name+'.crt')).read_bytes()))==fingerprint(ca),'CA mismatch')
            return result
        if output.exists() or output.is_symlink():
            private_dir(output)
            require(json.loads(secure_file(output/'manifest.json').read_text())==manifest(output),'Existing bundle differs')
            validate_signed(copy.deepcopy(p))
            fsync_directory(state)
            return 'UNCHANGED: verified existing application bundle'
        staging = Path(tempfile.mkdtemp(prefix='.application-sign-',dir=state))
        try:
            for name,ca in [('server-ca',sc),('client-ca',cc)]:
                write_new(staging/(name+'.crt'),ca.public_bytes(serialization.Encoding.PEM))
            for name,raw,csr,ca,key,cn,dns,eku in inputs:
                cert=issue(csr,ca,key,cn,dns,eku,days)
                write_new(staging/(name+'.crt'),cert.public_bytes(serialization.Encoding.PEM))
            write_new(staging/'manifest.json',json.dumps(manifest(staging),sort_keys=True,indent=2).encode())
            fsync_directory(staging); publish_noreplace(staging,output); fsync_directory(state)
            validate_signed(copy.deepcopy(p))
            return 'SIGNING COMPLETE'
        finally:
            if staging.exists(): shutil.rmtree(staging)
    finally:
        os.close(lock)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('inventory','add','application','server-cert','server-key','client-cert','client-key','client-csrs'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--days',type=int,required=True)
    a=parser.parse_args(); request=load(a.add); cfg=load(a.application)
    require(request['authorize_add'] is True and cfg['authorize_application'] is True,'Explicit approval required')
    p=application_plan(plan(load(a.inventory/'hosts.yml'),load(a.inventory/'group_vars/all/site.yml'),request),cfg)
    print(sign(p,a.server_cert,a.server_key,a.client_cert,a.client_key,a.client_csrs,a.days))

if __name__=='__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: '+str(exc))


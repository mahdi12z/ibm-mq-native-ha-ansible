#!/usr/bin/env python3
"""Fresh lab roots and CSR signing, no overwrite. Controller only."""
import argparse, ipaddress, json, os, re
from pathlib import Path
from datetime import datetime, timedelta, timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as s
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from csr_policy import check_set, check_issued
from pki_policy import EKU, fingerprint, validity_deadline

def write(p,b):
    with p.open('xb') as f: f.write(b)

def write_private(p,b):
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(b)
def pem(k): return k.private_bytes(s.Encoding.PEM,s.PrivateFormat.PKCS8,s.NoEncryption())
def name(cn): return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,cn)])
def base(subject, issuer, key, not_before, not_after):
    return (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
            .public_key(key).serial_number(x509.random_serial_number())
            .not_valid_before(not_before).not_valid_after(not_after))

def root(domain, not_before, not_after):
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    subject = name('FourVM ' + domain)
    cert = (base(subject, subject, key.public_key(), not_before, not_after)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
            .sign(key, hashes.SHA256()))
    return key, cert

def leaf(policy, csr, k, ca):
    sans=[x509.DNSName(n) for n in policy['dns']]+[x509.IPAddress(ipaddress.ip_address(i)) for i in policy['ips']]
    b=base(csr.subject,ca.subject,csr.public_key(),ca.not_valid_before_utc,ca.not_valid_after_utc).add_extension(x509.BasicConstraints(False,None),True).add_extension(x509.KeyUsage(True,False,True,False,False,False,False,False,False),True).add_extension(x509.ExtendedKeyUsage([EKU[e] for e in policy['eku']]),False).add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(k.public_key()),False)
    if sans: b=b.add_extension(x509.SubjectAlternativeName(sans),False)
    return b.sign(k,hashes.SHA256())
def sign(state):
    p=json.loads((state/'plan.json').read_text()); csrdir=state/'csr'; check_set(p,csrdir)
    out=state/'bundle'; out.mkdir(mode=0o700); (out/'ca').mkdir(); (out/'issued').mkdir(); (state/'ca-private').mkdir(mode=0o700)
    not_before = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=5)
    not_after = validity_deadline(not_before)
    domains = {endpoint['trust_domain'] for endpoint in p['endpoints'].values()}
    roots = {domain: root(domain, not_before, not_after) for domain in sorted(domains)}
    pins={}
    for d,(k,c) in roots.items():
        write_private(state/'ca-private'/f'{d}.key',pem(k)); write(out/'ca'/f'{d}.crt',c.public_bytes(s.Encoding.PEM)); pins[d]=fingerprint(c)
    for id,v in p['endpoints'].items():
        csr=x509.load_pem_x509_csr((csrdir/f'{id}.csr').read_bytes()); k,ca=roots[v['trust_domain']]; c=leaf(v,csr,k,ca); write(out/'issued'/f'{id}.crt',c.public_bytes(s.Encoding.PEM))
    check_issued(p,csrdir,out,pins); write(state/'ca-pins.json',json.dumps(pins,indent=2).encode()); print('COMPLETE CSR SET AND ISSUED BUNDLE VERIFIED')
if __name__=='__main__':
    os.umask(0o077); a=argparse.ArgumentParser(); a.add_argument('state',type=Path); sign(a.parse_args().state)

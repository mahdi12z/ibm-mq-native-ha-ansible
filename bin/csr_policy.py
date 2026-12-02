#!/usr/bin/env python3
"""Validate complete public CSR set before offline CA signing. No keys generated or exported."""
import sys, argparse, json, hashlib, importlib.util
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
from security_plan import plan
from pki_policy import validate_bundle,spki

def check_csr(c,policy):
    if not c.is_signature_valid: raise ValueError('CSR signature invalid')
    if not isinstance(c.public_key(),rsa.RSAPublicKey) or c.public_key().key_size<3072: raise ValueError('CSR key must be RSA >=3072')
    if c.signature_hash_algorithm.name not in ('sha256','sha384','sha512'): raise ValueError('CSR weak signature')
    if c.subject.get_attributes_for_oid(NameOID.COMMON_NAME)!=[x509.NameAttribute(NameOID.COMMON_NAME,policy['cn'])]: raise ValueError('CSR CN mismatch')
    # Signing profile supplies extensions, never copy extensions blindly. If SAN requested it must match.
    try: san=c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound: san=None
    if san is not None:
        dns=san.get_values_for_type(x509.DNSName); ips=san.get_values_for_type(x509.IPAddress)
        if sorted(dns)!=sorted(policy['dns']) or sorted(map(str,ips))!=sorted(policy['ips']) or len(san)!=len(dns)+len(ips): raise ValueError('CSR SAN mismatch')
    try:
        if c.extensions.get_extension_for_class(x509.BasicConstraints).value.ca: raise ValueError('CA request forbidden')
    except x509.ExtensionNotFound: pass
    return hashlib.sha256(c.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()

def check_set(p,folder):
    folder=Path(folder); expected={k+'.csr' for k in p['endpoints']}
    if not folder.is_dir() or {f.name for f in folder.iterdir()}!=expected: raise ValueError('CSR set missing or unexpected entries')
    result={}
    for k,v in sorted(p['endpoints'].items()):
        f=folder/(k+'.csr')
        if f.is_symlink() or not f.is_file() or f.stat().st_size>65536: raise ValueError('Unsafe CSR file')
        result[k]=check_csr(x509.load_pem_x509_csr(f.read_bytes()),v)
    if len(set(result.values()))!=len(result): raise ValueError('Duplicate CSR public key')
    return result

def check_issued(p,csrdir,bundle,pins):
    keys=check_set(p,csrdir); report=validate_bundle(p,bundle); domains={v['trust_domain'] for v in p['endpoints'].values()}
    if set(pins)!=domains: raise ValueError('Explicit approved CA fingerprints required for every trust domain')
    for k,v in p['endpoints'].items():
        if report[k]['trust_anchor_sha256']!=pins[v['trust_domain']]: raise ValueError('Unapproved CA fingerprint')
        c=x509.load_pem_x509_certificate((Path(bundle)/'issued'/f'{k}.crt').read_bytes())
        if spki(c)!=keys[k]: raise ValueError('Issued certificate does not match CSR')
    return report
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('csrdir',type=Path); ap.add_argument('--bundle',type=Path); ap.add_argument('--pins',type=Path); ap.add_argument('--inventory',type=Path,required=True); ap.add_argument('--security',type=Path,required=True); a=ap.parse_args()
    try:
        p=plan(a.inventory,a.security)
        if bool(a.bundle)!=bool(a.pins): raise ValueError('Bundle and independently approved CA pins must be supplied together')
        result=check_issued(p,a.csrdir,a.bundle,json.loads(a.pins.read_text())) if a.bundle else check_set(p,a.csrdir)
        print(json.dumps(result,indent=2,sort_keys=True))
    except (ValueError,TypeError,KeyError,OSError,x509.ExtensionNotFound) as e: sys.exit('STOP: '+str(e))

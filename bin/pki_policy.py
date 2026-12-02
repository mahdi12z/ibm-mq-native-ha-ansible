#!/usr/bin/env python3
"""Validate direct-root signed leaf bundles. Public files only; no signing or key export."""
import argparse, hashlib, json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
from security_plan import plan
CERTIFICATE_VALIDITY_YEARS = 10


def validity_deadline(issued_from):
    year = issued_from.year + CERTIFICATE_VALIDITY_YEARS
    if issued_from.month == 2 and issued_from.day == 29:
        return issued_from.replace(year=year, day=28)
    return issued_from.replace(year=year)


EKU={'serverAuth':ExtendedKeyUsageOID.SERVER_AUTH,'clientAuth':ExtendedKeyUsageOID.CLIENT_AUTH}
def require(ok,msg):
    if not ok: raise ValueError(msg)
def read(path):
    return x509.load_pem_x509_certificate(Path(path).read_bytes())
def fingerprint(c):
    return hashlib.sha256(c.public_bytes(serialization.Encoding.DER)).hexdigest()
def spki(c):
    return hashlib.sha256(c.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
def valid_dates(c,now,minimum=30):
    require(c.not_valid_before_utc<=now and c.not_valid_after_utc>=now+timedelta(days=minimum),'Certificate not currently valid or expires too soon')
    require(c.not_valid_after_utc <= validity_deadline(c.not_valid_before_utc),
            'Certificate validity exceeds ten calendar years')
def rsa_strength(c):
    key=c.public_key(); require(isinstance(key,rsa.RSAPublicKey) and key.key_size>=3072,'Expected RSA >=3072 bits')
def check_ca(c,now):
    valid_dates(c,now); rsa_strength(c)
    require(c.subject==c.issuer,'Stage05A expects direct self-signed trust anchor')
    c.verify_directly_issued_by(c)
    bc=c.extensions.get_extension_for_class(x509.BasicConstraints).value
    ku=c.extensions.get_extension_for_class(x509.KeyUsage).value
    require(bc.ca and ku.key_cert_sign and ku.crl_sign,'Invalid CA basic constraints or key usage')
def check_leaf(c,ca,policy,now):
    check_ca(ca,now); valid_dates(c,now); rsa_strength(c)
    c.verify_directly_issued_by(ca)
    require(c.not_valid_after_utc<=ca.not_valid_after_utc,'Leaf outlives CA')
    require(c.not_valid_before_utc >= ca.not_valid_before_utc,'Leaf starts before CA validity')
    require(c.subject.get_attributes_for_oid(NameOID.COMMON_NAME)==[x509.NameAttribute(NameOID.COMMON_NAME,policy['cn'])],'Leaf CN mismatch')
    require(not c.extensions.get_extension_for_class(x509.BasicConstraints).value.ca,'Leaf is a CA')
    ku=c.extensions.get_extension_for_class(x509.KeyUsage).value
    require(ku.digital_signature and ku.key_encipherment and not ku.key_cert_sign and not ku.crl_sign,'Invalid leaf key usage')
    try: san=c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound: san=[]
    dns=san.get_values_for_type(x509.DNSName) if san else []; ips=san.get_values_for_type(x509.IPAddress) if san else []
    require(sorted(dns)==sorted(policy['dns']) and sorted(map(str,ips))==sorted(policy['ips']) and len(san)==len(dns)+len(ips),'Unexpected SAN set')
    require(set(c.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value)=={EKU[e] for e in policy['eku']},'Wrong certificate EKU')
    require(spki(c)!=spki(ca),'Leaf reuses CA key')
    require(c.signature_hash_algorithm.name in {'sha256','sha384','sha512'},'Unsupported signature hash')
def validate_bundle(p,bundle):
    now=datetime.now(timezone.utc); bundle=Path(bundle); keys=set(); ca_keys={}; result={}
    for id,policy in sorted(p['endpoints'].items()):
        ca=read(bundle/'ca'/f"{policy['trust_domain']}.crt"); c=read(bundle/'issued'/f'{id}.crt')
        check_leaf(c,ca,policy,now)
        trust=policy['trust_domain']; digest=spki(ca)
        require(trust not in ca_keys or ca_keys[trust]==digest,'CA changed within trust domain'); ca_keys[trust]=digest
        key=spki(c); require(key not in keys,'Endpoint public key reused'); keys.add(key)
        result[id]={'certificate_sha256':fingerprint(c),'trust_anchor_sha256':fingerprint(ca),'expires_utc':c.not_valid_after_utc.isoformat()}
    require(len(set(ca_keys.values()))==len(ca_keys),'CA key reused across trust domains')
    require(not keys.intersection(ca_keys.values()),'Endpoint uses a trust anchor key')
    return result
if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('bundle',type=Path); parser.add_argument('--inventory',type=Path,required=True); parser.add_argument('--security',type=Path,required=True); a=parser.parse_args()
    try: print(json.dumps(validate_bundle(plan(a.inventory,a.security),a.bundle),indent=2,sort_keys=True))
    except (ValueError,OSError,x509.ExtensionNotFound) as e: raise SystemExit('STOP: '+str(e))

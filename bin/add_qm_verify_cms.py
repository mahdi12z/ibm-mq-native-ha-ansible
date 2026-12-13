#!/usr/bin/env python3
"""Read only public certificates from the local CMS store; never export private keys."""
import hashlib
import json
import re
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

def fingerprint(path):
    pem = Path(path).read_text(encoding="ascii")
    if pem.count("-----BEGIN CERTIFICATE-----") != 1 or pem.count("-----END CERTIFICATE-----") != 1:
        raise ValueError("Expected exactly one public certificate")
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem.strip())).hexdigest()

def verify(binary, directory, expected, application=False):
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Unexpected CMS directory")
    for suffix in ("kdb", "sth"):
        path = directory/("keystore."+suffix)
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing or unsafe CMS file")
    with tempfile.TemporaryDirectory(prefix="mq-public-cert-") as work:
        labels = (("site-ca","site-ca"),("client-ca","client-ca"),("qm-application","qm-application")) if application else (("site-ca","ca_der"),("qm-replication","leaf_der"))
        for label, key in labels:
            pin = expected[key]
            if not isinstance(pin, str) or not re.fullmatch(r"[a-f0-9]{64}", pin):
                raise ValueError("Invalid expected certificate fingerprint")
            output = Path(work)/(label+".crt")
            subprocess.run([binary, "-cert", "-extract", "-db", str(directory/"keystore.kdb"),
                            "-stashed", "-label", label, "-target", str(output), "-format", "ascii"],
                           check=True, capture_output=True, timeout=30)
            if fingerprint(output) != pin:
                raise ValueError("CMS certificate mismatch: "+label)

if __name__ == "__main__":
    try:
        verify(sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), len(sys.argv)==5 and sys.argv[4]=='--application')
        print("CMS PUBLIC CERTIFICATE PINS VERIFIED")
    except Exception as exc:
        sys.exit("STOP: "+str(exc))

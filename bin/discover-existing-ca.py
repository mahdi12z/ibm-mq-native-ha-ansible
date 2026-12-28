#!/usr/bin/env python3
"""Locate independently pinned existing CA files without generating keys."""
import argparse
import json
import os
from pathlib import Path
import runpy
import stat
import sys

import yaml
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from pki_policy import fingerprint


def discover(roots, pins, checker):
    roles = checker["ROLES"]
    if not isinstance(pins, dict) or set(pins) != set(roles):
        raise ValueError("Expected exactly four independently approved role pins")
    import re
    if not all(isinstance(p, str) and re.fullmatch("[0-9a-f]{64}", p)
               for p in pins.values()) or len(set(pins.values())) != len(roles):
        raise ValueError("Pins must be distinct lowercase SHA256 values")
    certs = {pin: [] for pin in pins.values()}
    keys = {}
    visited = set()
    for root in roots:
        if not root.is_absolute() or root.resolve() != root or not root.is_dir():
            raise ValueError("Search roots must be existing canonical absolute directories")
        def fail(error):
            raise error
        for directory, dirs, files in os.walk(root, followlinks=False, onerror=fail):
            dirs[:] = [d for d in dirs if not (Path(directory) / d).is_symlink()]
            for name in files:
                path = Path(directory) / name
                if path in visited or path.is_symlink() or path.suffix.lower() not in {
                    ".crt", ".cer", ".pem", ".key"
                }:
                    continue
                visited.add(path)
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as f:
                    st = os.fstat(f.fileno())
                    if not stat.S_ISREG(st.st_mode) or st.st_size > 1048576:
                        continue
                    data = f.read(1048577)
                if len(data) > 1048576:
                    continue
                try:
                    cert = x509.load_pem_x509_certificate(data)
                    pin = fingerprint(cert)
                    if pin in certs:
                        certs[pin].append(path)
                    continue
                except ValueError:
                    pass
                # Never use an unprotected, foreign-owned or linked key.
                if st.st_uid != os.geteuid() or st.st_mode & 0o077 or st.st_nlink != 1:
                    continue
                try:
                    key = serialization.load_pem_private_key(data, password=None)
                    digest = checker["public_digest"](key.public_key())
                    keys.setdefault(digest, []).append(path)
                except (ValueError, TypeError):
                    continue
    result = {}
    from pki_policy import read, spki
    for role in roles:
        paths = certs[pins[role]]
        if len(paths) != 1:
            raise ValueError("Missing or ambiguous pinned certificate: " + role)
        matches = keys.get(spki(read(paths[0])), [])
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous protected matching key: " + role)
        result[role] = {"certificate": str(paths[0]), "private_key": str(matches[0]),
                        "sha256": pins[role]}
    checker["validate"](result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--search-dir", action="append", type=Path, required=True)
    p.add_argument("--approved-pins", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if not a.output.is_absolute() or a.output.parent.resolve() != a.output.parent:
        p.error("Output must be canonical and absolute")
    parent = a.output.parent.stat()
    if parent.st_uid != os.geteuid() or parent.st_mode & 0o077:
        p.error("Output parent must be private and owned by the operator")
    checker = runpy.run_path(str(Path(__file__).with_name("check-existing-ca.py")))
    result = discover(a.search_dir, json.loads(a.approved_pins.read_text()), checker)
    fd = os.open(a.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        yaml.safe_dump(result, f, sort_keys=False)
        f.flush()
        os.fsync(f.fileno())
    print("EXISTING CA CONFIG: PASS")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError, yaml.YAMLError):
        sys.exit("STOP: CA discovery failed; check roots, pins, permissions and ambiguity")

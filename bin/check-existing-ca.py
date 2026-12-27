#!/usr/bin/env python3
"""Read-only preflight for reuse of existing, independently pinned CA keys."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat

import yaml
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from pki_policy import check_ca, fingerprint, read, spki

ROLES = ("replication", "application_server", "application_client", "remote_admin")


def protected_key(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("key path must be absolute and free of symlinks")
    # Inspect and read the same descriptor to avoid replacing the final file
    # between the permission check and the read.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError("key must be a private regular file owned by the operator")
        return serialization.load_pem_private_key(stream.read(), password=None)


def public_digest(key):
    import hashlib
    der = key.public_bytes(serialization.Encoding.DER,
                           serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()


def validate(config):
    if not isinstance(config, dict) or set(config) != set(ROLES):
        raise ValueError("expected exactly the four trust roles")
    seen = set()
    result = {}
    for role in ROLES:
        entry = config[role]
        if not isinstance(entry, dict) or set(entry) != {"certificate", "private_key", "sha256"}:
            raise ValueError("invalid role fields: " + role)
        pin = entry["sha256"]
        if not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin):
            raise ValueError("invalid approved pin: " + role)
        if not isinstance(entry["certificate"], str) or not Path(entry["certificate"]).is_absolute():
            raise ValueError("certificate path must be absolute: " + role)
        cert = read(entry["certificate"])
        check_ca(cert, datetime.now(timezone.utc))
        if fingerprint(cert) != pin:
            raise ValueError("certificate pin mismatch: " + role)
        key = protected_key(entry["private_key"])
        digest = spki(cert)
        if public_digest(key.public_key()) != digest:
            raise ValueError("key mismatch: " + role)
        if digest in seen:
            raise ValueError("CA key reused across trust roles: " + role)
        seen.add(digest)
        result[role] = {"sha256": pin, "status": "MATCH"}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = validate(yaml.safe_load(args.config.read_text()))
    except (ValueError, OSError, TypeError, x509.ExtensionNotFound, yaml.YAMLError) as error:
        raise SystemExit("STOP: " + str(error)) from None
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

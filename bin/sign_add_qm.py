#!/usr/bin/env python3
"""Sign Add-QM replication CSRs using an existing approved CA. Never creates a CA."""

import argparse
import ctypes
import stat
import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

from pki_policy import (
    check_ca, check_leaf, fingerprint, spki, validity_deadline
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def secure_file(path, private=False):
    path = Path(path)
    require(not path.is_symlink() and path.is_file(),
            f"Unsafe or missing file: {path}")
    st = path.stat()
    require(st.st_uid == os.getuid() and st.st_nlink == 1, f"Wrong file owner or hardlink: {path}")
    require((st.st_mode & 0o077) == 0,
            f"File permissions must be 0600: {path}")
    if private:
        require((st.st_mode & 0o777) == 0o600,
                "CA private key must have mode 0600")
    return path


def fsync_directory(path):
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    fd = os.open(path, flags | getattr(os, "O_NOFOLLOW", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish_noreplace(staging, output):
    staging = Path(staging)
    output = Path(output)

    require(
        staging.parent == output.parent,
        "Atomic publication must use the same parent directory"
    )

    libc = ctypes.CDLL(None, use_errno=True)
    try:
        renameat2 = libc.renameat2
    except AttributeError as exc:
        raise OSError(
            "renameat2 is unavailable; refusing unsafe publication"
        ) from exc

    renameat2.argtypes = [
        ctypes.c_int, ctypes.c_char_p,
        ctypes.c_int, ctypes.c_char_p,
        ctypes.c_uint
    ]
    renameat2.restype = ctypes.c_int

    # Linux AT_FDCWD=-100, RENAME_NOREPLACE=1.
    result = renameat2(
        -100, os.fsencode(staging),
        -100, os.fsencode(output),
        1
    )

    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(output))


def write_new(path, data):
    fd = os.open(
        path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        0o600
    )
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def load_ca(cert_path, key_path, expected_pin):
    cert_path = secure_file(cert_path)
    key_path = secure_file(key_path, private=True)

    ca = x509.load_pem_x509_certificate(cert_path.read_bytes())
    key = serialization.load_pem_private_key(
        key_path.read_bytes(), password=None
    )

    now = datetime.now(timezone.utc)
    check_ca(ca, now)

    require(
        fingerprint(ca) == expected_pin,
        "Existing CA fingerprint does not match approved CA pin"
    )

    require(
        isinstance(key, rsa.RSAPrivateKey)
        and key.key_size >= 3072,
        "CA private key must be RSA >=3072 bits"
    )

    cert_public = ca.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo
    )
    key_public = key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo
    )

    require(
        hashlib.sha256(cert_public).digest()
        == hashlib.sha256(key_public).digest(),
        "CA certificate and private key do not match"
    )

    return ca, key


def issue_leaf(csr, ca, ca_key, dns_name, serials):
    require(csr.is_signature_valid, "Invalid CSR signature")

    cn_values = csr.subject.get_attributes_for_oid(
        NameOID.COMMON_NAME
    )
    require(
        len(cn_values) == 1 and cn_values[0].value == dns_name,
        "CSR CN does not match inventory replication address"
    )

    public_key = csr.public_key()
    require(
        isinstance(public_key, rsa.RSAPublicKey)
        and public_key.key_size >= 3072,
        "CSR public key must be RSA >=3072 bits"
    )

    require(spki(csr) != spki(ca), "CSR reuses CA public key")

    not_before = max(
        datetime.now(timezone.utc).replace(microsecond=0)
        - timedelta(minutes=5),
        ca.not_valid_before_utc
    )
    not_after = min(
        validity_deadline(not_before),
        ca.not_valid_after_utc
    )

    require(
        not_after >= not_before + timedelta(days=30),
        "CA has insufficient remaining validity"
    )

    serial = x509.random_serial_number()
    require(serial not in serials, "Duplicate certificate serial")
    serials.add(serial)

    cert = (
        x509.CertificateBuilder()
        .subject_name(csr.subject)
        .issuer_name(ca.subject)
        .public_key(public_key)
        .serial_number(serial)
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None), True
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False
            ), True
        )
        .add_extension(
            x509.ExtendedKeyUsage([
                ExtendedKeyUsageOID.SERVER_AUTH,
                ExtendedKeyUsageOID.CLIENT_AUTH
            ]), False
        )
        .add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName(dns_name)
            ]), False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(
                ca_key.public_key()
            ), False
        )
        .sign(ca_key, hashes.SHA256())
    )

    check_leaf(
        cert, ca,
        {
            "cn": dns_name,
            "dns": [dns_name],
            "ips": [],
            "eku": ["serverAuth", "clientAuth"]
        },
        datetime.now(timezone.utc)
    )

    require(
        spki(cert) == spki(csr),
        "Issued certificate public key mismatch"
    )

    return cert


def _sign_unlocked(state, ca_cert, ca_key):
    state = Path(state)

    require(
        state.is_absolute()
        and not state.is_symlink()
        and state.is_dir(),
        "Unsafe state directory"
    )
    require(
        state.stat().st_uid == os.getuid()
        and state.stat().st_mode & 0o077 == 0,
        "State directory must be owned by controller user and mode 0700"
    )

    plan_path = secure_file(state / "add-plan.json")
    plan = json.loads(plan_path.read_text())

    require(
        isinstance(plan.get("nodes"), dict)
        and len(plan["nodes"]) >= 1,
        "Invalid node inventory in immutable plan"
    )

    ca, key = load_ca(
        ca_cert, ca_key, plan["ca_sha256"]
    )

    csr_dir = state / "csr"
    require(
        csr_dir.is_dir()
        and not csr_dir.is_symlink()
        and csr_dir.stat().st_uid == os.getuid()
        and csr_dir.stat().st_mode & 0o077 == 0,
        "Unsafe CSR directory"
    )

    output = state / "signed"
    require(
        not output.exists() and not output.is_symlink(),
        "Signed directory already exists; refusing overwrite"
    )

    serials = set()
    public_keys = set()
    issued = {}

    staging = Path(tempfile.mkdtemp(
        prefix=".sign-add-qm-",
        dir=state
    ))
    os.chmod(staging, 0o700)

    try:
        ca_bytes = ca.public_bytes(serialization.Encoding.PEM)
        write_new(staging / "replication-ca.crt", ca_bytes)

        for node, host in sorted(plan["nodes"].items()):
            require(
                re.fullmatch(r"[A-Za-z0-9_.-]{1,253}", node)
                is not None,
                "Invalid inventory node identifier"
            )

            dns = host["replication_address"]
            require(
                isinstance(dns, str)
                and len(dns) <= 253
                and all(
                    re.fullmatch(
                        r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",
                        part
                    )
                    for part in dns.rstrip(".").split(".")
                ),
                f"Invalid replication DNS for node {node}"
            )

            csr_path = secure_file(csr_dir / f"{node}.csr")
            csr = x509.load_pem_x509_csr(csr_path.read_bytes())

            cert = issue_leaf(csr, ca, key, dns, serials)

            digest = spki(cert)
            require(
                digest not in public_keys,
                "Node public key reused across certificates"
            )
            public_keys.add(digest)

            filename = staging / f"{node}.crt"
            pem = cert.public_bytes(serialization.Encoding.PEM)
            write_new(filename, pem)

            issued[node] = {
                "serial": format(cert.serial_number, "x"),
                "certificate_sha256": fingerprint(cert),
                "csr_sha256": hashlib.sha256(
                    csr_path.read_bytes()
                ).hexdigest()
            }

        manifest = {
            "queue_manager": plan["qm"]["name"],
            "ca_sha256": fingerprint(ca),
            "nodes": issued
        }

        write_new(
            staging / "manifest.json",
            json.dumps(
                manifest, indent=2, sort_keys=True
            ).encode()
        )

        # Persist staging directory entries before atomic publication.
        fsync_directory(staging)

        # Atomic publication: never replace an existing signed directory.
        publish_noreplace(staging, output)

        # Persist the rename in the parent state directory.
        fsync_directory(state)

        print(json.dumps(manifest, indent=2, sort_keys=True))
        print("SIGNING COMPLETE")

    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise



def sign(state, ca_cert, ca_key):
    state = Path(state)
    require(
        state.is_absolute()
        and state.is_dir()
        and not state.is_symlink()
        and state.stat().st_uid == os.getuid()
        and state.stat().st_mode & 0o077 == 0,
        "Unsafe signing state directory"
    )

    lock_path = state / ".sign-add-qm.lock"
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(lock_path, flags, 0o600)

    try:
        info = os.fstat(fd)
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o600
            and info.st_nlink == 1,
            "Unsafe signing lock file"
        )
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Another signing process owns this state") from exc

        return _sign_unlocked(state, ca_cert, ca_key)
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--ca-cert", type=Path, required=True)
    parser.add_argument("--ca-key", type=Path, required=True)
    args = parser.parse_args()

    sign(args.state, args.ca_cert, args.ca_key)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception as exc:
        raise SystemExit("STOP: " + str(exc))

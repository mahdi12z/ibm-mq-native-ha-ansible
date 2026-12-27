#!/usr/bin/env python3
"""Issue approved application-server or remote-admin leaves from existing CAs."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat

import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

from pki_policy import check_ca, check_leaf, fingerprint, read, spki, validity_deadline

spec = importlib.util.spec_from_file_location("existing_ca", Path(__file__).with_name("check-existing-ca.py"))
existing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(existing)


def require(value, message):
    if not value:
        raise ValueError(message)


def private_path(path, directory=False):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path, "Unsafe state path")
    st = path.stat()
    require(st.st_uid == os.geteuid() and not st.st_mode & 0o077,
            "Private state must be owned by operator with no group/world access")
    require(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode),
            "Unexpected state file type")
    return path


def public_input(path):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path, "Unsafe public input path")
    st = path.stat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid == os.geteuid() and not st.st_mode & 0o022,
            "Unsafe public input permissions")
    return path


def validate_csr(csr, policy):
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, policy["cn"])])
    require(csr.is_signature_valid and csr.subject == subject, "CSR identity mismatch")
    pub = csr.public_key()
    require(isinstance(pub, rsa.RSAPublicKey) and pub.key_size >= 3072,
            "CSR requires RSA >=3072")
    return subject


def issue(csr, ca, key, policy):
    now = datetime.now(timezone.utc)
    check_ca(ca, now)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, policy["cn"])])
    require(csr.is_signature_valid and csr.subject == subject, "CSR identity mismatch")
    pub = csr.public_key()
    require(isinstance(pub, rsa.RSAPublicKey) and pub.key_size >= 3072,
            "CSR requires RSA >=3072")
    require(spki(csr) != spki(ca), "CSR reuses CA key")
    start = max(now.replace(microsecond=0) - timedelta(minutes=5), ca.not_valid_before_utc)
    end = min(validity_deadline(start), ca.not_valid_after_utc)
    require(end >= now + timedelta(days=30), "CA expires too soon")
    server = policy["eku"] == ["serverAuth"]
    eku = ExtendedKeyUsageOID.SERVER_AUTH if server else ExtendedKeyUsageOID.CLIENT_AUTH
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(ca.subject)
        .public_key(pub).serial_number(x509.random_serial_number())
        .not_valid_before(start).not_valid_after(end)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
            key_encipherment=True, data_encipherment=False, key_agreement=False,
            key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False), True)
        .add_extension(x509.ExtendedKeyUsage([eku]), False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), False))
    if policy["dns"]:
        builder = builder.add_extension(x509.SubjectAlternativeName(
            [x509.DNSName(d) for d in policy["dns"]]), False)
    cert = builder.sign(key, hashes.SHA256())
    check_leaf(cert, ca, policy, now)
    require(spki(cert) == spki(csr), "Issued key mismatch")
    return cert


def write_new(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    from add_qm_app import client_dns
    from remote_identity import configured
    p = argparse.ArgumentParser()
    p.add_argument("--state", required=True, type=Path, help="Original Add-QM state directory")
    p.add_argument("--ca-config", required=True, type=Path)
    p.add_argument("--approval", required=True, type=Path)
    p.add_argument("--authorize-issue", action="store_true")
    a = p.parse_args()
    require(a.authorize_issue, "Explicit issuance authorization required")
    root = private_path(a.state, True)
    approval = yaml.safe_load(private_path(a.approval).read_text())
    require(isinstance(approval, dict) and set(approval) ==
            {"queue_manager", "role", "ca_sha256", "csr_sha256"}, "Invalid approval")
    role = approval["role"]
    require(role in {"application_server", "remote_admin"}, "Unsupported role")
    cfg = yaml.safe_load(private_path(a.ca_config).read_text())
    existing.validate(cfg)
    item = cfg[role]
    require(item["sha256"] == approval["ca_sha256"], "Approved CA pin mismatch")
    ca = read(item["certificate"])
    key = existing.protected_key(item["private_key"])
    app = json.loads(private_path(root / "application/app-plan.json").read_text())
    body = {k:v for k,v in app.items() if k != "fingerprint"}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    require(digest == app["fingerprint"], "Application plan fingerprint mismatch")
    base = json.loads(private_path(root / "add-plan.json").read_text())
    require(app["base"] == base and base["qm"]["name"] == approval["queue_manager"]
            and Path(base["state_dir"]) == root, "Add-QM state mismatch")
    nodes = base["nodes"]
    require(len(nodes) == 3 and set(approval["csr_sha256"]) == set(nodes), "Node approval mismatch")
    dns = client_dns(base, app["config"])
    if role == "application_server":
        require(app["config"]["server_ca_sha256"] == item["sha256"], "Application CA mismatch")
    else:
        require(item["sha256"] not in {base["ca_sha256"], app["config"]["server_ca_sha256"],
            app["config"]["client_ca_sha256"]}, "Remote CA must be separate")
    identities = configured(nodes, base)
    jobs = []
    keys = {spki(ca)}
    # Do not reuse already issued replication or application endpoint keys.
    prior = [root / "signed" / (node + ".crt") for node in nodes]
    if role == "remote_admin":
        prior += list((root / "application/signed").glob("*.crt"))
    for path in prior:
        cert = read(private_path(path))
        keys.add(spki(cert))
    for node in sorted(nodes):
        require(re.fullmatch(r"[A-Za-z0-9_.-]{1,253}", node) and node not in {".", ".."},
                "Invalid node")
        if role == "application_server":
            src = root / "application/csr" / ("server-" + node + ".csr")
            dst = root / "application/signed" / ("server-" + node + ".crt")
            policy = {"cn": dns[node], "dns": [dns[node]], "ips": [], "eku": ["serverAuth"]}
        else:
            src = root / "web/csr" / (node + ".csr")
            dst = root / "web/bundle/issued" / (node + ".crt")
            policy = {"cn": identities[node], "dns": [], "ips": [], "eku": ["clientAuth"]}
        raw = public_input(src).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == approval["csr_sha256"][node],
                "CSR approval mismatch")
        csr = x509.load_pem_x509_csr(raw)
        validate_csr(csr, policy)
        require(spki(csr) not in keys, "Duplicate endpoint key")
        keys.add(spki(csr))
        private_path(dst.parent, True)
        jobs.append((csr, dst, policy))
    # Validate every CSR before publishing any certificate.
    issued = []
    for csr, dst, policy in jobs:
        if dst.exists() or dst.is_symlink():
            cert = read(private_path(dst))
            check_leaf(cert, ca, policy, datetime.now(timezone.utc))
            require(cert.subject == csr.subject and spki(cert) == spki(csr), "Existing certificate differs")
        else:
            cert = issue(csr, ca, key, policy)
        issued.append((dst, cert.public_bytes(serialization.Encoding.PEM)))
    for dst, pem in issued:
        if not dst.exists():
            write_new(dst, pem)
    print("PUBLIC LEAVES READY:", role, len(issued))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception as exc:
        raise SystemExit("STOP: endpoint issuance failed (" + type(exc).__name__ + ")") from None

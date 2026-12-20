#!/usr/bin/env python3
"""Validate public remote-admin PKI before importing node-local JKS identities."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509
from add_qm_plan import load, plan, require
from add_qm_app import private_dir, public_file
from add_qm_web import web_plan
from pki_policy import check_ca, check_leaf, fingerprint, read, spki


def validate_public_bundle(p, directory, now=None):
    now = now or datetime.now(timezone.utc)
    directory = Path(directory)
    private_dir(directory)
    cfg = p["config"]
    base = p["base"]
    root = Path(base["state_dir"])
    app = root / "application" / "signed"
    repl = root / "signed"
    ca = read(public_file(directory / "remote-ca.crt"))
    server = read(public_file(app / "server-ca.crt"))
    client = read(public_file(app / "client-ca.crt"))
    replication = read(public_file(repl / "replication-ca.crt"))
    keys = set()
    for cert, expected in ((ca, cfg["remote_ca_sha256"]),
                           (server, cfg["server_ca_sha256"]),
                           (client, cfg["client_ca_sha256"]),
                           (replication, base["ca_sha256"])):
        check_ca(cert, now)
        require(fingerprint(cert) == expected, "CA pin mismatch")
        require(spki(cert) not in keys, "CA key reuse")
        keys.add(spki(cert))
    require(ca.subject == x509.Name([x509.NameAttribute(
        x509.oid.NameOID.COMMON_NAME, cfg["issuer_cn"])]), "Remote CA subject mismatch")
    for node in sorted(base["nodes"]):
        for path in (repl / (node + ".crt"), app / ("server-" + node + ".crt")):
            cert = read(public_file(path))
            require(spki(cert) not in keys, "Existing endpoint key reuse")
            keys.add(spki(cert))
            if path.parent == app:
                require(fingerprint(cert) == cfg["node_server_sha256"][node],
                        "Application server pin mismatch")
    result = {}
    for index, node in enumerate(sorted(base["nodes"]), 1):
        cn = f"mqrweb{index}"
        leaf = read(public_file(directory / (node + ".crt")))
        csr = x509.load_pem_x509_csr(public_file(directory / (node + ".csr")).read_bytes())
        subject = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, cn)])
        require(csr.is_signature_valid and csr.subject == subject and leaf.subject == subject,
                "Remote identity subject or CSR signature mismatch")
        check_leaf(leaf, ca, {"cn": cn, "dns": [], "ips": [], "eku": ["clientAuth"]}, now)
        require(spki(csr) == spki(leaf), "CSR and certificate key mismatch")
        require(spki(leaf) not in keys, "Remote identity key reuse")
        require(fingerprint(leaf) == cfg["node_client_sha256"][node], "Remote leaf pin mismatch")
        keys.add(spki(leaf))
        result[node] = {"certificate_sha256": fingerprint(leaf), "public_key_sha256": spki(leaf)}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inventory", "add", "web", "bundle"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    base = plan(load(args.inventory / "hosts.yml"),
                load(args.inventory / "group_vars/all/site.yml"), load(args.add))
    p = web_plan(base, load(args.web))
    print(json.dumps(validate_public_bundle(p, args.bundle), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("STOP: remote PKI validation failed (" + type(exc).__name__ + ")")

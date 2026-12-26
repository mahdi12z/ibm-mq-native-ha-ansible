#!/usr/bin/env python3
"""Validate public remote-admin PKI before importing node-local JKS identities."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509
from add_qm_plan import load, plan, require
from add_qm_app import private_dir, public_file, client_dns
from add_qm_web import web_plan, web_identities
from pki_policy import check_ca, check_leaf, fingerprint, read, spki


def validate_remote_identity(csr_data, leaf_data, ca, cn, expected_pin, now=None):
    now = now or datetime.now(timezone.utc)
    csr = x509.load_pem_x509_csr(csr_data)
    leaf = x509.load_pem_x509_certificate(leaf_data)
    subject = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, cn)])
    require(csr.is_signature_valid and csr.subject == subject and leaf.subject == subject,
            "Remote identity subject or CSR signature mismatch")
    check_leaf(leaf, ca, {"cn": cn, "dns": [], "ips": [], "eku": ["clientAuth"]}, now)
    require(spki(csr) == spki(leaf), "CSR and certificate key mismatch")
    require(fingerprint(leaf) == expected_pin, "Remote leaf pin mismatch")
    return {"certificate_sha256": fingerprint(leaf), "public_key_sha256": spki(leaf)}


def remote_bundle_paths(p, directory, node):
    qm = p["base"]["qm"]["name"]
    return {
        "remote_ca": Path(directory) / "ca" / f"remote-admin-{qm}.crt",
        "server_ca": Path(directory) / "ca" / f"application-server-{qm}.crt",
        "leaf": Path(directory) / "issued" / f"{node}.crt",
        "csr": Path(p["state_dir"]) / "csr" / f"{node}.csr",
    }


def validate_public_bundle(p, directory, now=None):
    now = now or datetime.now(timezone.utc)
    directory = Path(directory)
    private_dir(directory)
    cfg = p["config"]
    base = p["base"]
    root = Path(base["state_dir"])
    app = root / "application" / "signed"
    repl = root / "signed"
    ca = read(public_file(remote_bundle_paths(p, directory, next(iter(base["nodes"])))["remote_ca"]))
    server = read(public_file(app / "server-ca.crt"))
    client = read(public_file(app / "client-ca.crt"))
    replication = read(public_file(repl / "replication-ca.crt"))
    supplied_server_ca = read(public_file(remote_bundle_paths(p, directory, next(iter(base["nodes"])))["server_ca"]))
    keys = set()
    for cert, expected in ((ca, cfg["remote_ca_sha256"]),
                           (server, cfg["server_ca_sha256"]),
                           (client, cfg["client_ca_sha256"]),
                           (replication, base["ca_sha256"])):
        check_ca(cert, now)
        require(fingerprint(cert) == expected, "CA pin mismatch")
        require(spki(cert) not in keys, "CA key reuse")
        keys.add(spki(cert))
    check_ca(supplied_server_ca, now)
    require(fingerprint(supplied_server_ca) == cfg["server_ca_sha256"]
            and fingerprint(supplied_server_ca) == fingerprint(server),
            "Supplied remote truststore CA differs from the approved application server CA")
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
                if "client_endpoints" in cfg:
                    dns = client_dns(base, cfg)[node]
                    check_leaf(cert, server, {"cn":dns,"dns":[dns],"ips":[],"eku":["serverAuth"]}, now)
    result = {}
    for node, cn in web_identities(p).items():
        identity = validate_remote_identity(
            public_file(remote_bundle_paths(p, directory, node)["csr"]).read_bytes(),
            public_file(remote_bundle_paths(p, directory, node)["leaf"]).read_bytes(),
            ca, cn, cfg["node_client_sha256"][node], now)
        require(identity["public_key_sha256"] not in keys, "Remote identity key reuse")
        keys.add(identity["public_key_sha256"])
        result[node] = identity
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path, nargs="?")
    parser.add_argument("add", type=Path, nargs="?")
    parser.add_argument("web", type=Path, nargs="?")
    parser.add_argument("legacy_bundle", type=Path, nargs="?")
    parser.add_argument("--plan-json")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--identities-only", action="store_true")
    args = parser.parse_args()
    if args.plan_json is not None:
        p = json.loads(args.plan_json)
        bundle = args.bundle
    else:
        require(args.inventory and args.add and args.web and args.legacy_bundle,
                "Use --plan-json/--bundle or the legacy four positional arguments")
        base = plan(load(args.inventory / "hosts.yml"),
                    load(args.inventory / "group_vars/all/site.yml"), load(args.add))
        p = web_plan(base, load(args.web))
        bundle = args.legacy_bundle
    if args.identities_only:
        require(args.plan_json is not None, "Explicit plan required")
        print(json.dumps(web_identities(p), sort_keys=True))
        return
    require(isinstance(p, dict) and isinstance(p.get("base"), dict)
            and isinstance(p.get("config"), dict) and isinstance(p.get("state_dir"), str)
            and isinstance(bundle, Path), "Invalid immutable Web plan or bundle path")
    print(json.dumps(validate_public_bundle(p, bundle), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("STOP: remote PKI validation failed (" + type(exc).__name__ + ")")

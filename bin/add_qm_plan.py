#!/usr/bin/env python3
"""Isolated add-QM contract; no existing state or secrets are edited."""
import argparse
import copy
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from datetime import datetime, timezone
import yaml
from check_contract import validate
from remote_identity import configured

ROOT = Path(__file__).resolve().parents[1]
def require(ok, message):
    if not ok:
        raise ValueError(message)

class UniqueLoader(yaml.SafeLoader):
    pass

def unique_mapping(loader, node):
    loader.flatten_mapping(node)
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        require(key not in result, "Duplicate YAML mapping key")
        result[key] = loader.construct_object(value_node)
    return result

UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)

def load(path):
    value = yaml.load(Path(path).read_text(), Loader=UniqueLoader)
    require(isinstance(value, dict), "Expected YAML mapping")
    return value

def plan(inv, site, request):
    validate(inv, site)
    require(set(request) == {"queue_manager", "state_dir", "min_free_mib", "monitoring_ports",
                             "discovery_port", "additional_reserved_ports", "replication_ca_sha256",
                             "authorize_add"}, "Unexpected or missing request fields")
    qm = request["queue_manager"]
    require(isinstance(qm, dict) and set(qm) == {"name", "replication_port", "listener_port",
            "log_file_pages", "log_primary", "log_secondary"}, "Invalid QM fields")
    require(isinstance(qm["name"], str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", qm["name"]),
            "Use uppercase letters, digits and underscore; first character must be a letter")
    old = site["mq_queue_managers"]
    require(qm["name"] not in [q["name"] for q in old], "QM already in base inventory; do not adopt")
    future = copy.deepcopy(site)
    future["mq_queue_managers"].append(qm)
    validate(inv, future)
    ports = request["monitoring_ports"]
    require(isinstance(ports, dict) and set(ports) == {q["name"] for q in future["mq_queue_managers"]},
            "Explicit monitoring port for every existing and new QM is required")
    extra = request["additional_reserved_ports"]
    require(isinstance(extra, list), "additional_reserved_ports must be a list")
    reserved = [inv["all"]["vars"]["ansible_port"], site["mqweb_port"], site["nginx_https_port"],
                site.get("nginx_status_port", 18080), site.get("nginx_exporter_port", 9113),
                9100, request["discovery_port"]] + extra
    allocated = reserved + list(ports.values()) + [
        q[k] for q in future["mq_queue_managers"] for k in ("replication_port", "listener_port")]
    require(all(type(p) is int and 1 <= p <= 65535 for p in allocated), "Invalid port")
    require(request["discovery_port"] >= 1024 and all(p >= 1024 for p in ports.values()),
            "Monitoring ports must be >=1024")
    require(len(allocated) == len(set(allocated)), "Port allocation collision")
    require(type(request["min_free_mib"]) is int and request["min_free_mib"] > 0, "Invalid free space threshold")
    log_mib = (qm["log_file_pages"] * 4096 * (qm["log_primary"] + qm["log_secondary"]) + 1048575)//1048576
    require(request["min_free_mib"] > log_mib, "Free-space threshold must exceed total requested log extents")
    require(isinstance(request["replication_ca_sha256"], str) and
            re.fullmatch(r"[0-9a-f]{64}", request["replication_ca_sha256"]), "Require approved CA fingerprint")
    require(type(request["authorize_add"]) is bool, "authorize_add must be boolean")
    nodes = inv["all"]["children"]["mq_nodes"]["hosts"]
    state = Path(request["state_dir"])
    require(state.is_absolute() and state.resolve() == state and state != ROOT and ROOT not in state.parents,
            "State must be an absolute non-symlink path outside checkout")
    data = {"qm": qm, "existing": old, "nodes": nodes, "version": site["mq_version"],
            "state_dir": str(state), "min_free_mib": request["min_free_mib"],
            "monitoring_ports": ports, "discovery_port": request["discovery_port"],
            "additional_reserved_ports": extra, "ca_sha256": request["replication_ca_sha256"]}
    # Do not change any legacy add-plan fingerprint. New explicit mappings are
    # part of the immutable base plan and cannot be changed on resume.
    if "remote_admin_identities" in site:
        data["remote_admin_identities"] = configured(nodes, site, occupied=[inv["all"]["vars"]["ansible_user"]])
    data["fingerprint"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return data

def verify_certificates(p):
    from cryptography import x509
    from pki_policy import read, fingerprint, spki, check_leaf, check_ca

    state = Path(p["state_dir"])
    signed = state / "signed"

    require(
        signed.is_dir() and not signed.is_symlink()
        and signed.stat().st_uid == os.getuid()
        and signed.stat().st_mode & 0o077 == 0,
        "Unsafe signed certificate directory"
    )

    manifest_path = signed / "manifest.json"
    paths = [
        signed / "replication-ca.crt",
        manifest_path,
        *(signed / (node + ".crt") for node in p["nodes"]),
        *(state / "csr" / (node + ".csr") for node in p["nodes"])
    ]

    for path in paths:
        require(
            path.is_file() and not path.is_symlink()
            and path.stat().st_uid == os.getuid()
            and path.stat().st_mode & 0o077 == 0,
            "Unsafe public certificate, CSR or manifest file"
        )

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate Manifest JSON key")
            result[key] = value
        return result

    try:
        manifest = json.loads(
            manifest_path.read_text(),
            object_pairs_hook=unique_object
        )
    except (ValueError, OSError, UnicodeError) as exc:
        raise ValueError("Invalid signed certificate manifest") from exc

    require(
        isinstance(manifest, dict)
        and set(manifest) == {"queue_manager", "ca_sha256", "nodes"},
        "Invalid Manifest structure"
    )

    ca = read(signed / "replication-ca.crt")
    now = datetime.now(timezone.utc)
    check_ca(ca, now)

    ca_fp = fingerprint(ca)
    require(ca_fp == p["ca_sha256"], "CA fingerprint mismatch")

    require(
        manifest["queue_manager"] == p["qm"]["name"],
        "Manifest Queue Manager mismatch"
    )
    require(
        manifest["ca_sha256"] == ca_fp,
        "Manifest CA fingerprint mismatch"
    )

    require(
        isinstance(manifest["nodes"], dict)
        and set(manifest["nodes"]) == set(p["nodes"]),
        "Manifest node inventory mismatch"
    )

    keys = set()
    fingerprints = {}
    expected_manifest_nodes = {}

    ca_bytes = (signed / "replication-ca.crt").read_bytes()

    for node, host in p["nodes"].items():
        cert_path = signed / (node + ".crt")
        csr_path = state / "csr" / (node + ".csr")

        cert_bytes = cert_path.read_bytes()
        csr_bytes = csr_path.read_bytes()

        cert = read(cert_path)
        csr = x509.load_pem_x509_csr(csr_bytes)

        policy = {
            "cn": host["replication_address"],
            "dns": [host["replication_address"]],
            "ips": [],
            "eku": ["serverAuth", "clientAuth"]
        }

        check_leaf(cert, ca, policy, now)

        require(
            csr.is_signature_valid and spki(cert) == spki(csr),
            "CSR signature or key mismatch"
        )

        digest = spki(cert)
        require(digest not in keys, "Reused endpoint key")
        keys.add(digest)

        expected_manifest_nodes[node] = {
            "serial": format(cert.serial_number, "x"),
            "certificate_sha256": fingerprint(cert),
            "csr_sha256": hashlib.sha256(csr_bytes).hexdigest()
        }

        fingerprints[node] = {
            "leaf": hashlib.sha256(cert_bytes).hexdigest(),
            "ca": hashlib.sha256(ca_bytes).hexdigest(),
            "leaf_der": fingerprint(cert),
            "ca_der": ca_fp
        }

    require(
        manifest["nodes"] == expected_manifest_nodes,
        "Manifest certificate or CSR evidence mismatch"
    )

    return fingerprints


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["plan", "prepare", "activate"])
    parser.add_argument("inventory", type=Path)
    parser.add_argument("request", type=Path)
    a = parser.parse_args()
    inv = load(a.inventory/"hosts.yml")
    site = load(a.inventory/"group_vars/all/site.yml")
    req = load(a.request)
    p = plan(inv, site, req)
    if a.mode != "plan":
        require(req["authorize_add"] is True, "Explicit add authorization required")
        state = Path(p["state_dir"])
        require(state.is_dir() and state.stat().st_uid == os.getuid() and state.stat().st_mode & 0o077 == 0,
                "Pre-create private state directory owned by controller user (0700)")
        stamp = state/"add-plan.json"
        if a.mode == "prepare" and not stamp.exists():
            with stamp.open("x") as f:
                json.dump(p, f, sort_keys=True)
        require(stamp.is_file() and not stamp.is_symlink() and json.loads(stamp.read_text()) == p,
                "Missing or changed immutable add plan")
        csr = state/"csr"
        csr.mkdir(mode=0o700, exist_ok=True)
        require(not csr.is_symlink() and csr.is_dir() and csr.stat().st_uid == os.getuid() and csr.stat().st_mode & 0o077 == 0, "Unsafe CSR directory")
        if a.mode == "activate":
            p["signed_fingerprints"] = verify_certificates(p)
    print(json.dumps({"add_qm_plan": p, "add_qm_phase": a.mode}))

if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception as exc:
        sys.exit("STOP: "+str(exc))

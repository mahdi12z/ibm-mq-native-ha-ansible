#!/usr/bin/env python3
"""Validate the immutable Add-QM plan and sign replication CSRs."""

import argparse
import json
import os
import sys
from pathlib import Path

from add_qm_plan import load, plan, verify_certificates
from sign_add_qm import sign, require, secure_file


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--ca-cert", type=Path)
    parser.add_argument("--ca-key", type=Path)
    args = parser.parse_args()

    require(
        bool(args.ca_cert) == bool(args.ca_key),
        "CA certificate and private key must be supplied together"
    )

    inv_dir = args.inventory.resolve(strict=True)
    inv = load(inv_dir / "hosts.yml")
    site = load(inv_dir / "group_vars/all/site.yml")
    request = load(args.request)

    approved = plan(inv, site, request)
    state = Path(approved["state_dir"])

    stamp = state / "add-plan.json"
    secure_file(stamp)

    require_plan = json.loads(stamp.read_text())
    if require_plan != approved:
        raise ValueError("Immutable Add-QM plan mismatch")

    csr_dir = state / "csr"
    if csr_dir.is_symlink() or not csr_dir.is_dir():
        raise ValueError("Unsafe or missing CSR directory")

    for node in approved["nodes"]:
        secure_file(csr_dir / f"{node}.csr")

    signed = state / "signed"

    if signed.exists() or signed.is_symlink():
        print("Existing signed bundle detected; validating without overwrite.")
    else:
        if not args.ca_cert or not args.ca_key:
            raise ValueError(
                "CA certificate and private key are required for first issuance"
            )
        print("Signing replication CSRs with approved existing CA.")
        sign(state, args.ca_cert, args.ca_key)

    fingerprints = verify_certificates(approved)

    if set(fingerprints) != set(approved["nodes"]):
        raise ValueError("Incomplete signed certificate set")

    print("PKI GATE: PASS")
    print("Queue Manager:", approved["qm"]["name"])
    print("Verified Node certificates:", len(fingerprints))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception as exc:
        sys.exit("STOP: " + str(exc))

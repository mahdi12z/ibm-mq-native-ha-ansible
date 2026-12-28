#!/usr/bin/env python3
"""Write a private preflight configuration for an existing QM's CA roles."""
import argparse
import json
import os
from pathlib import Path
import re

import yaml

PREFIXES = {
    "replication": "replication",
    "application_server": "application-server",
    "application_client": "application-client",
    "remote_admin": "remote-admin",
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ca-dir", required=True, type=Path)
    p.add_argument("--key-dir", required=True, type=Path)
    p.add_argument("--source-qm", required=True)
    p.add_argument("--approved-pins", required=True, type=Path,
                   help="JSON object mapping trust role to independently approved DER SHA256")
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", a.source_qm):
        p.error("invalid source QM name")
    if not all(path.is_absolute() for path in (a.ca_dir, a.key_dir, a.output)):
        p.error("CA, key and output paths must be absolute")
    pins = json.loads(a.approved_pins.read_text())
    if not isinstance(pins, dict) or set(pins) != set(PREFIXES) or not all(
        isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in pins.values()
    ):
        p.error("approved pins must contain exactly the four lowercase SHA256 values")
    config = {}
    for role, prefix in PREFIXES.items():
        name = prefix + "-" + a.source_qm
        config[role] = {"certificate": str(a.ca_dir / (name + ".crt")),
                        "private_key": str(a.key_dir / (name + ".key")),
                        "sha256": pins[role]}
        if not Path(config[role]["certificate"]).is_file() or not Path(config[role]["private_key"]).is_file():
            p.error("missing existing CA files for " + role)
    # Refuse to overwrite an existing operator configuration.
    fd = os.open(a.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as out:
        yaml.safe_dump(config, out, sort_keys=False)
    print("Private preflight configuration created")


if __name__ == "__main__":
    main()

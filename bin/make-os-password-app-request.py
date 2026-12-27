#!/usr/bin/env python3
"""Create a new private, unapproved password-mode request from a reviewed request."""
import argparse
import os
import re
from pathlib import Path
import yaml
from bulk_qm import private_file, private_dir
from add_qm_plan import load, require


def make(source, output, users):
    private_file(source)
    private_dir(output.parent)
    cfg = load(source)
    require(cfg.get("authorize_application") is False, "Source must be unapproved")
    require(cfg.get("authentication", "mtls") == "mtls", "Source is already a password request")
    names = [u["name"] for u in cfg["clients"]]
    require(users and len(set(users)) == len(users) and set(users) == set(names)
            and len(names) == len(users)
            and all(re.fullmatch(r"[a-z][a-z0-9_-]{0,11}", u) for u in users),
            "Explicit reuse must cover exactly the configured identities")
    cfg["authentication"] = "os_password"
    cfg["reuse_existing_users"] = sorted(users)
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)
        f.flush()
        os.fsync(f.fileno())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--reuse", action="append", required=True)
    a = p.parse_args()
    make(a.source, a.output, a.reuse)
    print("UNAPPROVED PASSWORD REQUEST CREATED")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception as exc:
        raise SystemExit("STOP: " + str(exc))

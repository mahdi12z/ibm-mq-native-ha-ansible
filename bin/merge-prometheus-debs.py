#!/usr/bin/env python3
"""Merge approved per-target bundles only when package versions agree."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import importlib.util

spec = importlib.util.spec_from_file_location("check_bundle", Path(__file__).with_name("check-prometheus-bundle.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main(version, destination, sources):
    if not destination.is_absolute() or destination.exists() or not sources:
        raise ValueError("destination must be new and inputs must be supplied")
    for source in sources:
        module.check(source, version)
    destination.mkdir(mode=0o700)
    packages = {}
    for source in sources:
        for path in sorted(source.glob("*.deb")):
            fields = subprocess.check_output(
                ["dpkg-deb", "-f", str(path), "Package", "Version", "Architecture"],
                text=True).splitlines()
            meta = dict(line.split(": ", 1) for line in fields if ": " in line)
            key = (meta["Package"], meta["Architecture"])
            signature = (meta["Version"], digest(path))
            if key in packages:
                if packages[key] != signature:
                    raise ValueError("conflicting package versions or bytes: " + key[0])
                continue
            packages[key] = signature
            target = destination / path.name
            if target.exists():
                raise ValueError("duplicate filename")
            shutil.copyfile(path, target)
    archives = sorted(destination.glob("*.deb"))
    (destination / "SHA256SUMS").write_text("".join(
        digest(path) + "  " + path.name + "\n" for path in archives))
    module.check(destination, version)


if __name__ == "__main__":
    try:
        main(sys.argv[1], Path(sys.argv[2]), [Path(p) for p in sys.argv[3:]])
    except (IndexError, ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        sys.exit("STOP: " + str(exc))
    print("PROMETHEUS MERGE: PASS")

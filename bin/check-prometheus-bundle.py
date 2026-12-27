#!/usr/bin/env python3
"""Check an approved local DEB bundle and its exact Prometheus root version."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys


def check(root, version):
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        raise ValueError("expected absolute non-symlink bundle directory")
    manifest = root / "SHA256SUMS"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("missing regular checksum manifest")
    entries = {}
    for line in manifest.read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9_.+~%-]+\.deb)", line)
        if not match or match[2] in entries:
            raise ValueError("invalid or duplicate checksum entry")
        entries[match[2]] = match[1]
    if not entries or {p.name for p in root.iterdir()} != set(entries) | {"SHA256SUMS"}:
        raise ValueError("bundle contents differ from manifest")
    matches = 0
    for name, digest in entries.items():
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("unsafe archive")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("checksum mismatch: " + name)
        fields = subprocess.check_output(
            ["dpkg-deb", "-f", str(path), "Package", "Version"], text=True).splitlines()
        values = dict(line.split(": ", 1) for line in fields if ": " in line)
        if values.get("Package") == "prometheus":
            if values.get("Version") != version:
                raise ValueError("Prometheus version mismatch")
            matches += 1
    if matches != 1:
        raise ValueError("expected exactly one approved Prometheus root")


if __name__ == "__main__":
    try:
        check(Path(sys.argv[1]), sys.argv[2])
    except (IndexError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit("STOP: " + str(exc))
    print("PROMETHEUS BUNDLE: PASS")

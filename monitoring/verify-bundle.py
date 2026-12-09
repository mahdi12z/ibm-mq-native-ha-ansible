#!/usr/bin/env python3
"""Validate a trusted, operator-approved binary. Metadata is optional; no SHA gate."""
import json
import os
import struct
import sys
from pathlib import Path

def verify(root, version):
    p = Path(root) / "mq_prometheus"
    if not p.is_file() or p.is_symlink() or not os.access(p, os.X_OK):
        raise ValueError("Missing or non-executable regular mq_prometheus")
    with p.open("rb") as f:
        h = f.read(64)
    if len(h) != 64 or h[:7] != b"\x7fELF\x02\x01\x01" or struct.unpack_from("<H", h, 18)[0] != 62 or struct.unpack_from("<H", h, 16)[0] not in (2, 3):
        raise ValueError("Expected Linux x86-64 ELF executable")
    meta = Path(root) / "build.json"
    if meta.exists() or meta.is_symlink():
        if not meta.is_file() or meta.is_symlink():
            raise ValueError("Unsafe metadata")
        m = json.loads(meta.read_text())
        if m["mq_version"] != version or m["exporter_tag"] != "v6.0.0" or m["architecture"] != "x86_64":
            raise ValueError("Bundle metadata mismatch")
    print("Approved binary format verified; provenance remains operator responsibility")

if __name__ == "__main__":
    verify(*sys.argv[1:])

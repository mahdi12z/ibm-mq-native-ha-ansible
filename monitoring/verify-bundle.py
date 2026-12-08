#!/usr/bin/env python3
import hashlib
import json
import re
import sys
from pathlib import Path

def verify(root, version):
    root=Path(root)
    manifest=root/"SHA256SUMS"
    expected={"mq_prometheus","build.json"}
    seen=set()
    for line in manifest.read_text().splitlines():
        m=re.fullmatch(r"([a-f0-9]{64})  (mq_prometheus|build\.json)",line)
        if not m or m[2] in seen:
            raise ValueError("Unexpected or duplicate manifest entry")
        p=root/m[2]
        if not p.is_file() or p.is_symlink():
            raise ValueError("Missing or unsafe artifact")
        with p.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=m[1]:
                raise ValueError("Checksum mismatch: "+p.name)
        seen.add(m[2])
    if seen!=expected:
        raise ValueError("Incomplete manifest")
    meta=json.loads((root/"build.json").read_text())
    if meta["mq_version"]!=version or meta["exporter_tag"]!="v6.0.0" or meta["architecture"]!="x86_64":
        raise ValueError("Bundle version or platform mismatch")
    if not re.fullmatch(r"[a-f0-9]{40}",meta["source_commit"]):
        raise ValueError("Source commit missing")
    print("Approved bundle checks passed")

if __name__=="__main__":
    verify(*sys.argv[1:])

#!/usr/bin/env python3
"""Read-only validation of the new instance's exact replication settings."""
import json
import re
import sys
from pathlib import Path

def verify(text, local, repository, nodes, port):
    stanzas = []
    current = None
    for line in text.splitlines():
        head = re.fullmatch(r"\s*([A-Za-z][A-Za-z0-9]*)\s*:\s*", line)
        if head:
            current = (head.group(1), {})
            stanzas.append(current)
        elif current and current[0] in ("NativeHAInstance", "NativeHALocalInstance"):
            attr = re.fullmatch(r"\s*([A-Za-z][A-Za-z0-9]*)\s*=\s*(.*?)\s*", line)
            if attr:
                key = attr.group(1).lower()
                if key in current[1]:
                    raise ValueError("Duplicate Native HA attribute")
                current[1][key] = attr.group(2)
    locals_ = [data for tag, data in stanzas if tag == "NativeHALocalInstance"]
    expected = {"name": local, "keyrepository": repository, "certificatelabel": "qm-replication",
                "cipherspec": "ANY_TLS12"}
    if locals_ != [expected]:
        raise ValueError("Unexpected local replication TLS settings")
    peers = [data for tag, data in stanzas if tag == "NativeHAInstance"]
    wanted = {name: f'{data["replication_address"]}({port})' for name, data in nodes.items()}
    if len(peers) != 3 or any(set(p) != {"name", "replicationaddress"} for p in peers) or {
            p["name"]: p["replicationaddress"] for p in peers} != wanted:
        raise ValueError("Unexpected peer topology")

if __name__ == "__main__":
    try:
        path, local, repo, nodes, port = sys.argv[1:]
        verify(Path(path).read_text(), local, repo, json.loads(nodes), int(port))
        print("EXACT REPLICATION CONFIG VERIFIED")
    except Exception as exc:
        sys.exit("STOP: "+str(exc))

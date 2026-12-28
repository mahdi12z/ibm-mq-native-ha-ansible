#!/usr/bin/env python3
"""Build a Web CCDT for an existing QM. Does not change MQ or Web."""
import argparse
import json
import os
import re
from pathlib import Path

MQ_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/%]{0,47}\Z")
CHANNEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/%]{0,19}\Z")
DNS = re.compile(r"(?=.{1,253}\Z)[A-Za-z0-9](?:[A-Za-z0-9_-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9_-]*[A-Za-z0-9])?)*\Z")


def build(config):
    if not isinstance(config, dict) or set(config) != {"queue_manager", "channel", "port", "nodes"}:
        raise ValueError("Expected queue_manager, channel, port and nodes")
    qm, channel, port, nodes = (config[k] for k in ("queue_manager", "channel", "port", "nodes"))
    if not isinstance(qm, str) or not MQ_NAME.fullmatch(qm):
        raise ValueError("Invalid queue manager")
    if not isinstance(channel, str) or not CHANNEL.fullmatch(channel) or channel.upper().startswith("SYSTEM."):
        raise ValueError("Invalid dedicated Web channel")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid listener port")
    if not isinstance(nodes, dict) or len(nodes) != 3:
        raise ValueError("Three distinct Native HA endpoints required")
    hosts = list(nodes.values())
    if any(not isinstance(h, str) or not DNS.fullmatch(h) for h in hosts):
        raise ValueError("Invalid endpoint")
    if len({h.lower() for h in hosts}) != 3 or any(h.lower() in ("localhost", "127.0.0.1") for h in hosts):
        raise ValueError("Duplicate or loopback endpoint")
    import ipaddress
    for h in hosts:
        try:
            ip = ipaddress.ip_address(h)
        except ValueError:
            continue
        if ip.is_loopback or ip.is_unspecified or ip.version != 4:
            raise ValueError("Invalid endpoint address")
    return {"channel": [{"name": channel, "type": "clientConnection",
             "clientConnection": {"queueManager": qm, "connection": [
                 {"host": nodes[n], "port": port} for n in sorted(nodes)]},
             "transmissionSecurity": {"cipherSpecification": "ANY_TLS12"}}]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--schema", type=Path, required=True, help="Approved local IBM CCDT JSON schema")
    p.add_argument("--output", type=Path, required=True, help="New file in private directory")
    a = p.parse_args()
    try:
        import jsonschema
        data = build(json.loads(a.config.read_text()))
        schema = json.loads(a.schema.read_text())
        # Refuse remote references, including nested references.
        def local_refs(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k in ("$ref", "$dynamicRef") and (not isinstance(v, str) or not v.startswith("#")):
                        raise ValueError("External schema references are disabled")
                    local_refs(v)
            elif isinstance(obj, list):
                for v in obj:
                    local_refs(v)
        local_refs(schema)
        jsonschema.validate(data, schema)
        parent = a.output.parent
        if not a.output.is_absolute() or parent.resolve() != parent or not parent.is_dir():
            raise ValueError("Use an absolute path in an existing private directory")
        st = parent.stat()
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError("Output directory must be private and owned by the caller")
        fd = os.open(a.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        print("CCDT CREATED AND SCHEMA VALIDATED")
    except Exception as exc:
        p.exit(1, f"STOP: {exc}\n")


if __name__ == "__main__":
    main()

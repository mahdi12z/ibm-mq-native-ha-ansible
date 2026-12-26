#!/usr/bin/env python3
"""Inventory-driven, stable port assignment and Prometheus targets. No runtime discovery."""
import argparse
import ipaddress
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from remote_identity import configured

def plan(qms, ports, reserved=()):
    names = [q["name"] for q in qms]
    if not names or len(set(names)) != len(names) or any(
        not isinstance(n, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", n) for n in names
    ):
        raise ValueError("Invalid or duplicate queue manager names")
    if not isinstance(ports, dict) or set(ports) != set(names):
        raise ValueError("Explicit monitoring_ports for every QM required (including a single QM)")
    occupied = set(reserved) | {9100}
    for q in qms:
        occupied.update(q[k] for k in ("listener_port", "replication_port") if k in q)
    values = list(ports.values())
    if any(type(p) is not int or not 1024 <= p <= 65535 or p in occupied for p in values) or len(set(values)) != len(values):
        raise ValueError("Invalid, duplicate or reserved monitoring port")
    return [{"name": n, "port": ports[n]} for n in names]

def targets(qms, nodes, cluster):
    if not isinstance(cluster, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", cluster):
        raise ValueError("Invalid cluster label")
    if len(nodes) != 3 or len(set(nodes)) != 3:
        raise ValueError("Three distinct MQ addresses required")
    for addr in nodes:
        ip = ipaddress.IPv4Address(addr)
        if ip.is_unspecified or ip.is_loopback or ip.is_multicast:
            raise ValueError("Invalid MQ address")
    return [{"targets": [f"{addr}:{q['port']}" for addr in nodes],
             "labels": {"cluster": cluster, "qmgr": q["name"]}} for q in qms]

if __name__ == "__main__":
    data = json.loads(sys.argv[1])
    # New playbooks supply the identity context; legacy standalone callers
    # continue to use the existing explicit port-planner interface.
    if "identity_context" in data:
        context = data["identity_context"]
        configured(context["nodes"], context["source"],
                   occupied=[context["user"], context["group"]])
    qms = plan(data["qms"], data["ports"], data.get("reserved", []))
    print(json.dumps({"qms": qms, "targets": targets(qms, data["nodes"], data["cluster"])}))

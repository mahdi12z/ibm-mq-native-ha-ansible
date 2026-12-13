#!/usr/bin/env python3
"""Read-only local Native HA checks, used by the isolated add-QM acceptance playbook."""
import argparse
import json
import re
import subprocess
from pathlib import Path

FIELD = re.compile(r"([A-Z]+)\(([^)]*)\)")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def fields(line):
    pairs = FIELD.findall(line)
    result = dict(pairs)
    require(len(pairs) == len(result), "Duplicate status field")
    return result

def parse_view(text, qm, local, nodes, absent=None):
    nodes = set(nodes)
    require(len(nodes) == 3 and local in nodes and absent != local
            and (absent is None or absent in nodes), "Invalid node set")
    lines = [line.strip() for line in text.splitlines()]
    headers = [fields(line) for line in lines if line.startswith("QMNAME(")]
    require(len(headers) == 1, "Missing or duplicate QM header")
    header = headers[0]
    live = nodes - ({absent} if absent else set())
    require(header.get("QMNAME") == qm and header.get("INSTANCE") == local,
            "Wrong QM or local instance")
    require(header.get("QUORUM") == f"{len(live)}/3" and header.get("INSYNC") == "yes",
            "Wrong quorum or local synchronization")
    rows = [fields(line) for line in lines if line.startswith("INSTANCE(")]
    peers = {row.get("INSTANCE"): row for row in rows}
    require(len(rows) == len(peers) and live <= peers.keys() <= nodes,
            "Wrong or duplicate peer identity")
    roles = {}
    for node in live:
        row = peers[node]
        require(row.get("ROLE") in {"Active", "Replica"} and row.get("INSYNC") == "yes"
                and row.get("BACKLOG") == "0" and row.get("HASTATUS") == "Normal",
                "Unhealthy live member: "+node)
        roles[node] = row["ROLE"]
    require(header.get("ROLE") == roles[local], "Local role mismatch")
    require(list(roles.values()).count("Active") == 1, "Expected exactly one Active")
    if absent and absent in peers:
        require(peers[absent].get("ROLE") != "Active", "Stopped member still claims Active")
    return roles

def run(argv):
    return subprocess.run(argv, check=True, capture_output=True, text=True, timeout=30).stdout

def check(plan, local, mq_path, data_root, absent=None, qm_only=False, allow_listener=False):
    require(mq_path == "/opt/mqm" and data_root == "/var/mqm", "Unsupported vendor layout")
    require(len(plan["nodes"]) == 3 and all(NAME.fullmatch(n) for n in plan["nodes"]),
            "Invalid inventory node set")
    require(local in plan["nodes"], "Unknown local node")
    qm = plan["qm"]["name"]
    require(re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", qm), "Invalid new QM name")
    require(re.fullmatch(r"[a-f0-9]{64}", plan["fingerprint"]), "Invalid plan fingerprint")
    qm_dir = Path(data_root)/"qmgrs"/qm
    require(qm_dir.is_dir() and not qm_dir.is_symlink(), "Invalid new QM directory")
    for marker in (".add-qm-prepared", ".add-qm-tls"):
        path = qm_dir/marker
        require(path.is_file() and not path.is_symlink(), "Missing or unsafe checkpoint")
        value = path.read_text().strip()
        require((json.loads(value)["plan"] if marker.endswith("tls") else value)
                == plan["fingerprint"], "Checkpoint belongs to another operation")
    qms = [qm] if qm_only else [q["name"] for q in plan["existing"]] + [qm]
    require(len(set(qms)) == len(qms), "Duplicate QM")
    result = {}
    for name in qms:
        require(re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", name), "Unsupported QM name")
        output = run(["runuser", "-u", "mqm", "--", mq_path+"/bin/dspmq",
                      "-m", name, "-o", "nativeha", "-x"])
        result[name] = parse_view(output, name, local, plan["nodes"], absent)
        for action in ("is-active", "is-enabled"):
            run(["systemctl", action, "mqmonitor@"+name+".service"])
    port = plan["qm"]["listener_port"]
    require(type(port) is int and 1024 <= port <= 65535, "Invalid application port")
    listeners = run(["ss", "-H", "-lnt"])
    listening=any(len(line.split()) >= 4 and line.split()[3].rsplit(":",1)[-1]==str(port)
                  for line in listeners.splitlines())
    if allow_listener:
        require(listening == (result[qm][local]=="Active"),
                "Application port must listen only on the current Active")
    else:
        require(not listening,"Isolated new QM application port is already listening")
    return result

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--plan", required=True)
    p.add_argument("--local", dest="node_alias", required=True)
    p.add_argument("--mq-path", required=True)
    p.add_argument("--data-root", required=True)
    p.add_argument("--absent")
    p.add_argument("--qm-only", action="store_true")
    p.add_argument("--allow-listener", action="store_true")
    a = p.parse_args()
    try:
        require(not a.absent or a.qm_only, "Degraded check must target only the new QM")
        print(json.dumps(check(json.loads(a.plan), a.node_alias, a.mq_path, a.data_root,
                               a.absent, a.qm_only, a.allow_listener), sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        # Never print command output or private key material.
        p.exit(1, "STOP: "+str(exc)+"\n")

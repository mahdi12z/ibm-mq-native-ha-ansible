#!/usr/bin/env python3
"""Read-only local Native HA checks, used by the isolated add-QM acceptance playbook."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

FIELD = re.compile(r"([A-Z]+)\(([^)]*)\)")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def canonical_root(value):
    return (isinstance(value, str) and re.fullmatch(r"/[A-Za-z0-9_./+~-]+", value) is not None
            and all(part not in ("", ".", "..") for part in value.split("/")[1:]))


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

def check(plan, local, mq_path, data_root, absent=None, qm_only=False, allow_listener=False,
          require_complete_registry=False):
    require(canonical_root(mq_path) and canonical_root(data_root), "Unsafe inventory MQ path")
    install, data = Path(mq_path), Path(data_root)
    require(install != data and install not in data.parents and data not in install.parents,
            "Overlapping MQ roots")
    require(len(plan["nodes"]) == 3 and all(NAME.fullmatch(n) for n in plan["nodes"]),
            "Invalid inventory node set")
    require(local in plan["nodes"], "Unknown local node")
    qm = plan["qm"]["name"]
    require(re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", qm), "Invalid new QM name")
    require(re.fullmatch(r"[a-f0-9]{64}", plan["fingerprint"]), "Invalid plan fingerprint")
    if require_complete_registry:
        expected = [q["name"] for q in plan["existing"]] + [qm]
        inventory_scope(expected, list(plan["nodes"]), local)
        registry_for(expected, ["runuser", "-u", "mqm", "--", mq_path+"/bin/dspmq"])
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


def inventory_scope(names, nodes, local=None, outage_qm=None, absent=None):
    """Only exact, complete inventory membership is allowed for maintenance."""
    require(isinstance(names, list) and names and all(
        isinstance(n, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", n)
        for n in names
    ), "Invalid queue manager inventory")
    require(len(names) == len(set(names)), "Duplicate QM in inventory")
    require(isinstance(nodes, list) and len(nodes) == 3 and all(
        isinstance(n, str) and NAME.fullmatch(n) for n in nodes
    ) and len(set(nodes)) == 3, "Require three distinct inventory nodes")
    require(local is None or local in nodes, "Unknown local inventory node")
    require((outage_qm is None) == (absent is None), "Incomplete outage scope")
    require(outage_qm is None or (outage_qm in names and absent in nodes),
            "Unknown outage QM or node")



def registry_for(names, command):
    rows = [fields(line) for line in run(command).splitlines() if line.strip()]
    registry = {row.get("QMNAME"): row.get("STATUS") for row in rows}
    require(len(rows) == len(registry) and set(registry) == set(names)
            and all(registry.values()), "Actual local QM registry does not match inventory")
    return registry


def check_inventory(names, nodes, local, mq_path, outage_qm=None, absent=None):
    """Read every local QM, allowing only one explicitly stopped instance."""
    inventory_scope(names, nodes, local, outage_qm, absent)
    require(canonical_root(mq_path), "Unsafe inventory MQ install path")
    require(local in nodes, "Missing local inventory node")
    base = ["runuser", "-u", "mqm", "--", mq_path+"/bin/dspmq"]
    registry = registry_for(names, base)
    result = {}
    for qm in names:
        unit = "mqmonitor@"+qm+".service"
        if qm == outage_qm and local == absent:
            require(registry[qm].lower() in {
                "ended normally", "ended immediately", "ended pre-emptively"
            }, "Requested local QM instance has not ended cleanly: "+qm)
            inactive = subprocess.run(["systemctl", "is-active", unit],
                                      capture_output=True, text=True, timeout=30)
            require(inactive.returncode == 3 and inactive.stdout.strip() == "inactive",
                    "Requested local QM monitor is not inactive: "+qm)
        else:
            output = run(base+["-m", qm, "-o", "nativeha", "-x"])
            result[qm] = parse_view(output, qm, local, nodes,
                                    absent if qm == outage_qm else None)
            require(run(["systemctl", "is-active", unit]).strip() == "active",
                    "Monitor is not active: "+qm)
        require(run(["systemctl", "is-enabled", unit]).strip() == "enabled",
                "Monitor is not enabled: "+qm)
    return result


def agree_inventory_views(views, names, nodes, outage_qm=None, absent=None):
    """Fuse independent validated reads; never elect based on a single stale view."""
    inventory_scope(names, nodes, outage_qm=outage_qm, absent=absent)
    require(isinstance(views, dict) and set(views) == set(nodes),
            "Missing or unexpected host view")
    for node in nodes:
        expected = set(names) - ({outage_qm} if node == absent else set())
        require(isinstance(views[node], dict) and set(views[node]) == expected,
                "Incomplete or unexpected QM view from "+node)
    merged = {}
    for qm in names:
        live = set(nodes) - ({absent} if qm == outage_qm else set())
        for node in sorted(live):
            role_map = views[node][qm]
            require(isinstance(role_map, dict) and set(role_map) == live
                    and set(role_map.values()) <= {"Active", "Replica"}
                    and list(role_map.values()).count("Active") == 1,
                    "Invalid live membership or role cardinality for "+qm)
            require(qm not in merged or merged[qm] == role_map,
                    "Independent role views disagree for "+qm)
            merged[qm] = role_map
    return merged


def maintenance_target(roles, failover_qm=None, reboot_target=None, pinned=None):
    """Single-QM failure test or all-QM replica-only reboot; never mix modes."""
    require((failover_qm is None) != (reboot_target is None), "Select one maintenance mode")
    require(bool(roles), "Missing verified role matrix")
    if failover_qm is not None:
        require(failover_qm in roles, "Unknown failover QM")
        active = [n for n, role in roles[failover_qm].items() if role == "Active"]
        require(len(active) == 1 and len(roles[failover_qm]) == 3,
                "Failover requires three healthy members")
        require(pinned is None or pinned == active[0],
                "Selected Active changed during approval")
        return active[0]
    require(pinned is None, "Pinned Active is only valid for a failover")
    require(all(len(m) == 3 and m.get(reboot_target) == "Replica"
                for m in roles.values()),
            "Reboot target must be Replica for every QM")
    return reboot_target


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan")
    mode.add_argument("--inventory-qms", help="JSON array of all registered QM names")
    p.add_argument("--nodes", help="JSON array of three instance aliases")
    p.add_argument("--local", dest="node_alias")
    p.add_argument("--mq-path")
    p.add_argument("--data-root")
    p.add_argument("--absent")
    p.add_argument("--outage-qm")
    p.add_argument("--views-stdin", action="store_true")
    p.add_argument("--failover-qm")
    p.add_argument("--reboot-target")
    p.add_argument("--pinned")
    p.add_argument("--qm-only", action="store_true")
    p.add_argument("--allow-listener", action="store_true")
    p.add_argument("--require-complete-registry", action="store_true")
    a = p.parse_args()
    try:
        if a.plan is not None:
            require(a.node_alias and a.mq_path and a.data_root, "Missing local plan inputs")
            require(not (a.nodes or a.views_stdin or a.outage_qm or a.failover_qm
                         or a.reboot_target or a.pinned), "Mixed plan and inventory modes")
            require(not a.absent or a.qm_only, "Degraded check must target only the new QM")
            result = check(json.loads(a.plan), a.node_alias, a.mq_path, a.data_root,
                           a.absent, a.qm_only, a.allow_listener, a.require_complete_registry)
        else:
            require(a.nodes and not (a.data_root or a.qm_only or a.allow_listener or a.require_complete_registry),
                    "Missing nodes or mixed plan and inventory modes")
            names, nodes = json.loads(a.inventory_qms), json.loads(a.nodes)
            if a.views_stdin:
                require(not (a.node_alias or a.mq_path), "Unexpected local inputs for agreement")
                result = {"roles": agree_inventory_views(json.load(sys.stdin), names, nodes,
                                                          a.outage_qm, a.absent)}
                if a.failover_qm or a.reboot_target:
                    require(not a.absent, "Cannot authorize further disruption during live outage")
                    result["target"] = maintenance_target(result["roles"], a.failover_qm,
                                                          a.reboot_target, a.pinned)
                else:
                    require(not a.pinned, "Pinned target requires a maintenance mode")
            else:
                require(a.node_alias and a.mq_path and not (a.failover_qm or a.reboot_target or a.pinned),
                        "Missing local inputs or unexpected maintenance target")
                result = check_inventory(names, nodes, a.node_alias, a.mq_path, a.outage_qm, a.absent)
        print(json.dumps(result, sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        # Never print command output or private key material.
        p.exit(1, "STOP: "+str(exc)+"\n")

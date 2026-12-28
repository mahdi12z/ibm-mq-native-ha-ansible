#!/usr/bin/env python3
"""Read-only IBM MQ Native HA and Web registration inventory. Never emits raw MQ output."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/%]{0,47}\Z")
FIELD = re.compile(r"([A-Z]+)\(([^)]*)\)")
SAFE = re.compile(r"[A-Za-z0-9_.-]{1,48}\Z")


def fields(line):
    pairs = FIELD.findall(line)
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate_fields")
    return dict(pairs)


def invoke(argv, stdin=None):
    try:
        p = subprocess.run(argv, input=stdin, text=True, capture_output=True, timeout=45)
        return p.stdout if p.returncode == 0 and not re.search(r"\bAMQ\d{4}E\b", p.stdout) else None
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None


def mqsc(prefix, qm, command):
    out = invoke([*prefix, qm], command + "\n")
    if out is None or "All valid MQSC commands were processed." not in out:
        return None
    return "\n".join(line for line in out.splitlines() if not re.match(r"^\s*\d+\s*:", line))


def records(output, key, allowed):
    if output is None:
        return None
    result = []
    for part in output.split(key + "(")[1:]:
        row = fields(key + "(" + part)
        result.append({k: row[k] for k in allowed if k in row})
    return result


def web_registrations(path):
    try:
        p = Path(path)
        if not p.is_absolute() or p.is_symlink() or p.resolve() != p:
            return {"state": "unknown", "entries": []}
        try:
            doc = json.loads(p.read_text())
        except FileNotFoundError:
            return {"state": "missing_file", "entries": []}
        entries = doc["connections"]
        if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
            raise ValueError("schema")
        result = []
        for e in entries:
            qm, name = e.get("qmgrName"), e.get("uniqueName")
            if not isinstance(qm, str) or not NAME.fullmatch(qm) or not isinstance(name, str) or not SAFE.fullmatch(name):
                raise ValueError("unrecognized_registration")
            value = e.get("enableMutualTLS")
            mtls = (True if value is True or value == "true" else
                    False if value is False or value == "false" else None)
            result.append({"qm": qm, "name": name, "mutual_tls": mtls})
        return {"state": "read", "entries": result}
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, RuntimeError):
        return {"state": "unknown", "entries": []}


def native_view(output, qm, instance):
    if output is None:
        return None
    try:
        lines = [line.strip() for line in output.splitlines()]
        headers = [fields(line) for line in lines if line.startswith("QMNAME(")]
        peers = [fields(line) for line in lines if line.startswith("INSTANCE(")]
        if len(headers) != 1 or headers[0].get("QMNAME") != qm or headers[0].get("INSTANCE") != instance:
            return None
        if len({r.get("INSTANCE") for r in peers}) != len(peers):
            return None
        allowed = ("INSTANCE", "ROLE", "INSYNC", "BACKLOG", "HASTATUS")
        return {"header": {k: headers[0].get(k) for k in ("QMNAME", "INSTANCE", "ROLE", "QUORUM", "INSYNC")},
                "peers": [{k: row.get(k) for k in allowed} for row in peers]}
    except ValueError:
        return None


def monitor_state(template, qm):
    if not template:
        return {"state": "not_requested"}
    unit = template.replace("{qm}", qm)
    if template.count("{qm}") != 1 or not re.fullmatch(r"[A-Za-z0-9_.@:-]+\.(?:service|timer)", unit):
        return {"state": "unknown"}
    raw = invoke(["systemctl", "show", "--property=LoadState,ActiveState,UnitFileState", unit])
    if raw is None:
        return {"state": "unknown"}
    values = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
    return {"state": "observed", **{k: values.get(k) for k in ("LoadState", "ActiveState", "UnitFileState")}}


def collect(mq_bin, os_user, node, instance, web_config, monitor_template=""):
    if not Path(mq_bin).is_absolute() or not SAFE.fullmatch(os_user) or not SAFE.fullmatch(instance):
        raise ValueError("invalid_runtime_inputs")
    prefix = ["runuser", "-u", os_user, "--", str(Path(mq_bin) / "dspmq")]
    raw = invoke(prefix)
    result = {"node": node, "instance": instance, "registry_ok": raw is not None,
              "web": web_registrations(web_config), "qms": {}}
    if raw is None:
        return result
    for line in raw.splitlines():
        if not line.strip():
            continue
        if not line.strip().startswith("QMNAME("):
            result["registry_ok"] = False
            continue
        try:
            row = fields(line)
            qm = row.get("QMNAME", "")
            if not NAME.fullmatch(qm) or qm in result["qms"]:
                raise ValueError("invalid_registry")
            status = row.get("STATUS", "unknown")
            native = invoke([*prefix, "-m", qm, "-o", "nativeha", "-x"])
            view = native_view(native, qm, instance)
            entry = {"status": status, "native": view, "monitoring": monitor_state(monitor_template, qm)}
            result["qms"][qm] = entry
            if view and view["header"].get("ROLE") == "Active":
                command_prefix = ["runuser", "-u", os_user, "--", str(Path(mq_bin) / "runmqsc")]
                props = mqsc(command_prefix, qm, "DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL")
                entry["qmgr"] = None if props is None else {
                    k: v for k, v in fields(props).items()
                    if k in ("CHLAUTH", "CONNAUTH") }
                auth = (entry.get("qmgr") or {}).get("CONNAUTH", "")
                if SAFE.fullmatch(auth):
                    info = mqsc(command_prefix, qm, f"DISPLAY AUTHINFO('{auth}') AUTHTYPE CHCKCLNT ADOPTCTX")
                    entry["auth"] = None if info is None else {
                        k: v for k, v in fields(info).items()
                        if k in ("AUTHTYPE", "CHCKCLNT", "ADOPTCTX")}
                channels = mqsc(command_prefix, qm, "DISPLAY CHANNEL(*) CHLTYPE SSLCIPH SSLCAUTH")
                entry["channels"] = records(channels, "CHANNEL", ("CHANNEL", "CHLTYPE", "SSLCIPH", "SSLCAUTH"))
                rules = mqsc(command_prefix, qm, "DISPLAY CHLAUTH(*) ALL")
                entry["rules"] = records(rules, "CHLAUTH", ("CHLAUTH", "TYPE", "CHCKCLNT", "USERSRC", "WARN"))
        except (ValueError, TypeError):
            result["registry_ok"] = False
    return result


def evaluate(payload):
    nodes = payload["nodes"]
    views = payload["views"]
    expected = payload.get("expectations", {})
    if not isinstance(nodes, dict) or len(nodes) != 3 or len(set(nodes.values())) != 3:
        raise ValueError("Exactly three distinct Native HA instance names required")
    if set(views) != set(nodes):
        raise ValueError("Missing node reports")
    for n, v in views.items():
        if v.get("node") != n or v.get("instance") != nodes[n]:
            raise ValueError("Node identity mismatch")
    if not isinstance(expected, dict) or any(not NAME.fullmatch(q) for q in expected):
        raise ValueError("Invalid expectations")
    for conf in expected.values():
        if not isinstance(conf, dict) or set(conf) - {"application_channels", "web_channels"}:
            raise ValueError("Invalid expectation fields")
        for names in conf.values():
            if not isinstance(names, list) or len(set(names)) != len(names) or any(
                    not isinstance(n, str) or not SAFE.fullmatch(n) or n.startswith("SYSTEM.") for n in names):
                raise ValueError("Invalid channel expectation")
    names = set(expected).union(*(set(v["qms"]) for v in views.values()))
    all_registries = all(v["registry_ok"] for v in views.values())
    output = {}
    for qm in sorted(names):
        entries = {n: v["qms"].get(qm) for n, v in views.items()}
        active = [n for n, e in entries.items() if e and e.get("native") and
                  e["native"]["header"].get("ROLE") == "Active"]
        healthy = all_registries and len(active) == 1 and all(entries.values())
        reference = None
        for n, e in entries.items():
            view = e and e.get("native")
            if not view:
                healthy = False
                continue
            h = view["header"]
            peers = {r.get("INSTANCE"): (r.get("ROLE"), r.get("INSYNC"), r.get("BACKLOG"), r.get("HASTATUS"))
                     for r in view["peers"]}
            expected_status = {"Active": "Running", "Replica": "Replica"}.get(h.get("ROLE"))
            if (not expected_status or e.get("status") != expected_status or
                    h.get("QUORUM") != "3/3" or h.get("INSYNC") != "yes" or
                    set(peers) != set(nodes.values()) or
                    peers.get(nodes[n], (None,))[0] != h.get("ROLE") or
                    sum(x[0] == "Active" for x in peers.values()) != 1 or
                    any(role not in ("Active", "Replica") or sync != "yes" or backlog != "0" or status != "Normal"
                        for role, sync, backlog, status in peers.values())):
                healthy = False
            if reference is None:
                reference = peers
            elif reference != peers:
                healthy = False
        health = ("healthy" if healthy else "unknown" if not all_registries else
                  "degraded" if active else "unavailable_or_unknown")
        conf = expected.get(qm, {})
        active_data = entries.get(active[0]) if len(active) == 1 else None
        channels = None if not active_data else active_data.get("channels")
        channel_map = {r["CHANNEL"]: r for r in (channels or []) if "CHANNEL" in r}
        web = {}
        for n, v in views.items():
            state = v["web"]["state"]
            count = sum(e["qm"] == qm for e in v["web"]["entries"])
            web[n] = ("unknown" if state == "unknown" else "conflict" if count > 1 else
                      "present" if count == 1 else "missing")
        rules = None if not active_data else active_data.get("rules")
        auth = None if not active_data else active_data.get("auth")
        app_names = conf.get("application_channels", [])
        web_names = conf.get("web_channels", [])
        def channel_state(n):
            if channels is None:
                return "unknown"
            return "present" if n in channel_map else "missing"
        app_states = {n: channel_state(n) for n in app_names}
        app_policy = {}
        for n in app_names:
            channel = channel_map.get(n, {})
            matching = [r for r in (rules or []) if r.get("CHLAUTH") == n]
            if (not channel or rules is None or not active_data.get("qmgr") or
                    active_data["qmgr"].get("CHLAUTH") != "ENABLED"):
                app_policy[n] = "unknown"
            elif channel.get("CHLTYPE") != "SVRCONN" or not (channel.get("SSLCIPH") or "").strip():
                app_policy[n] = "review_channel"
            elif channel.get("SSLCAUTH") == "REQUIRED":
                app_policy[n] = "client_certificate_required_observed"
            elif (channel.get("SSLCAUTH") == "OPTIONAL" and auth and auth.get("AUTHTYPE") == "IDPWOS"
                  and auth.get("ADOPTCTX") == "YES"
                  and any(r.get("TYPE") == "USERMAP" and r.get("CHCKCLNT") == "REQUIRED"
                          and r.get("USERSRC") == "MAP" for r in matching)):
                app_policy[n] = "os_password_rule_observed"
            else:
                app_policy[n] = "review_authentication"
        web_states = {n: channel_state(n) for n in web_names}
        if health != "healthy":
            action = "review_ha_before_changes"
        elif not app_names or not web_names:
            action = "provide_expected_channel_names"
        elif not active_data or channels is None or active_data.get("qmgr") is None:
            action = "review_incomplete_mq_readback"
        elif any(v != "present" for v in app_states.values()):
            action = "review_application_configuration"
        elif any(v not in {"os_password_rule_observed", "client_certificate_required_observed"}
                 for v in app_policy.values()):
            action = "review_application_configuration"
        elif any(v == "conflict" or v == "unknown" for v in web.values()):
            action = "review_web_registration"
        elif all(v == "missing" for v in web.values()) and all(v == "missing" for v in web_states.values()):
            action = "review_web_only_enrollment"
        elif (all(v == "present" for v in web.values()) and
              all(e.get("mutual_tls") is True for v in views.values()
                  for e in v["web"]["entries"] if e["qm"] == qm) and all(
                channel_map.get(n, {}).get("CHLTYPE") == "SVRCONN" and
                channel_map.get(n, {}).get("SSLCAUTH") == "REQUIRED" and
                any(r.get("CHLAUTH") == n and r.get("TYPE") == "SSLPEERMAP" and r.get("USERSRC") == "MAP"
                    for r in (rules or [])) for n in web_names)):
            action = "verify_live_web_and_application"
        else:
            action = "review_partial_web_configuration"
        output[qm] = {"ha": health, "active_nodes": active, "web_registration": web,
                      "web_source_state": {n: v["web"]["state"] for n, v in views.items()},
                      "monitoring": {n: (e or {}).get("monitoring", {"state": "unknown"})
                                     for n, e in entries.items()},
                      "application_channels": app_states, "application_policy": app_policy, "web_channels": web_states,
                      "active_observation": active_data, "next_review": action}
    return {"read_only": True, "registries_complete": all_registries, "queue_managers": output}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    c = sub.add_parser("collect")
    for name in ("mq-bin", "os-user", "node", "instance", "web-config"):
        c.add_argument("--" + name, required=True)
    c.add_argument("--monitor-unit-template", default="")
    sub.add_parser("evaluate")
    a = p.parse_args()
    result = (collect(a.mq_bin, a.os_user, a.node, a.instance, a.web_config, a.monitor_unit_template)
              if a.mode == "collect" else evaluate(json.load(sys.stdin)))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, UnicodeError):
        raise SystemExit("STOP: invalid audit inputs or unreadable audit data")

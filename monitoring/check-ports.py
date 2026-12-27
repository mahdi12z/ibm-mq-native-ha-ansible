#!/usr/bin/env python3
"""Fail-closed TCP listener ownership validation for MQ monitoring."""
import json
import re
import subprocess
import sys


def unit_pids(unit):
    result = subprocess.check_output(
        ["systemctl", "show", unit, "-p", "MainPID", "--value"],
        text=True,
    ).strip()
    if not result.isdigit():
        return set()
    pid = int(result)
    return {pid} if pid > 0 else set()


def listener_port(line):
    cols = line.split()
    if len(cols) < 5:
        return None
    try:
        return int(cols[3].rsplit(":", 1)[-1])
    except ValueError:
        return None


def listener_pids(line):
    return {int(pid) for pid in re.findall(r"\bpid=(\d+)", line)}


def validate_port(listeners, port, allowed_pids):
    for line in listeners:
        if listener_port(line) != int(port):
            continue

        pids = listener_pids(line)

        if not allowed_pids or not pids or not pids <= allowed_pids:
            raise RuntimeError(
                f"TCP {port} is occupied by an unauthorized process"
            )


def main(plan, migrate, reserved=(), reserved_units=None):
    listeners = subprocess.check_output(
        ["ss", "-H", "-lntp"], text=True
    ).splitlines()

    for q in plan:
        units = [f"ibm-mq-prometheus@{q['name']}.service"]

        if migrate:
            units.append("ibm-mq-prometheus.service")

        allowed = set()
        for unit in units:
            allowed.update(unit_pids(unit))

        validate_port(listeners, q["port"], allowed)

    reserved_units = reserved_units or {}

    for port in reserved:
        unit = reserved_units.get(str(port))
        allowed = unit_pids(unit) if unit else set()
        validate_port(listeners, port, allowed)

    print("Requested ports available or owned by matching services")


if __name__ == "__main__":
    main(
        json.loads(sys.argv[1]),
        sys.argv[2] == "yes",
        json.loads(sys.argv[3]) if len(sys.argv) > 3 else [],
        json.loads(sys.argv[4]) if len(sys.argv) > 4 else {},
    )

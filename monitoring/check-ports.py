#!/usr/bin/env python3
"""Reject all listeners on requested ports except the matching exporter service."""
import json
import re
import subprocess
import sys

def main(plan, migrate, reserved=()):
    listeners = subprocess.check_output(["ss", "-H", "-lntp"], text=True).splitlines()
    for q in plan:
        units = [f"ibm-mq-prometheus@{q['name']}.service"]
        if migrate:
            units.append("ibm-mq-prometheus.service")
        allowed = set()
        for unit in units:
            pid = subprocess.check_output(["systemctl", "show", unit, "-p", "MainPID", "--value"], text=True).strip()
            if pid.isdigit() and int(pid) > 0:
                allowed.add(int(pid))
        for line in listeners:
            cols = line.split()
            if len(cols) < 5 or cols[3].rsplit(":", 1)[-1] != str(q["port"]):
                continue
            pids = {int(p) for p in re.findall(r"pid=(\d+)", line)}
            if not pids or not pids <= allowed:
                raise RuntimeError(f"TCP {q['port']} already used by another process")
    for port in reserved:
        for line in listeners:
            cols = line.split()
            if len(cols) >= 5 and cols[3].rsplit(\":\", 1)[-1] == str(port):
                raise RuntimeError(f\"TCP {port} is already occupied\")
    print(\"Requested ports available or owned by matching exporters\")

if __name__ == "__main__":
    main(json.loads(sys.argv[1]), sys.argv[2] == "yes", json.loads(sys.argv[3]) if len(sys.argv) > 3 else [])

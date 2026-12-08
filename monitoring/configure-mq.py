#!/usr/bin/env python3
"""Run only as mqm on the verified active. Add monitoring authorities, never revoke existing grants."""
import re
import subprocess
import sys
from pathlib import Path

mq, qm, group, manage, level = sys.argv[1:]
def run(name, *args, data=None, check=True):
    p = subprocess.run([str(Path(mq)/"bin"/name), *args], input=data, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
    if check and (p.returncode or re.search(r"AMQ\d{4}E:", p.stdout)):
        raise RuntimeError(f"{name} failed: {p.stdout}")
    return p

def active():
    header = run("dspmq", "-m", qm, "-o", "nativeha").stdout.splitlines()[0]
    if "ROLE(Active)" not in header or "QUORUM(3/3)" not in header:
        raise RuntimeError("Active role or full quorum changed; rerun monitoring playbook")

active()
changed = False
if manage == "yes":
    grants = [
        ("qmgr", None, ["connect", "inq", "dsp"]),
        ("queue", "SYSTEM.ADMIN.COMMAND.QUEUE", ["put", "inq", "dsp"]),
        ("queue", "SYSTEM.DEFAULT.MODEL.QUEUE", ["get", "put", "inq", "dsp"]),
        ("topic", "SYSTEM.ADMIN.TOPIC", ["sub"]),
        ("queue", "**", ["inq", "dsp"]),
        ("channel", "**", ["dsp"]),
        ("topic", "**", ["dsp"]),
    ]
    for kind, name, auth in grants:
        active()
        args = ["-m", qm, "-t", kind, "-g", group]
        if name:
            args += ["-n", name]
        got = run("dspmqaut", *args, check=False)
        existing = set(re.findall(r"(?m)^\s+([a-z]+)\s*$", got.stdout))
        missing = [a for a in auth if a not in existing] if got.returncode == 0 else auth
        if missing:
            run("setmqaut", *args, *["+" + a for a in missing])
            changed = True
if level != "OFF_SKIP":
    if level not in {"LOW", "MEDIUM", "HIGH"}:
        raise ValueError("Invalid online monitoring level")
    active()
    display = run("runmqsc", qm, data="DISPLAY QMGR MONQ MONCHL STATMQI\n").stdout
    cmds = [f"ALTER QMGR {key}({level})" for key in ("MONQ", "MONCHL")
            if f"{key}({level})" not in display]
    if cmds:
        active()
        result = run("runmqsc", qm, data="\n".join(cmds) + "\n").stdout
        if "All valid MQSC commands were processed." not in result:
            raise RuntimeError(result)
        changed = True
print("CHANGED" if changed else "UNCHANGED")

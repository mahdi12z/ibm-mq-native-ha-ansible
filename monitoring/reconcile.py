#!/usr/bin/env python3
"""Read only local HA state as mqm; root controls only the monitoring service."""
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEST = Path("/var/lib/ibm-mq-monitoring/textfile/ibm_mq_nativeha.prom")
UNIT = "ibm-mq-prometheus.service"

def parse(text, qm):
    lines = text.splitlines()
    header = next((line for line in lines if line.startswith("QMNAME(")), "")
    def fields(line):
        return dict(re.findall(r"([A-Z]+)\(([^)]*)\)", line))
    h = fields(header)
    if h.get("QMNAME") != qm or h.get("ROLE") not in {"Active","Replica"}:
        raise ValueError("Unknown local role")
    local = [fields(line) for line in lines if line.lstrip().startswith("INSTANCE(")]
    local = [x for x in local if x.get("INSTANCE") == h.get("INSTANCE")]
    if len(local) != 1 or local[0].get("ROLE") != h["ROLE"]:
        raise ValueError("Local instance missing or inconsistent")
    l = local[0]
    q = re.fullmatch(r"(\d+)/(\d+)", h.get("QUORUM",""))
    if not q or h.get("INSYNC") not in {"yes","no"} or not re.fullmatch(r"\d+",l.get("BACKLOG","")):
        raise ValueError("Incomplete native HA state")
    n, total = map(int,q.groups())
    if total != 3 or not 0 <= n <= total:
        raise ValueError("Unexpected group size")
    return {"active": int(h["ROLE"]=="Active"), "in_sync": int(h["INSYNC"]=="yes"),
            "quorum_members": n, "quorum_total": total, "backlog_bytes": int(l["BACKLOG"]),
            "normal": int(l.get("HASTATUS")=="Normal")}

def command(argv, timeout):
    return subprocess.run(argv, text=True, capture_output=True, timeout=timeout, check=True).stdout

def publish(values):
    with tempfile.NamedTemporaryFile(mode="w", dir=DEST.parent, prefix=".nativeha-", delete=False) as f:
        name=f.name
        try:
            for k,v in values.items():
                f.write(f"# TYPE mq_nativeha_{k} gauge\nmq_nativeha_{k} {v}\n")
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(),0o644)
        except BaseException:
            os.unlink(name)
            raise
    os.replace(name,DEST)

def main(mq,qm):
    try:
        raw = command(["/usr/sbin/runuser","-u","mqm","--",f"{mq}/bin/dspmq","-m",qm,"-o","nativeha","-x"],8)
        state=parse(raw,qm)
    except Exception as exc:
        publish({"collection_success":0,"last_collection_timestamp_seconds":int(time.time())})
        command(["/usr/bin/systemctl","--no-block","stop",UNIT],5)
        raise RuntimeError("Cannot establish local role") from exc
    state.update(collection_success=1,last_collection_timestamp_seconds=int(time.time()))
    publish(state)
    action="start" if state["active"] and state["quorum_members"] >= 2 else "stop"
    command(["/usr/bin/systemctl","--no-block",action,UNIT],5)

if __name__=="__main__":
    main(*sys.argv[1:])

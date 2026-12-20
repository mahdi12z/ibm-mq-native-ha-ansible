#!/usr/bin/env python3
"""Read only local HA state as mqm; root controls only the monitoring service."""
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TEXTDIR = Path("/var/lib/ibm-mq-monitoring/textfile")

def valid_qm(qm):
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", qm):
        raise ValueError("Invalid QM name")
    return qm

def parse(text, qm):
    lines = text.splitlines()
    headers = [line for line in lines if line.lstrip().startswith("QMNAME(")]
    if len(headers) != 1:
        raise ValueError("Ambiguous native HA state")
    header = headers[0]
    def fields(line):
        return dict(re.findall(r"([A-Z]+)\(([^)]*)\)", line))
    h = fields(header)
    if h.get("QMNAME") != qm or not h.get("INSTANCE") or h.get("ROLE") not in {"Active","Replica"}:
        raise ValueError("Unknown local role")
    local = [fields(line) for line in lines if line.lstrip().startswith("INSTANCE(")]
    local = [x for x in local if x.get("INSTANCE") == h.get("INSTANCE")]
    if len(local) != 1 or local[0].get("ROLE") != h["ROLE"]:
        raise ValueError("Local instance missing or inconsistent")
    l = local[0]
    q = re.fullmatch(r"(\d+)/(\d+)", h.get("QUORUM",""))
    if not q or h.get("INSYNC") not in {"yes","no"} or l.get("INSYNC") != h["INSYNC"] or not re.fullmatch(r"\d+",l.get("BACKLOG","")):
        raise ValueError("Incomplete native HA state")
    n, total = map(int,q.groups())
    if total != 3 or not 0 <= n <= total:
        raise ValueError("Unexpected group size")
    return {"active": int(h["ROLE"]=="Active"), "in_sync": int(h["INSYNC"]=="yes"),
            "quorum_members": n, "quorum_total": total, "backlog_kilobytes": int(l["BACKLOG"]),
            "normal": int(l.get("HASTATUS")=="Normal")}

def known_preempted(raw, status, qm):
    def first(text):
        rows = [dict(re.findall(r"([A-Z]+)\(([^)]*)\)", line)) for line in text.splitlines()
                if line.strip().startswith("QMNAME(")]
        return rows[0] if len(rows) == 1 else {}
    h, s = first(raw), first(status)
    return (h.get("QMNAME") == s.get("QMNAME") == qm and h.get("ROLE") == "Unknown"
            and h.get("QUORUM") == "0/3" and h.get("INSYNC") == "no"
            and s.get("STATUS") == "Ended preemptively")


def command(argv, timeout):
    return subprocess.run(argv, text=True, capture_output=True, timeout=timeout, check=True).stdout

def publish(qm, values):
    dest = TEXTDIR / f"ibm_mq_nativeha_{valid_qm(qm)}.prom"
    with tempfile.NamedTemporaryFile(mode="w", dir=dest.parent, prefix=".nativeha-", delete=False) as f:
        name=f.name
        try:
            boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            f.write(f"# boot_id {boot_id}\n")
            for k,v in values.items():
                f.write(f'# TYPE mq_nativeha_{k} gauge\nmq_nativeha_{k}{{qmgr="{qm}"}} {v}\n')
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(),0o644)
        except BaseException:
            os.unlink(name)
            raise
    os.replace(name,dest)

def desired_action(state):
    return ("start" if (state["active"] and state["quorum_members"] >= 2
                        and state["in_sync"] and state["normal"]) else "stop")

def main(mq,qm):
    unit = f"ibm-mq-prometheus@{valid_qm(qm)}.service"
    try:
        raw = command(["/usr/sbin/runuser","-u","mqm","--",f"{mq}/bin/dspmq","-m",qm,"-o","nativeha","-x"],8)
        try:
            state=parse(raw,qm)
        except ValueError:
            status=command(["/usr/sbin/runuser","-u","mqm","--",f"{mq}/bin/dspmq","-m",qm,"-o","status"],8)
            if not known_preempted(raw,status,qm):
                raise
            state={"active":0,"in_sync":0,"quorum_members":0,"quorum_total":3,
                   "normal":0}
        # Submit the exporter transition before advertising a successful collection.
        # --no-block acknowledges queueing, not exporter health; endpoint probes remain necessary.
        action=desired_action(state)
        command(["/usr/bin/systemctl","--no-block",action,unit],5)
        state.update(collection_success=1,last_collection_timestamp_seconds=int(time.time()))
        publish(qm, state)
    except Exception as exc:
        # Even if the failed sample cannot be written (e.g. disk full), attempt
        # to stop only this QM's exporter. No MQ instance is modified.
        try:
            publish(qm, {"collection_success":0,"last_collection_timestamp_seconds":int(time.time())})
        finally:
            command(["/usr/bin/systemctl","--no-block","stop",unit],5)
        raise RuntimeError("Cannot establish or reconcile local monitoring state") from exc

if __name__=="__main__":
    main(*sys.argv[1:])

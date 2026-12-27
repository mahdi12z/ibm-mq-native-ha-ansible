#!/usr/bin/env python3
"""Optional last PUT/GET metadata: no message reads, no MQ mutations."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import tempfile
import time
import urllib.request
from zoneinfo import ZoneInfo
QM = re.compile(r"[A-Z0-9_][A-Z0-9_.-]{0,47}")
FIELD = re.compile(r"(?<![A-Z0-9_])(QUEUE|LPUTDATE|LPUTTIME|LGETDATE|LGETTIME)\(([^\r\n)]*)\)")
def epoch(date, clock, zone, now):
    if not date.strip() or not clock.strip(): return None
    d = datetime.strptime(date.strip()+" "+clock.strip().replace(".",":"),"%Y-%m-%d %H:%M:%S")
    candidates = set()
    for fold in (0,1):
        aware=d.replace(tzinfo=zone,fold=fold)
        ts=int(aware.timestamp())
        if datetime.fromtimestamp(ts,zone).replace(tzinfo=None)==d: candidates.add(ts)
    if len(candidates)!=1: return None # ambiguous DST or nonexistent local time
    ts=candidates.pop()
    return ts if 0 < ts <= now+10 else None
def parse(text, zone, now):
    records={}; current=None
    for field,value in FIELD.findall(text):
        value=value.strip()
        if field=="QUEUE":
            if not value or len(value)>48 or value in records: raise ValueError("invalid or duplicate queue")
            records[value]={}; current=value
        elif current is not None:
            if field in records[current]: raise ValueError("duplicate field")
            records[current][field]=value
    result=[]
    for queue,fields in records.items():
        for op in ("PUT","GET"):
            if "L"+op+"DATE" not in fields or "L"+op+"TIME" not in fields: continue
            try: ts=epoch(fields["L"+op+"DATE"],fields["L"+op+"TIME"],zone,now)
            except ValueError: ts=None
            if ts is not None: result.append((queue,op.lower(),ts))
    return result
def discovery(port):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}/discovery",timeout=10) as r:
        raw=r.read(1024*1024+1)
    if len(raw)>1024*1024: raise ValueError("oversized discovery")
    arr=json.loads(raw)
    if not isinstance(arr,list): raise ValueError("invalid discovery")
    qms=set()
    for item in arr:
        labels=item["labels"]; q=labels["qmgr"]
        if not QM.fullmatch(q) or labels.get("role")!="Active": raise ValueError("invalid discovery label")
        qms.add(q)
    return sorted(qms)
def sample_label(value):
    return value.replace("\\","\\\\").replace('"','\\"').replace("\n","\\n")
def collect(states, query, zone, still_active, now):
    lines=["# TYPE mq_queue_last_put_timestamp_seconds gauge","# TYPE mq_queue_last_get_timestamp_seconds gauge","# TYPE mq_qstatus_collection_success gauge","# TYPE mq_qstatus_collection_timestamp_seconds gauge"]
    for qm in states:
        try:
            rows=parse(query(qm),zone,now)
            if not still_active(qm): continue
            for queue,op,ts in rows:
                lines.append(f'mq_queue_last_{op}_timestamp_seconds{{qmgr="{qm}",queue="{sample_label(queue)}"}} {ts}')
            success=1
        except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
            success=0
        lines.append(f'mq_qstatus_collection_success{{qmgr="{qm}"}} {success}')
        lines.append(f'mq_qstatus_collection_timestamp_seconds{{qmgr="{qm}"}} {now}')
    return lines
def atomic(path, lines):
    path=Path(path)
    if not path.is_absolute() or path.suffix!=".prom" or path.parent.is_symlink(): raise ValueError("use approved textfile path")
    fd,tmp=tempfile.mkstemp(prefix=".mq-qstatus-",dir=path.parent)
    try:
        with os.fdopen(fd,"w") as f:
            os.fchmod(f.fileno(),0o644); f.write("\n".join(lines)+"\n"); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--discovery-port",type=int,required=True)
    p.add_argument("--mq-bin",required=True)
    p.add_argument("--mq-user",required=True)
    p.add_argument("--timezone",required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--timeout",type=int,default=20)
    a=p.parse_args()
    if not 1024<=a.discovery_port<=65535 or not 1<=a.timeout<=120: raise SystemExit("invalid port or timeout")
    if pwd.getpwnam(a.mq_user).pw_uid==0 or not Path(a.mq_bin).is_absolute(): raise SystemExit("use approved non-root MQ command user and absolute bin")
    zone=ZoneInfo(a.timezone)
    def query(q):
        cmd=["runuser","-u",a.mq_user,"--",str(Path(a.mq_bin)/"runmqsc"),q]
        r=subprocess.run(cmd,input="DISPLAY QSTATUS(*) TYPE(QUEUE) LPUTDATE LPUTTIME LGETDATE LGETTIME\nEND\n",text=True,capture_output=True,timeout=a.timeout,env={**os.environ,"LANG":"C","LC_ALL":"C"})
        if r.returncode!=0: raise ValueError("MQSC failed")
        if len(r.stdout)>16*1024*1024: raise ValueError("MQSC output too large")
        return r.stdout
    try:
        qms=discovery(a.discovery_port)
        lines=collect(qms,query,zone,lambda q:q in discovery(a.discovery_port),int(time.time()))
        ok=1
    except (OSError,ValueError,TypeError,KeyError):
        lines=[];ok=0
    lines += ["# TYPE mq_qstatus_discovery_success gauge",f"mq_qstatus_discovery_success {ok}"]
    atomic(a.output,lines)
if __name__=="__main__": main()

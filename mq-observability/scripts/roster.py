#!/usr/bin/env python3
"""Independent expected MQ inventory. Publish from Ansible; serve on loopback."""
import argparse
import http.server
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
NAME = re.compile(r"[A-Za-z0-9_.-]+")
QM = re.compile(r"[A-Z0-9_][A-Z0-9_.-]{0,47}")
def validate(data):
    if not isinstance(data, dict) or set(data) != {"cluster", "nodes", "qmgrs", "generated_at"}:
        raise ValueError("invalid roster schema")
    if not isinstance(data["cluster"], str) or not NAME.fullmatch(data["cluster"]):
        raise ValueError("invalid cluster")
    for key, pattern in (("nodes", NAME), ("qmgrs", QM)):
        items = data[key]
        if not isinstance(items, list) or not all(isinstance(v, str) and pattern.fullmatch(v) for v in items) or len(items) != len(set(items)):
            raise ValueError("invalid roster " + key)
    if len(data["nodes"]) != 3:
        raise ValueError("expected three Native HA nodes")
    if not isinstance(data["generated_at"], int) or data["generated_at"] <= 0:
        raise ValueError("invalid generation time")
    return data

def from_inventory(inv, cluster):
    hosts = inv["mq_nodes"]["hosts"]
    hostvars = inv["_meta"]["hostvars"]
    if len(hosts) != 3: raise ValueError("expected exactly three MQ hosts")
    names = []
    for host in hosts:
        names.append(sorted(x["name"] for x in hostvars[host]["mq_queue_managers"]))
    if any(n != names[0] for n in names):
        raise ValueError("inconsistent MQ inventory across nodes")
    return validate({"cluster":cluster, "nodes":sorted(hosts), "qmgrs":names[0], "generated_at":int(time.time())})

def atomic_write(path, data):
    path = Path(path)
    if not path.is_absolute(): raise ValueError("absolute output required")
    fd, temp = tempfile.mkstemp(prefix=".mq-roster-",dir=path.parent)
    try:
        with os.fdopen(fd,"w") as f:
            os.fchmod(f.fileno(),0o600); json.dump(data,f,indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if os.path.exists(temp): os.unlink(temp)

def render(data):
    d=validate(data); c=d["cluster"]
    out=["# TYPE mq_roster_valid gauge","mq_roster_valid 1","# TYPE mq_roster_generated_timestamp_seconds gauge",f'mq_roster_generated_timestamp_seconds {d["generated_at"]}',
         "# TYPE mq_expected_node gauge"]
    out += [f'mq_expected_node{{cluster="{c}",node="{n}"}} 1' for n in d["nodes"]]
    out += ["# TYPE mq_expected_qmgr gauge"]
    out += [f'mq_expected_qmgr{{cluster="{c}",qmgr="{q}"}} 1' for q in d["qmgrs"]]
    return ("\n".join(out)+"\n").encode()

def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="action",required=True)
    pub=sub.add_parser("publish")
    pub.add_argument("--inventory",required=True)
    pub.add_argument("--monitoring",required=True)
    pub.add_argument("--output",required=True)
    pub.add_argument("--preserve-unchanged", action="store_true")
    serve=sub.add_parser("serve")
    serve.add_argument("--file",required=True)
    serve.add_argument("--port",required=True,type=int)
    args=p.parse_args()
    if args.action=="publish":
        import yaml
        inv=json.loads(subprocess.check_output(["ansible-inventory","-i",args.inventory,"--list"],text=True,timeout=60))
        cluster=yaml.safe_load(Path(args.monitoring).read_text())["monitoring_cluster"]
        data = from_inventory(inv,cluster)
        output = Path(args.output)
        if args.preserve_unchanged and output.exists():
            if output.is_symlink() or not output.is_file():
                raise ValueError("unsafe existing roster output")
            previous = validate(json.loads(output.read_text()))
            if all(previous[k] == data[k] for k in ("cluster", "nodes", "qmgrs")):
                print("Expected roster unchanged")
                return
        atomic_write(args.output,data)
        print("Expected roster published")
    else:
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path!="/metrics": self.send_error(404); return
                try: body=render(json.loads(Path(args.file).read_text()))
                except (OSError,ValueError,TypeError):
                    self.send_error(503,"Roster unavailable");return
                self.send_response(200);self.send_header("Content-Type","text/plain; version=0.0.4; charset=utf-8");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
            def log_message(self,*args): pass
        http.server.HTTPServer(("127.0.0.1",args.port),Handler).serve_forever()
if __name__=="__main__": main()

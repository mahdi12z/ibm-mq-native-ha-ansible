#!/usr/bin/env python3
"""Generate central federation config from the independent expected roster and private endpoint map."""
import argparse,json,re
from pathlib import Path
import yaml
from roster import validate
def generate(roster, endpoints, roster_port):
    r=validate(roster)
    if set(endpoints)!=set(r["nodes"]): raise ValueError("endpoint map must match roster nodes")
    if len(set(endpoints.values()))!=len(endpoints): raise ValueError("duplicate forwarding endpoints")
    for target in endpoints.values():
        if not isinstance(target,str) or not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}",target) or not 1<=int(target.split(":")[1])<=65535:
            raise ValueError("expected approved loopback tunnel endpoint")
    if not 1024<=roster_port<=65535 or f"127.0.0.1:{roster_port}" in endpoints.values(): raise ValueError("invalid roster port")
    return {"scrape_configs":[
        {"job_name":"mq-federate","honor_labels":True,"honor_timestamps":True,"metrics_path":"/federate","scrape_interval":"30s","scrape_timeout":"20s","params":{"match[]":['{job="'+j+'"}' for j in ("ibmmq","ibmmq-discovery","node","prometheus")]},
         "static_configs":[{"targets":[endpoints[n]],"labels":{"cluster":r["cluster"],"node":n}} for n in r["nodes"]]},
        {"job_name":"mq-roster","scrape_interval":"30s","static_configs":[{"targets":[f"127.0.0.1:{roster_port}"]}]}]}
def main():
    p=argparse.ArgumentParser();p.add_argument("--roster",required=True);p.add_argument("--endpoints",required=True);p.add_argument("--roster-port",type=int,required=True);p.add_argument("--output",required=True);a=p.parse_args()
    out=generate(json.loads(Path(a.roster).read_text()),yaml.safe_load(Path(a.endpoints).read_text()),a.roster_port)
    with Path(a.output).open("x") as f: yaml.safe_dump(out,f,sort_keys=False)
if __name__=="__main__": main()

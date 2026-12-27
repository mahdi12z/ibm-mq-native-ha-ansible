#!/usr/bin/env python3
"""Render dashboard datasource references for file provisioning."""
import argparse,json,re
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("--uid",required=True)
a=p.parse_args()
if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",a.uid): raise SystemExit("invalid datasource UID")
root=Path(__file__).resolve().parents[1]
out={}
for f in sorted(list((root/"mq-observability/dashboards").glob("*.json"))+list((root/"grafana/dashboards").glob("*.json"))):
    d=json.loads(f.read_text())
    d["templating"]["list"]=[v for v in d["templating"]["list"] if v["name"]!="DS_PROMETHEUS"]
    def replace(x):
        if isinstance(x,dict): return {k:replace(v) for k,v in x.items()}
        if isinstance(x,list): return [replace(v) for v in x]
        return x.replace("${DS_PROMETHEUS}",a.uid) if isinstance(x,str) else x
    if f.name in out: raise SystemExit("duplicate dashboard filename")
    out[f.name]=json.dumps(replace(d),ensure_ascii=False)
if not out: raise SystemExit("no dashboards")
print(json.dumps(out))

#!/usr/bin/env python3
"""Read-only central Prometheus acceptance checks. No external dependencies."""
import argparse,json,sys,urllib.parse,urllib.request
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--url",required=True)
    p.add_argument("--require-healthy",action="store_true")
    args=p.parse_args()
    base=args.url.rstrip("/")
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def query(expr):
        with opener.open(base+"/api/v1/query?"+urllib.parse.urlencode({"query":expr}),timeout=20) as f:
            d=json.load(f)
        if d["status"]!="success" or d["data"]["resultType"]!="vector": raise RuntimeError("query failed: "+expr)
        return d["data"]["result"]
    key=lambda row:(row["metric"]["cluster"],row["metric"]["qmgr"])
    source=query('mq:node_source_up')
    roster=query('mq:expected_qmgr')
    roster_health=query('mq_roster_valid{job="mq-roster"} == 1')
    states={key(r):int(float(r["value"][1])) for r in query('mq:qm_state')}
    expected={key(r) for r in roster}
    active=query('mq:qm_active'); live=query('mq:qm_exporter_live')
    labels={0:"NO_ACTIVE_OBSERVED",1:"ACTIVE_AND_SCRAPE_OK",2:"UNKNOWN",3:"ACTIVE_EXPORTER_MISSING",4:"MULTIPLE_ACTIVE",5:"PARTIAL_OBSERVATIONS"}
    output={"roster_ok":bool(roster_health),"nodes":[{"cluster":r["metric"]["cluster"],"node":r["metric"]["node"],"up":r["value"][1]} for r in source],
        "qmgrs":[{"cluster":c,"qmgr":q,"state":labels.get(states.get((c,q)),"MISSING"),"active":[r["metric"]["node"] for r in active if key(r)==(c,q)],"live_exporter":[r["metric"]["node"] for r in live if key(r)==(c,q)]} for c,q in sorted(expected)]}
    print(json.dumps(output,indent=2))
    if not roster_health or expected!=set(states): return 1
    if args.require_healthy and (not source or any(r["value"][1]!="1" for r in source) or any(x!=1 for x in states.values())):return 2
    return 0
if __name__=="__main__":sys.exit(main())

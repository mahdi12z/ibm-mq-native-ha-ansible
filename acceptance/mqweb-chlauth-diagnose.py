#!/usr/bin/env python3
"""Read-only, sanitized MQSC diagnosis; never alter channel security or print passwords."""
import argparse
import ipaddress
import json
import os
import re
import subprocess

def build_queries(qm,channel,source,user,peer=None,issuer=None):
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}",qm):
        raise ValueError("Invalid QM")
    if not re.fullmatch(r"[A-Z][A-Z0-9_.]{0,19}",channel):
        raise ValueError("Invalid channel")
    source=str(ipaddress.IPv4Address(source))
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,12}",user):
        raise ValueError("Invalid client identity")
    if (peer is None)!=(issuer is None):
        raise ValueError("Supply both observed peer and issuer DN, or neither")
    query=f"DISPLAY CHLAUTH('{channel}') MATCH(RUNCHECK) CLNTUSER('{user}') ADDRESS('{source}')"
    for field,value in (("SSLPEER",peer),("SSLCERTI",issuer)):
        if value is not None:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ,=_.@+-]{0,255}",value) or "=" not in value:
                raise ValueError("Unsupported DN syntax; use reviewed manual read-only MQSC")
            query+=f" {field}('{value}')"
    return ["DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL",
            f"DISPLAY CHANNEL('{channel}') CHLTYPE SSLCIPH SSLCAUTH MCAUSER",
            f"DISPLAY CHLAUTH('{channel}') ALL",query]

def summarize(output):
    codes=sorted(set(re.findall(r"\b(?:AMQ|MQWB|CWWK)\d{4}[A-Z]?\b",output)))
    # Exclude echoed commands and limit output to specific noncredential attributes.
    lines=[x for x in output.splitlines() if not re.match(r"^\s*\d+\s*:",x)]
    attrs=re.findall(r"\b(CHLAUTH|TYPE|USERSRC|MCAUSER|CHCKCLNT|SSLCAUTH|SSLCIPH|CONNAUTH)\(([A-Za-z0-9*_.-]{0,64})\)","\n".join(lines))
    return {"codes":codes,"attributes":[{"field":k,"value":v} for k,v in attrs],
            "privileged_mapping_observed":any(k=="MCAUSER" and v.lower() in {"mqm","root","*mqadmin"} for k,v in attrs)}

def run(argv,data=None):
    return subprocess.run(argv,input=data,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60,
        env={k:v for k,v in os.environ.items() if not k.startswith("MQ") and k not in ("LD_PRELOAD","LD_LIBRARY_PATH")} | {"LC_ALL":"C"})

def main():
    a=argparse.ArgumentParser()
    for flag in ("qm","channel","source-ip","client-user"):a.add_argument("--"+flag,required=True)
    a.add_argument("--peer-dn");a.add_argument("--issuer-dn")
    args=a.parse_args()
    queries=build_queries(args.qm,args.channel,args.source_ip,args.client_user,args.peer_dn,args.issuer_dn)
    status=run(["/opt/mqm/bin/dspmq","-m",args.qm,"-o","nativeha"])
    header=next((x for x in status.stdout.splitlines() if x.startswith("QMNAME(")),"")
    if status.returncode or "ROLE(Active)" not in header or "QUORUM(3/3)" not in header:
        raise ValueError("Run on the current synchronized Active")
    bad=False
    for index,q in enumerate(queries,1):
        p=run(["/opt/mqm/bin/runmqsc",args.qm],q+"\n")
        result=summarize(p.stdout);result.update(step=index,rc=p.returncode)
        print(json.dumps(result,sort_keys=True))
        bad|=p.returncode!=0
    print("Read-only diagnostics; correlate the actual mqweb connection and AMQ9776E logs. No security change made.")
    return 1 if bad else 0
if __name__=="__main__":
    try: raise SystemExit(main())
    except (ValueError,OSError,subprocess.SubprocessError) as exc: raise SystemExit("STOP: "+str(exc))

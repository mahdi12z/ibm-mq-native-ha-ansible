#!/usr/bin/env python3
"""Public application plan, external-CA verification and CCDT generation for exactly one new QM."""
import argparse
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import jsonschema
from cryptography import x509
from cryptography.x509.oid import NameOID
from add_qm_plan import load, plan, require
from pki_policy import read, fingerprint, spki, check_leaf, check_ca
from check_contract import fqdn
from remote_identity import RESERVED, configured

def remote_users(base):
    return configured(base["nodes"], base)

def object_name(name, maxlen):
    return (isinstance(name, str) and re.fullmatch(r"[A-Z][A-Z0-9_.]{0,"+str(maxlen-1)+r"}", name)
            and not name.startswith(("SYSTEM.", "AMQ.")))

def client_dns(base, config):
    """Explicit late endpoint overlay; never modify the signed Add-QM base."""
    nodes = base["nodes"]
    require(len(nodes) == 3, "Exactly three client DNS endpoints required")
    present = {n: h["mq_client_connection_host"] for n, h in nodes.items()
               if "mq_client_connection_host" in h}
    require(len(present) in (0, 3), "Partial inventory client DNS contract")
    if "client_endpoints" in config:
        mapping = config["client_endpoints"]
        require(isinstance(mapping, dict) and set(mapping) == set(nodes),
                "Explicit client DNS map must cover exactly the inventory nodes")
        require(not present or mapping == present, "Cannot override existing inventory client DNS")
    else:
        mapping = present
    require(set(mapping) == set(nodes) and all(fqdn(v) for v in mapping.values())
            and len(set(mapping.values())) == 3, "Explicit distinct client DNS on all three nodes required")
    return {n: mapping[n] for n in nodes}


def require_same_client_dns(base, app, web):
    require(client_dns(base, app) == client_dns(base, web),
            "Application and Web client DNS contracts differ")


def application_plan(base, config):
    keys = {"authorize_application","listener_name","channel_name","queues",
            "clients","server_ca_sha256","client_ca_sha256"}
    require(keys <= set(config) <= keys | {"client_endpoints", "reuse_existing_users", "authentication"}, "Invalid application config fields")
    require(type(config["authorize_application"]) is bool, "Explicit boolean approval required")
    require(object_name(config["listener_name"],48) and object_name(config["channel_name"],20),
            "Invalid listener or channel name")
    require(isinstance(config["queues"],list) and 1 <= len(config["queues"]) <= 100, "Invalid queue list")
    names=set()
    for q in config["queues"]:
        require(isinstance(q,dict) and set(q)=={"name","max_depth"}
                and object_name(q["name"],48) and q["name"] not in names
                and type(q["max_depth"]) is int and 1<=q["max_depth"]<=999999999,
                "Invalid or duplicate queue")
        names.add(q["name"])
    require(isinstance(config["clients"],list) and 1 <= len(config["clients"]) <= 100,"Invalid client list")
    users=set()
    blocked=RESERVED | set(remote_users(base).values())
    for u in config["clients"]:
        require(isinstance(u,dict) and set(u)=={"name","permissions"}
                and isinstance(u["name"],str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,11}",u["name"])
                and u["name"] not in blocked
                and u["name"] not in users,"Invalid or duplicate dedicated identity")
        users.add(u["name"])
        perms=u["permissions"]
        require(isinstance(perms,dict) and bool(perms) and set(perms)<=names,"Unknown or missing queue permission")
        for rights in perms.values():
            require(isinstance(rights,list) and bool(rights)
                    and all(isinstance(r,str) and r in {"put","get","browse","inq"} for r in rights)
                    and len(rights)==len(set(rights)), "Unsupported or duplicate queue authority")
    reuse = config.get("reuse_existing_users", [])
    require(isinstance(reuse, list) and all(isinstance(n, str) for n in reuse)
            and len(reuse) == len(set(reuse)) and set(reuse) <= users,
            "Reuse list must contain distinct approved application identities")
    auth=config.get("authentication","mtls")
    require(auth in ("mtls","os_password"),"Unsupported application authentication")
    if auth=="os_password":
        require(set(reuse)==users,"Password mode requires explicitly approved existing OS identities")
    for key in ("server_ca_sha256","client_ca_sha256"):
        require(isinstance(config[key],str) and re.fullmatch(r"[a-f0-9]{64}",config[key]),"Invalid CA pin")
    require(len({base["ca_sha256"],config["server_ca_sha256"],config["client_ca_sha256"]})==3,
            "Replication, application server and application client trust must be separate")
    client_dns(base, config)
    p={"base":base,"config":{k:v for k,v in config.items() if k!="authorize_application"},
       "state_dir":str(Path(base["state_dir"])/"application")}
    p["fingerprint"]=hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest()
    return p

def private_dir(path, create=False):
    if create:
        path.mkdir(mode=0o700,exist_ok=True)
    require(path.is_dir() and not path.is_symlink() and path.stat().st_uid==os.getuid()
            and path.stat().st_mode & 0o077==0,"Unsafe private application state")

def public_file(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid==os.getuid()
            and path.stat().st_mode & 0o022==0,"Unsafe public input file")
    return path

def exact_json(path,data):
    if path.exists() or path.is_symlink():
        require(public_file(path) and json.loads(path.read_text())==data,"Existing file differs; inspect, never overwrite")
    else:
        with path.open("x") as f:
            json.dump(data,f,indent=2,sort_keys=True)
            f.flush();os.fsync(f.fileno())

def validate_signed(p):
    state=Path(p["state_dir"]); signed=state/"signed"; private_dir(signed)
    now=datetime.now(timezone.utc)
    ca_server=read(public_file(signed/"server-ca.crt"))
    ca_client=read(public_file(signed/"client-ca.crt"))
    ca_repl=read(public_file(Path(p["base"]["state_dir"])/"signed"/"replication-ca.crt"))
    for ca,pin in ((ca_server,p["config"]["server_ca_sha256"]),
                   (ca_client,p["config"]["client_ca_sha256"]),(ca_repl,p["base"]["ca_sha256"])):
        check_ca(ca,now);require(fingerprint(ca)==pin,"CA fingerprint mismatch")
    keys={spki(ca_server),spki(ca_client),spki(ca_repl)}
    require(len(keys)==3,"CA key reuse")
    for node in p["base"]["nodes"]:
        repl=read(public_file(Path(p["base"]["state_dir"])/"signed"/(node+".crt")))
        require(spki(repl) not in keys,"Replication leaf key reused")
        keys.add(spki(repl))
    cn=ca_client.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    require(len(cn)==1 and len(ca_client.subject)==1
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,62}",cn[0].value),
            "This candidate requires a simple exact CN-only application client CA subject")
    p["client_issuer"]="CN="+cn[0].value
    pins={}
    for node,host in p["base"]["nodes"].items():
        leaf=read(public_file(signed/("server-"+node+".crt")))
        csr=x509.load_pem_x509_csr(public_file(state/"csr"/("server-"+node+".csr")).read_bytes())
        dns=client_dns(p["base"], p["config"])[node]
        check_leaf(leaf,ca_server,{"cn":dns,"dns":[dns],"ips":[],"eku":["serverAuth"]},now)
        require(csr.is_signature_valid and spki(csr)==spki(leaf),"Application server CSR mismatch")
        require(spki(leaf) not in keys,"Reused application key")
        keys.add(spki(leaf))
        pins[node]={"site-ca":fingerprint(ca_server),"client-ca":fingerprint(ca_client),
                    "qm-application":fingerprint(leaf)}
    for user in (p["config"]["clients"] if p["config"].get("authentication","mtls")=="mtls" else []):
        name=user["name"]
        leaf=read(public_file(signed/("client-"+name+".crt")))
        check_leaf(leaf,ca_client,{"cn":name,"dns":[],"ips":[],"eku":["clientAuth"]},now)
        require(len(leaf.subject)==1 and spki(leaf) not in keys,"Client subject or unique key mismatch")
        keys.add(spki(leaf))
    p["pins"]=pins

def ccdt(p):
    q=p["base"]["qm"]
    return {"channel":[{"name":p["config"]["channel_name"],"type":"clientConnection",
             "clientConnection":{"queueManager":q["name"],"connection":[
                {"host":dns,"port":q["listener_port"]}
                for dns in client_dns(p["base"], p["config"]).values()]},
             "transmissionSecurity":{"cipherSpecification":"ANY_TLS12"}}]}

def verify_schema(p, write=True):
    state=Path(p["state_dir"])
    schemas=[public_file(state/("ccdt-schema-"+n+".json")).read_bytes() for n in p["base"]["nodes"]]
    require(len({hashlib.sha256(x).hexdigest() for x in schemas})==1,"Installed CCDT schemas differ")
    data=ccdt(p)
    jsonschema.validate(data,json.loads(schemas[0]))
    if not write:
        require(public_file(state/"application.ccdt.json") and json.loads((state/"application.ccdt.json").read_text())==data,"Existing CCDT readback mismatch")
    else:
        exact_json(state/"application.ccdt.json",data)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=["plan","prepare","activate","verify"])
    parser.add_argument("inventory",type=Path)
    parser.add_argument("add",type=Path)
    parser.add_argument("application",type=Path)
    a=parser.parse_args()
    request=load(a.add); cfg=load(a.application)
    base=plan(load(a.inventory/"hosts.yml"),load(a.inventory/"group_vars/all/site.yml"),request)
    p=application_plan(base,cfg)
    if a.phase!="plan":
        require(request["authorize_add"] is True and cfg["authorize_application"] is True,
                "Explicit add and application approvals required")
        root=Path(base["state_dir"]);private_dir(root)
        require(json.loads(public_file(root/"add-plan.json").read_text())==base,"Original add checkpoint mismatch")
        state=Path(p["state_dir"]);private_dir(state,create=a.phase=="prepare")
        if a.phase in ("activate","verify"):
            require((state/"app-plan.json").is_file(),"Prepare first")
        exact_json(state/"app-plan.json",p)
        private_dir(state/"csr",create=a.phase=="prepare")
        if a.phase in ("activate","verify"):
            validate_signed(p);verify_schema(p,write=a.phase=="activate")
    # Runtime-only metadata: never change the persisted application fingerprint.
    p["remote_admin_identities"]=remote_users(base)
    print(json.dumps({"add_qm_plan":base,"app_plan":p,"app_phase":a.phase}))

if __name__=="__main__":
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit("STOP: "+str(exc))


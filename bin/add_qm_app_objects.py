#!/usr/bin/env python3
"""Configure only the new active QM; fail closed on unknown or partial state."""
import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

# The playbook embeds the same resolver for offline execution on MQ nodes.
# Direct CLI/test usage imports the sibling module instead.
if "runtime" not in globals():
    from remote_identity import runtime, RESERVED

MQ_BIN = None
DATA_ROOT = None
MQ_INSTALLATION = None

def require(ok,msg):
    if not ok: raise ValueError(msg)

def safe_object(value,limit):
    return isinstance(value,str) and re.fullmatch(r"[A-Z][A-Z0-9_.]{0,"+str(limit-1)+r"}",value) and not value.startswith(("SYSTEM.","AMQ."))

def validated(p):
    cfg=p["config"]; q=p["base"]["qm"]
    require(re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}",q["name"])
            and type(q["listener_port"]) is int and 1024<=q["listener_port"]<=65535,
            "Invalid QM or listener port")
    require(safe_object(cfg["channel_name"],20) and safe_object(cfg["listener_name"],48),"Invalid MQ object")
    queues=set()
    for entry in cfg["queues"]:
        require(safe_object(entry["name"],48) and entry["name"] not in queues
                and type(entry["max_depth"]) is int and 1<=entry["max_depth"]<=999999999,"Invalid queue")
        queues.add(entry["name"])
    auth=cfg.get("authentication","mtls")
    require(auth in {"mtls","os_password"},"Unsupported authentication mode")
    if auth=="os_password":
        require(set(cfg.get("reuse_existing_users",[]))=={u["name"] for u in cfg["clients"]},
                "Password identities must be explicitly reused")
    identities=runtime(p)
    blocked=RESERVED|set(identities.values())
    users=set()
    for user in cfg["clients"]:
        name=user["name"]
        require(re.fullmatch(r"[a-z][a-z0-9_-]{0,11}",name)
                and name not in users|blocked
                and user["permissions"] and set(user["permissions"])<=queues,"Invalid identity")
        users.add(name)
        require(all(rights and set(rights)<={"put","get","browse","inq"} for rights in user["permissions"].values()),
                "Invalid OAM grant")
    require(queues and users and re.fullmatch(r"CN=[A-Za-z0-9][A-Za-z0-9 ._-]{0,62}",p["client_issuer"]),
            "Missing queue, identity or approved issuer")
    return cfg,q

def commands(p, qm_dir):
    cfg,q=validated(p); channel=cfg["channel_name"]; listener=cfg["listener_name"]
    directory = Path(qm_dir)
    require(directory.is_absolute() and directory.resolve() == directory,
            "Invalid discovered queue manager data directory")
    repo=str(directory/"ssl"/"application"/"keystore")
    # Deny unspecified and default admin channels, then allow only approved certificate DN+issuer.
    deny_names=["*","SYSTEM.*","SYSTEM.ADMIN.SVRCONN","SYSTEM.DEF.SVRCONN",channel]
    password_mode=cfg.get("authentication","mtls")=="os_password"
    tls_client_auth="OPTIONAL" if password_mode else "REQUIRED"
    out=[f"ALTER QMGR CHLAUTH(ENABLED) SSLKEYR('{repo}') CERTLABL('qm-application')",
         f"DEFINE CHANNEL('{channel}') CHLTYPE(SVRCONN) TRPTYPE(TCP) SSLCIPH('ANY_TLS12') SSLCAUTH({tls_client_auth}) MCAUSER('nobody')"]
    out += [f"SET CHLAUTH('{name}') TYPE(ADDRESSMAP) ADDRESS('*') USERSRC(NOACCESS) ACTION(REPLACE)" for name in deny_names]
    for user in cfg["clients"]:
        name=user["name"]
        if password_mode:
            out += [f"SET CHLAUTH('{channel}') TYPE(USERMAP) CLNTUSER('{name}') USERSRC(MAP) MCAUSER('{name}') CHCKCLNT(REQUIRED) ACTION(ADD)"]
        else:
            out += [f"SET CHLAUTH('{channel}') TYPE(SSLPEERMAP) SSLPEER('CN={name}') SSLCERTI('{p['client_issuer']}') USERSRC(MAP) MCAUSER('{name}') CHCKCLNT(ASQMGR) ACTION(ADD)"]
    out += [f"DEFINE QLOCAL('{x['name']}') DEFPSIST(YES) MAXDEPTH({x['max_depth']})" for x in cfg["queues"]]
    out += [f"DEFINE LISTENER('{listener}') TRPTYPE(TCP) PORT({q['listener_port']}) CONTROL(MANUAL)"]
    return out

def run(name,*args,data=None):
    require(MQ_BIN is not None, "MQ binary directory was not supplied by inventory")
    r=subprocess.run([str(MQ_BIN/name),*args],input=data,text=True,
                     stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60,
                     env={k:v for k,v in os.environ.items() if not k.startswith('MQ') and k not in ('LD_PRELOAD','LD_LIBRARY_PATH')} | {'LC_ALL':'C'})
    if r.returncode or re.search(r"\bAMQ\d{4}E\b",r.stdout):
        codes = sorted(set(re.findall(r"\bAMQ\d{4}[A-Z]\b", r.stdout)))
        raise RuntimeError(
            f"{name} failed: rc={r.returncode}; "
            f"vendor_codes={','.join(codes) or 'none'}"
        )
    return r.stdout

def active(qm,local):
    raw=run("dspmq","-m",qm,"-o","nativeha","-x")
    first=next((x for x in raw.splitlines() if x.startswith("QMNAME(")),"")
    require(f"QMNAME({qm})" in first and f"INSTANCE({local})" in first and
            "ROLE(Active)" in first and "QUORUM(3/3)" in first and "INSYNC(yes)" in first and
            raw.count("BACKLOG(0)")==3 and raw.count("HASTATUS(Normal)")==3,
            "Selected node is no longer the synchronized Active")

def mqsc(qm,local,command):
    active(qm,local)
    output=run("runmqsc",qm,data=command+"\n")
    require("All valid MQSC commands were processed." in output and
            not re.search(r"\b(?:AMQ8405|AMQ8426)\b",output),"MQSC not fully successful")
    return "\n".join(line for line in output.splitlines() if not re.match(r"^\s*\d+\s*:",line))

def fields(text):
    pairs=re.findall(r"([A-Z]+)\(([^)]*)\)",text)
    require(len(pairs)==len(dict(pairs)),
            "Duplicate MQ readback field")
    return dict(pairs)

def require_attrs(text,expected):
    got=fields(text)
    require(all(got.get(k)==str(v) for k,v in expected.items()),"MQSC readback mismatch")

def check_conn_auth(qm,local):
    raw=mqsc(qm,local,"DISPLAY QMGR CONNAUTH")
    auth=fields(raw).get("CONNAUTH","")
    require(re.fullmatch(r"[A-Za-z0-9_.-]{1,48}",auth),"Unrecognized CONNAUTH; do not weaken")
    info=fields(mqsc(qm,local,f"DISPLAY AUTHINFO('{auth}') AUTHTYPE CHCKCLNT"))
    require(info.get("AUTHTYPE")=="IDPWOS" and info.get("CHCKCLNT") in {"OPTIONAL","REQDADM"},
            "Existing authentication policy is not compatible with certificate-only nonprivileged client; no weakening")

def check_auth(p,local):
    cfg,q=validated(p); qm=q["name"]
    if cfg.get("authentication","mtls")!="os_password":
        return check_conn_auth(qm,local)
    auth=fields(mqsc(qm,local,"DISPLAY QMGR CONNAUTH")).get("CONNAUTH","")
    require(re.fullmatch(r"[A-Za-z0-9_.-]{1,48}",auth),"Unrecognized CONNAUTH")
    info=fields(mqsc(qm,local,f"DISPLAY AUTHINFO('{auth}') AUTHTYPE CHCKCLNT ADOPTCTX"))
    require(info.get("AUTHTYPE")=="IDPWOS" and info.get("ADOPTCTX")=="YES"
            and info.get("CHCKCLNT") in {"OPTIONAL","REQDADM"},
            "Password mode requires IDPWOS and ADOPTCTX(YES); no global policy changes")
    # Require an explicit on-disk setting. Operators must also verify it is effective
    # after any required QM restart in a qualified change window.
    ini=qm_data_dir(qm)/"qm.ini"
    require(ini.is_file() and not ini.is_symlink(),"Missing or unsafe qm.ini")
    sections=re.split(r"(?m)^([A-Za-z][A-Za-z0-9]*):\s*(?:#.*)?$",ini.read_text())
    channels=[sections[i+1] for i in range(1,len(sections)-1,2) if sections[i].lower()=="channels"]
    require(len(channels)==1,"Require one Channels stanza")
    values=re.findall(r"(?im)^\s*ChlauthEarlyAdopt\s*=\s*([^#\s]+)\s*(?:#.*)?$",channels[0])
    require(values==["Y"],"Password mode requires explicit ChlauthEarlyAdopt=Y; review effective settings")

def check_fresh(qm,local):
    for query,key in (("DISPLAY CHANNEL(*) CHLTYPE","CHANNEL"),
                      ("DISPLAY LISTENER(*) TRPTYPE","LISTENER")):
        values=re.findall(r"\b"+key+r"\(([^)]*)\)",mqsc(qm,local,query))
        require(values and all(n.startswith("SYSTEM.") for n in values),
                "Existing non-system object or unknown object list; no implicit adoption")

    # The approved local monitoring exporter can have temporary model reply queues.
    raw=mqsc(qm,local,"DISPLAY QLOCAL(*) DEFTYPE")
    rows=[fields("QUEUE("+x) for x in raw.split("QUEUE(")[1:]]
    require(rows and all(r.get("QUEUE","").startswith("SYSTEM.") or
                         (r.get("QUEUE","").startswith("AMQ.") and r.get("DEFTYPE")=="TEMPDYN")
                         for r in rows),"Existing non-system queue; no implicit adoption")
    # Fresh system defaults only. Refuse pre-existing custom channel authority records.
    raw=mqsc(qm,local,"DISPLAY CHLAUTH(*) ALL")
    rows=[fields("CHLAUTH("+x) for x in raw.split("CHLAUTH(")[1:]]
    require(rows and all(r.get("CHLAUTH") in {"*","SYSTEM.*","SYSTEM.ADMIN.SVRCONN","SYSTEM.DEF.SVRCONN"}
                         and r.get("TYPE") in {"ADDRESSMAP","BLOCKUSER","BLOCKADDR"} for r in rows),
            "Unexpected existing CHLAUTH records")


def auth_args(qm,user,queue=None):
    args=["-m",qm,"-t","queue" if queue else "qmgr","-g",user]
    if queue: args += ["-n",queue]
    return args

def grant_or_verify(p,local,apply):
    cfg,q=validated(p);qm=q["name"]
    for user in cfg["clients"]:
        name=user["name"]
        entries=[(None,["connect","inq"])]+list(user["permissions"].items())
        for queue,rights in entries:
            active(qm,local)
            args=auth_args(qm,name,queue)
            if apply: run("setmqaut",*args,*["+"+x for x in rights])
            principal=list(args)
            principal[principal.index("-g")]="-p"
            for identity_args in (args,principal):
                active(qm,local)
                readback=run("dspmqaut",*identity_args)
                require("following authorizations" in readback.lower(),
                        "Unknown OAM readback")
                got=set(re.findall(r"(?m)^\s+([a-z]+)\s*$",readback))
                require(got==set(rights),
                        "OAM readback differs from explicit least privilege")

def verify(p,local,control):
    cfg,q=validated(p);qm=q["name"];channel=cfg["channel_name"];listener=cfg["listener_name"]
    check_auth(p,local)
    expected_key_repo = str(qm_data_dir(qm)/"ssl"/"application"/"keystore")
    require_attrs(mqsc(qm,local,"DISPLAY QMGR CHLAUTH SSLKEYR CERTLABL"),
                  {"CHLAUTH":"ENABLED","SSLKEYR":expected_key_repo,
                   "CERTLABL":"qm-application"})
    require_attrs(mqsc(qm,local,f"DISPLAY CHANNEL('{channel}') CHLTYPE TRPTYPE SSLCIPH SSLCAUTH MCAUSER"),
                  {"CHANNEL":channel,"CHLTYPE":"SVRCONN","TRPTYPE":"TCP","SSLCIPH":"ANY_TLS12",
                   "SSLCAUTH":("OPTIONAL" if cfg.get("authentication","mtls")=="os_password" else "REQUIRED"),"MCAUSER":"nobody"})
    # Read exact rule sets. Unexpected mappings are a stop condition.
    for name in ("*","SYSTEM.*","SYSTEM.ADMIN.SVRCONN","SYSTEM.DEF.SVRCONN",channel):
        text=mqsc(qm,local,f"DISPLAY CHLAUTH('{name}') ALL")
        records=[fields("CHLAUTH("+x) for x in text.split("CHLAUTH(")[1:]]
        exact=[r for r in records if r.get("CHLAUTH")==name]
        require(any(r.get("TYPE")=="ADDRESSMAP" and r.get("ADDRESS")=="*" and r.get("USERSRC")=="NOACCESS"
                    for r in exact),"Missing explicit deny rule")
        if name==channel:
            password_mode=cfg.get("authentication","mtls")=="os_password"
            map_type="USERMAP" if password_mode else "SSLPEERMAP"
            maps=[r for r in exact if r.get("TYPE")==map_type]
            require(len(maps)==len(cfg["clients"]),"Unexpected mapping count")
            for u in cfg["clients"]:
                expected={"USERSRC":"MAP","MCAUSER":u["name"],
                          "CHCKCLNT":"REQUIRED" if password_mode else "ASQMGR"}
                if password_mode:
                    expected["CLNTUSER"]=u["name"]
                else:
                    expected.update(SSLPEER="CN="+u["name"],SSLCERTI=p["client_issuer"])
                require(sum(all(r.get(k)==v for k,v in expected.items()) for r in maps)==1,"Identity mapping readback mismatch")
            require(all(r.get("TYPE") in {map_type,"ADDRESSMAP","BLOCKUSER"} for r in exact)
                    and all(r.get("USERSRC")=="NOACCESS" for r in exact if r.get("TYPE")=="ADDRESSMAP"),
                    "Unexpected application channel allow rule")
    for qdef in cfg["queues"]:
        require_attrs(mqsc(qm,local,f"DISPLAY QLOCAL('{qdef['name']}') DEFPSIST MAXDEPTH"),
                      {"QUEUE":qdef["name"],"DEFPSIST":"YES","MAXDEPTH":qdef["max_depth"]})
    require_attrs(mqsc(qm,local,f"DISPLAY LISTENER('{listener}') TRPTYPE PORT CONTROL"),
                  {"LISTENER":listener,"TRPTYPE":"TCP","PORT":q["listener_port"],"CONTROL":control})
    grant_or_verify(p,local,False)

def running(p,local):
    cfg,q=validated(p);listener=cfg["listener_name"]
    require_attrs(mqsc(q["name"],local,f"DISPLAY LSSTATUS('{listener}') STATUS PORT CONTROL TRPTYPE"),
                  {"LISTENER":listener,"STATUS":"RUNNING","PORT":q["listener_port"],
                   "CONTROL":"QMGR","TRPTYPE":"TCP"})

def verify_recovery_chlauth(p,local):
    cfg,q=validated(p)
    channel=cfg["channel_name"]
    raw=mqsc(q["name"],local,"DISPLAY CHLAUTH(*) ALL")
    records=[fields("CHLAUTH("+x)
             for x in raw.split("CHLAUTH(")[1:]]

    deny_names={"*","SYSTEM.*","SYSTEM.ADMIN.SVRCONN",
                "SYSTEM.DEF.SVRCONN",channel}

    denies=[r for r in records if r.get("TYPE")=="ADDRESSMAP"]
    password_mode=cfg.get("authentication","mtls")=="os_password"
    maps=[r for r in records if r.get("TYPE")==("USERMAP" if password_mode else "SSLPEERMAP")]
    blocks=[r for r in records if r.get("TYPE")=="BLOCKUSER"]

    require(len(records)==len(denies)+len(maps)+len(blocks),
            "Unexpected CHLAUTH record type")

    require(len(denies)==len(deny_names)
            and {r.get("CHLAUTH") for r in denies}==deny_names
            and all(r.get("ADDRESS")=="*"
                    and r.get("USERSRC")=="NOACCESS"
                    and r.get("WARN")=="NO"
                    for r in denies),
            "Unexpected CHLAUTH deny rules")

    require(len(blocks)==1
            and blocks[0].get("CHLAUTH")=="*"
            and blocks[0].get("WARN")=="NO"
            and "*MQADMIN" in blocks[0].get("USERLIST","").split(","),
            "Unsafe privileged-user block")

    require(len(maps)==len(cfg["clients"]),
            "Unexpected certificate mapping count")

    for user in cfg["clients"]:
        name=user["name"]
        expected={"CHLAUTH":channel,"USERSRC":"MAP","MCAUSER":name,
                  "CHCKCLNT":"REQUIRED" if password_mode else "ASQMGR","ADDRESS":" "}
        if password_mode:
            expected["CLNTUSER"]=name
        else:
            expected.update(SSLPEER="CN="+name,SSLCERTI=p["client_issuer"])
        # IBM MQ represents an unrestricted SSLPEERMAP address
        # as blank; accept the equivalent wildcard representation.
        for record in maps:
            if record.get("ADDRESS", "").strip() == "*":
                record["ADDRESS"] = " "
            elif "ADDRESS" in record and not record["ADDRESS"].strip():
                record["ADDRESS"] = " "
        require(sum(all(r.get(k)==v for k,v in expected.items())
                    for r in maps)==1,
                "Unexpected certificate mapping")


def recover_existing(p,local):
    cfg,q=validated(p)
    qm=q["name"]
    active(qm,local)

    # Recovery requires existing ownership and TLS checkpoints.
    app_dir=qm_data_dir(qm)/"ssl"/"application"
    require(app_dir.is_dir() and not app_dir.is_symlink(),
            "Invalid recovery directory")

    for name in (".app-prepared",".app-tls"):
        marker=app_dir/name
        require(marker.is_file() and not marker.is_symlink(),
                "Missing or unsafe recovery checkpoint")
        require(marker.stat().st_uid==os.getuid()
                and marker.stat().st_mode & 0o077==0,
                "Unsafe recovery checkpoint ownership or permissions")

    require((app_dir/".app-prepared").read_text().strip()==p["fingerprint"],
            "Recovery preparation fingerprint mismatch")

    tls=json.loads((app_dir/".app-tls").read_text())
    require(tls=={"plan":p["fingerprint"],"pins":p["pins"][local]},
            "Recovery TLS checkpoint mismatch")

    verify(p,local,"MANUAL")
    verify_recovery_chlauth(p,local)

    expected = {
        "CHANNEL": {cfg["channel_name"]},
        "LISTENER": {cfg["listener_name"]},
        "QUEUE": {entry["name"] for entry in cfg["queues"]},
    }

    for query,key in (
        ("DISPLAY CHANNEL(*) CHLTYPE","CHANNEL"),
        ("DISPLAY LISTENER(*) TRPTYPE","LISTENER"),
        ("DISPLAY QLOCAL(*) DEFTYPE","QUEUE"),
    ):
        raw=mqsc(qm,local,query)
        rows=[fields(key+"("+x) for x in raw.split(key+"(")[1:]]
        actual=set()
        for row in rows:
            name=row.get(key,"")
            if name.startswith("SYSTEM."):
                continue
            if key=="QUEUE" and name.startswith("AMQ.") and row.get("DEFTYPE")=="TEMPDYN":
                continue
            actual.add(name)
        require(actual==expected[key],
                "Recovery object inventory mismatch: "+key)


def validate_runtime_paths(mq_bin_value, data_root_value, installation):
    mq_bin = Path(mq_bin_value)
    data_root = Path(data_root_value)
    require(mq_bin.is_absolute() and mq_bin != Path("/") and not mq_bin.is_symlink()
            and mq_bin.resolve() == mq_bin and mq_bin.is_dir(),
            "Invalid inventory MQ binary directory")
    require(data_root.is_absolute() and data_root != Path("/") and not data_root.is_symlink()
            and data_root.resolve() == data_root and data_root.is_dir(),
            "Invalid inventory MQ data root")
    require(isinstance(installation, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", installation)
            and installation not in {".", ".."}, "Invalid registered MQ installation name")
    return mq_bin, data_root, installation


def verify_registered_installation():
    require(MQ_BIN is not None and MQ_INSTALLATION is not None,
            "MQ installation context was not supplied by inventory")
    raw = run("dspmqinst")
    records = []
    current = {}
    for line in raw.splitlines():
        match = re.fullmatch(r"\s*(InstName|InstPath|State):\s*(.*?)\s*", line)
        if not match:
            continue
        key, value = match.groups()
        if key == "InstName" and current:
            records.append(current)
            current = {}
        require(key not in current, "Duplicate dspmqinst field: " + key)
        current[key] = value.strip()
    if current:
        records.append(current)
    expected_path = str(MQ_BIN.parent)
    matches = [item for item in records
               if item.get("InstName") == MQ_INSTALLATION
               and item.get("InstPath") == expected_path
               and item.get("State") == "Available"]
    require(len(matches) == 1,
            "Registered IBM MQ installation name/path does not match inventory")


def qm_data_dir(qm):
    require(MQ_BIN is not None and DATA_ROOT is not None and MQ_INSTALLATION is not None,
            "MQ installation context was not supplied by inventory")
    raw = run("dspmqinf", qm)
    values = {}
    for line in raw.splitlines():
        match = re.fullmatch(r"\s*(Name|Directory|Prefix|InstallationName)=([^\r\n]+)\s*", line)
        if match:
            key, value = match.groups()
            require(key not in values, "Duplicate dspmqinf field: " + key)
            values[key] = value.strip()
    require(set(values) == {"Name", "Directory", "Prefix", "InstallationName"}
            and values["Name"] == qm
            and values["InstallationName"] == MQ_INSTALLATION,
            "Queue manager registration differs from the approved MQ installation")
    prefix = Path(values["Prefix"])
    directory = values["Directory"]
    require(prefix.is_absolute() and prefix.resolve() == prefix and prefix == DATA_ROOT
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", directory)
            and directory not in {".", ".."},
            "Queue manager Prefix/Directory differs from the approved inventory data root")
    result = prefix / "qmgrs" / directory
    require(result.is_dir() and not result.is_symlink() and result.resolve() == result,
            "Registered queue manager data directory is missing or unsafe")
    return result


def configure(p,local,mode,mq_bin_value,data_root_value,installation):
    global MQ_BIN, DATA_ROOT, MQ_INSTALLATION
    MQ_BIN, DATA_ROOT, MQ_INSTALLATION = validate_runtime_paths(
        mq_bin_value, data_root_value, installation
    )
    verify_registered_installation()
    cfg,q=validated(p);qm=q["name"];listener=cfg["listener_name"]
    require(local in p["base"]["nodes"],"Unknown node")
    if mode=="verify":
        verify(p,local,"QMGR");running(p,local)
        print("UNCHANGED: application readback verified");return
    require(mode in {"apply","recover"},"Invalid application operation")
    active(qm,local);check_auth(p,local)
    if mode=="recover":
        recover_existing(p,local)
        print("RECOVERY: Existing application objects verified")
    else:
        check_fresh(qm,local)
        for statement in commands(p, qm_data_dir(qm)): mqsc(qm,local,statement)
        grant_or_verify(p,local,True)
    verify(p,local,"MANUAL")
    mqsc(qm,local,"REFRESH SECURITY TYPE(SSL)")
    try:
        # Only now permit startup, including after future role changes.
        mqsc(qm,local,f"ALTER LISTENER('{listener}') TRPTYPE(TCP) CONTROL(QMGR)")
        mqsc(qm,local,f"START LISTENER('{listener}')")
        for attempt in range(15):
            try: running(p,local);break
            except (ValueError,RuntimeError):
                if attempt==14: raise
                time.sleep(2)
        verify(p,local,"QMGR")
    except Exception as original:
        rollback_errors=[]
        for statement in (
            f"ALTER LISTENER('{listener}') TRPTYPE(TCP) CONTROL(MANUAL)",
            f"STOP LISTENER('{listener}')",
        ):
            try:
                mqsc(qm,local,statement)
            except Exception as exc:
                rollback_errors.append(type(exc).__name__+" "+str(exc))
        if rollback_errors:
            raise RuntimeError(
                "Activation failed; listener rollback incomplete: "
                + "; ".join(rollback_errors)
            ) from original
        raise
    print("CHANGED: new application listener and security configured")

if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("plan");a.add_argument("node");a.add_argument("mode",choices=["apply","verify","recover"])
    a.add_argument("--mq-bin", required=True)
    a.add_argument("--mq-data-root", required=True)
    a.add_argument("--mq-installation", required=True)
    args=a.parse_args()
    try: configure(json.loads(args.plan),args.node,args.mode,args.mq_bin,args.mq_data_root,args.mq_installation)
    except Exception as exc: raise SystemExit("STOP: "+str(exc))


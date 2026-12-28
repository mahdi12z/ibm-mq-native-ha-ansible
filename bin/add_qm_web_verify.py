#!/usr/bin/env python3
"""Web preflight and explicitly authorized additive security enrollment."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import ssl
import subprocess
import sys
import tempfile

# Inline preflight embeds the resolver; installed reconciliation imports it.
if "runtime" not in globals():
    from remote_identity import runtime

MQ = None  # Set only from the validated inventory supplied by the playbook.
STAGE = "input"
SAFE_FAILURE = "validation"


class VendorFailure(ValueError):
    """Report only a numeric return code and recognized MQ message IDs."""
    def __init__(self, returncode, output):
        global SAFE_FAILURE
        ids = sorted(set(re.findall(rb"\bAMQ[0-9]{4}[EWI]\b", output)))
        codes = "_".join(x.decode("ascii").lower() for x in ids[:3])
        rc = str(returncode) if 0 <= returncode <= 255 else "signal"
        SAFE_FAILURE = "vendor_rc_" + rc + ("_" + codes if codes else "")
        super().__init__("MQ command failed")


# Fixed labels only. Never emit MQ output, arguments or credentials.
VALIDATION_REASONS = {
    "Unknown OAM readback": "oam_readback_format",
    "OAM dump failed": "oam_dump_failed",
    "Unknown OAM dump": "oam_dump_format",
    "Unexpected OAM record layout": "oam_record_layout",
    "Generic or unexpected OAM profile": "oam_profile_mismatch",
    "Unexpected OAM entity": "oam_entity_mismatch",
    "Unknown OAM authority record": "oam_rights_format",
    "Explicit deny or empty authority requires review": "oam_explicit_deny",
    "Unexpected queue class authority": "oam_class_rights",
    "Unverified queue class create authority": "oam_class_unverified",
    "Web identity must have its own sole primary group": "oam_group_identity",
}


def require(ok, msg):
    global SAFE_FAILURE
    if not ok:
        if msg in VALIDATION_REASONS:
            SAFE_FAILURE = VALIDATION_REASONS[msg]
        raise ValueError(msg)


def run(argv, data=None, extra_env=None, timeout=60):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("MQ") and k not in ("LD_PRELOAD", "LD_LIBRARY_PATH")}
    env.update({"LC_ALL": "C", **(extra_env or {})})
    result = subprocess.run([str(x) for x in argv], input=data, capture_output=True,
                            timeout=timeout, env=env)
    if result.returncode != 0:
        raise VendorFailure(result.returncode, result.stdout + result.stderr)
    return result.stdout


def verify_properties(output, keyfile):
    props = {}
    for line in output.splitlines():
        # -c is documented to emit setmqweb property commands; reject ambiguous formats.
        if not line.strip().startswith("setmqweb properties"):
            continue
        tokens = shlex.split(line)
        if len(tokens) != 6 or tokens[:3] != ["setmqweb", "properties", "-k"] or tokens[4] != "-v":
            continue
        props.setdefault(tokens[3], []).append(tokens[5])
    require(props.get("remoteKeyfile") == [keyfile],
            "Configured remoteKeyfile mismatch; never rewrite a shared key")
    require(props.get("mqConsoleRemoteSupportEnabled") == ["true"],
            "Remote console support must already be enabled")


def private_file(path):
    require(path.is_file() and not path.is_symlink() and path.resolve() == path and
            path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0,
            "Missing or unsafe private input: " + path.name)
    return path


def pin(data, expected):
    require(hashlib.sha256(data).hexdigest() == expected, "Public certificate pin mismatch")


def verify_jks(directory, password, cfg, node):
    global STAGE
    STAGE = "jks_directory"
    require(directory.is_dir() and not directory.is_symlink() and directory.resolve() == directory
            and directory.stat().st_uid == os.getuid() and directory.stat().st_mode & 0o077 == 0,
            "Unsafe remote-console directory")
    for store, labels in (("client.jks", {"remote-console": "PrivateKeyEntry", "site-ca": "trustedCertEntry"}),
                          ("trust.jks", {"server-ca": "trustedCertEntry"})):
        STAGE = "jks_file"
        path = private_file(directory / store)
        env = {"FOURVM_JKS": password}
        base = [MQ / "runmqktool", "-keystore", path, "-storepass:env", "FOURVM_JKS"]
        STAGE = "jks_list"
        listing = run([base[0], "-list", *base[1:]], extra_env=env).decode("utf-8")
        STAGE = "jks_aliases"
        entries = re.findall(r"(?m)^([^,\r\n]+),[^\r\n]*?,\s*(PrivateKeyEntry|trustedCertEntry),?\s*$", listing)
        require(len(entries) == len(labels) and dict(entries) == labels,
                "Unexpected JKS aliases or unapproved key/trust entries")
        for label in labels:
            STAGE = "jks_export"
            der = run([base[0], "-exportcert", "-alias", label, *base[1:]], extra_env=env)
            if label == "remote-console":
                expected = cfg["node_client_sha256"][node]
            elif label == "site-ca":
                expected = cfg["remote_ca_sha256"]
            else:
                expected = cfg["server_ca_sha256"]
            STAGE = "jks_pin"
            pin(der, expected)
            STAGE = "jks_expiry"
            run(["openssl", "x509", "-inform", "DER", "-checkend", "2592000", "-noout"], data=der)
            if label == "remote-console":
                client = der
            elif label == "site-ca":
                ca = der
    STAGE = "jks_chain"
    with tempfile.TemporaryDirectory(prefix="mq-public-web-") as work:
        ca_file, leaf_file = Path(work) / "ca.crt", Path(work) / "leaf.crt"
        ca_file.write_text(ssl.DER_cert_to_PEM_cert(ca))
        leaf_file.write_text(ssl.DER_cert_to_PEM_cert(client))
        run(["openssl", "verify", "-purpose", "sslclient", "-CAfile", ca_file, leaf_file])
        STAGE = "jks_subject"
        dn = run(["openssl", "x509", "-in", leaf_file, "-subject", "-issuer", "-nameopt", "RFC2253", "-noout"]).decode()
        require(f"subject=CN={cfg['bridge_users'][node]}" in dn.splitlines()
                and f"issuer=CN={cfg['issuer_cn']}" in dn.splitlines(),
                "Client certificate subject or issuer differs from mapping")


def verify_cms(path, cfg, node, include_remote=True):
    entries = cms_entries(path)
    require(("remote-ca" in entries) == include_remote, "CMS remote trust presence differs")
    for suffix in ("kdb", "sth"):
        private_file(path / ("keystore." + suffix))
    with tempfile.TemporaryDirectory(prefix="mq-public-web-cms-") as work:
        values = {
            "site-ca": cfg["server_ca_sha256"],
            "client-ca": cfg["client_ca_sha256"],
            "remote-ca": cfg["remote_ca_sha256"],
            "qm-application": cfg["node_server_sha256"][node],
        }
        if not include_remote:
            del values["remote-ca"]
        for label, expected in values.items():
            output = Path(work) / (label + ".crt")
            run([MQ / "runmqakm", "-cert", "-extract", "-db", path / "keystore.kdb",
                 "-stashed", "-label", label, "-target", output, "-format", "ascii"])
            pem = output.read_text(encoding="ascii")
            require(pem.count("-----BEGIN CERTIFICATE-----") == 1, "Expected one public certificate")
            pin(ssl.PEM_cert_to_DER_cert(pem.strip()), expected)
            run(["openssl", "x509", "-in", output, "-checkend", "2592000", "-noout"])
        if "expected_server_dns" in cfg:
            run(["openssl","verify","-purpose","sslserver","-verify_hostname",cfg["expected_server_dns"],
                 "-CAfile",Path(work)/"site-ca.crt",Path(work)/"qm-application.crt"])


def cms_entries(path):
    """Fail closed on unknown GSKit listing, unexpected aliases or entry types."""
    for suffix in ("kdb", "sth"):
        private_file(path / ("keystore." + suffix))
    text = run([MQ / "runmqakm", "-cert", "-list", "-db", path / "keystore.kdb",
                "-stashed"]).decode("ascii")
    entries = {}
    for line in text.splitlines():
        # GSKit legend is not an entry.
        if not line.strip() or line.strip() in {"Certificates found","Certificates found:"} or "default" in line and "personal" in line and "trusted" in line:
            continue
        match = re.fullmatch(r"\s*([!*-]|\*-)\s+([A-Za-z0-9_.-]+)\s*", line)
        require(match is not None, "Unrecognized CMS certificate listing")
        kind, label = match.groups()
        require(label not in entries, "Duplicate CMS label")
        entries[label] = "-" if kind in {"*-","*"} else kind
    expected = {"site-ca":"!", "client-ca":"!", "qm-application":"-"}
    require(entries in (expected, dict(expected, **{"remote-ca":"!"})),
            "Unexpected CMS trust entries; no overwrite")
    return entries


def inspect_cms(path, cfg, node):
    entries = cms_entries(path)
    verify_cms(path, cfg, node, include_remote="remote-ca" in entries)
    return "remote-ca" in entries


def enroll_cms(path, directory, password, cfg, node):
    if inspect_cms(path, cfg, node):
        return
    # Export only the already validated public CA from the local JKS.
    der = run([MQ / "runmqktool", "-exportcert", "-alias", "site-ca",
               "-keystore", private_file(directory / "client.jks"), "-storepass:env", "FOURVM_JKS"],
              extra_env={"FOURVM_JKS":password})
    pin(der, cfg["remote_ca_sha256"])
    with tempfile.TemporaryDirectory(prefix="mq-remote-ca-") as work:
        cert = Path(work)/"ca.crt"
        cert.write_text(ssl.DER_cert_to_PEM_cert(der))
        run([MQ / "runmqakm", "-cert", "-add", "-db", path/"keystore.kdb",
             "-stashed", "-label", "remote-ca", "-file", cert, "-format", "ascii"])
    require(inspect_cms(path, cfg, node), "Missing remote CA after import")


def fields(text):
    pairs = re.findall(r"([A-Z]+)\(([^)]*)\)", text)
    require(len(pairs) == len(dict(pairs)), "Duplicate MQ readback field")
    return dict(pairs)


def verify_channel(text, expected_channel):
    values = fields(text)
    require(all(values.get(k) == v for k, v in {
        "CHANNEL": expected_channel, "CHLTYPE": "SVRCONN", "TRPTYPE": "TCP",
        "SSLCIPH": "ANY_TLS12", "SSLCAUTH": "REQUIRED", "MCAUSER": "nobody",
    }.items()), "Dedicated restricted mTLS channel does not match the approved definition")


def bridge_users(p):
    return runtime(p, allow_legacy_missing=True)


def verify_chlauth(text, cfg):
    channel = cfg["channel_name"]
    records = [fields("CHLAUTH(" + r) for r in text.split("CHLAUTH(")[1:]]
    exact = [r for r in records if r.get("CHLAUTH") == channel]
    denies = [r for r in exact if r.get("TYPE") == "ADDRESSMAP"]
    require(len(denies) == 1 and denies[0].get("ADDRESS") == "*" and
            denies[0].get("USERSRC") == "NOACCESS", "Missing exact web-channel default deny")
    maps = [r for r in exact if r.get("TYPE") == "SSLPEERMAP"]
    require(len(maps) == 3, "Unexpected TLS mapping count")
    for user in cfg["bridge_users"].values():
        expected = {"SSLPEER": "CN=" + user, "SSLCERTI": "CN=" + cfg["issuer_cn"],
                    "USERSRC": "MAP", "MCAUSER": user, "CHCKCLNT": "ASQMGR"}
        require(sum(all(record.get(k) == v for k, v in expected.items()) for record in maps) == 1,
                "Exact remote-admin certificate mapping missing")
    require(all(r.get("TYPE") in {"SSLPEERMAP", "ADDRESSMAP", "BLOCKUSER"} for r in exact),
            "Unexpected dedicated web-channel rule")
    require(all("*MQADMIN" in r.get("USERLIST", "").split(",")
                for r in exact if r.get("TYPE") == "BLOCKUSER"),
            "Unsafe explicit BLOCKUSER override")


def check_local_role(qm, node, role, nodes):
    require(role in {"Active","Replica"},"Invalid expected role")
    status = run([MQ / "dspmq", "-m", qm, "-o", "nativeha", "-x"]).decode()
    headers = [line for line in status.splitlines() if line.lstrip().startswith("QMNAME(")]
    require(len(headers) == 1, "Ambiguous Native HA header")
    header = fields(headers[0])
    require(all(header.get(k)==v for k,v in {"QMNAME":qm,"INSTANCE":node,"ROLE":role,
            "QUORUM":"3/3","INSYNC":"yes"}.items()), "Local role or synchronization changed")
    rows = [fields(line) for line in status.splitlines() if line.lstrip().startswith("INSTANCE(")]
    peers = {row.get("INSTANCE"): row for row in rows}
    require(len(rows) == len(peers) == 3 and set(peers) == set(nodes),
            "Wrong or duplicate HA peers")
    require(all(row.get("ROLE") in {"Active","Replica"} and row.get("INSYNC")=="yes"
                and row.get("BACKLOG")=="0" and row.get("HASTATUS")=="Normal"
                for row in rows)
            and sum(row.get("ROLE")=="Active" for row in rows)==1
            and peers[node].get("ROLE")==role, "Unhealthy or inconsistent HA peer roles")


def active_context(p, cfg, node, data_root):
    global STAGE
    STAGE = "active_role"
    qm = p["base"]["qm"]["name"]

    def active():
        check_local_role(qm,node,"Active",p["base"]["nodes"])

    def mqsc(statement):
        active()
        raw = run([MQ / "runmqsc", qm], (statement + "\n").encode(),
                  **({"timeout":660} if statement=="REFRESH SECURITY TYPE(SSL)" else {})).decode()
        require("All valid MQSC commands were processed." in raw and not
                re.search(r"\bAMQ\d{4}E\b|\b(?:AMQ8405|AMQ8426)\b", raw),
                "MQSC readback failed")
        return "\n".join(line for line in raw.splitlines() if not re.match(r"^\s*\d+\s*:", line))

    STAGE = "active_qmgr"
    manager = fields(mqsc("DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL"))
    auth = manager.get("CONNAUTH", "")
    require(manager.get("CHLAUTH") == "ENABLED" and manager.get("CERTLABL") == "qm-application"
            and manager.get("SSLKEYR") == str(data_root / "qmgrs" / qm / "ssl" / "application" / "keystore")
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", auth), "Unexpected QM security settings")
    STAGE = "active_authinfo"
    auth_info = fields(mqsc(f"DISPLAY AUTHINFO('{auth}') AUTHTYPE CHCKCLNT"))
    require(auth_info.get("AUTHTYPE") == "IDPWOS" and auth_info.get("CHCKCLNT") in {"OPTIONAL", "REQDADM"},
            "Existing CONNAUTH does not permit the approved nonprivileged certificate-only flow")
    STAGE = "active_blockuser"
    block = [fields("CHLAUTH(" + item) for item in mqsc("DISPLAY CHLAUTH('*') ALL").split("CHLAUTH(")[1:]]
    require(any(r.get("CHLAUTH") == "*" and r.get("TYPE") == "BLOCKUSER"
                and "*MQADMIN" in r.get("USERLIST", "").split(",") for r in block),
            "Default privileged-user block missing")
    return active, mqsc


def verify_active(p, cfg, node, data_root):
    active, mqsc = active_context(p, cfg, node, data_root)
    qm = p["base"]["qm"]["name"]
    channel = cfg["channel_name"]
    verify_channel(mqsc(f"DISPLAY CHANNEL('{channel}') CHLTYPE TRPTYPE SSLCIPH SSLCAUTH MCAUSER"), channel)
    verify_chlauth(mqsc(f"DISPLAY CHLAUTH('{channel}') ALL"), cfg)
    # The inherited rules must remain safe even on legacy persisted Web plans.
    import fnmatch
    records = [fields("CHLAUTH(" + r) for r in mqsc("DISPLAY CHLAUTH(*) ALL").split("CHLAUTH(")[1:]]
    inherited = [r for r in records if r.get("CHLAUTH") != channel
                 and fnmatch.fnmatchcase(channel, r.get("CHLAUTH",""))]
    require(any(r.get("CHLAUTH")=="*" and r.get("TYPE")=="ADDRESSMAP"
                and r.get("ADDRESS")=="*" and r.get("USERSRC")=="NOACCESS" for r in inherited),
            "Missing inherited default deny")
    require(all((r.get("TYPE")=="BLOCKUSER" and "*MQADMIN" in r.get("USERLIST","").split(","))
                or r.get("TYPE")=="BLOCKADDR"
                or (r.get("TYPE")=="ADDRESSMAP" and r.get("USERSRC")=="NOACCESS") for r in inherited),
            "Conflicting inherited Web channel rule")
    minimum = grants()
    for user in cfg["bridge_users"].values():
        for typ, name, permissions in minimum:
            # Recheck role immediately prior to each local MQ query.
            active()
            args = ["-m", qm, "-p", user, "-t", typ]
            if name:
                args += ["-n", name]
            values = read_authority(active, args)
            require(permissions == values,
                    "Missing bridge authority or unsafe broad grant")


def grants():
    return [
        ("qmgr", None, {"inq", "setall", "dsp", "connect", "altusr"}),
        ("topic", "SYSTEM.ADMIN.TOPIC", {"sub", "dsp"}),
        ("queue", "SYSTEM.REST.REPLY.QUEUE", {"put", "get", "browse", "inq"}),
        ("queue", "SYSTEM.ADMIN.COMMAND.QUEUE", {"put", "setall"}),
        ("queue", "SYSTEM.REST.REPLY.QUEUE.TZ", {"crt", "inq", "dlt"}),
    ]


def authority_args(qm, user, typ, name):
    args = ["-m", qm, "-g", user, "-t", typ]
    return args + (["-n", name] if name else [])


def parse_tz_records(raw, profile, entity, entity_type):
    """Accept only unambiguous exact OAM records; never adopt generic grants."""
    if raw.strip() == "No matching authority records.":
        return set()
    blocks = [b for b in re.split(r"(?m)(?=^profile:)", raw.strip()) if b.strip()]
    require(blocks and all(b.startswith("profile:") for b in blocks), "Unknown OAM dump")
    rights = set()
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        # IBM emits either "profile: X, type: queue" or a separate
        # "object type: queue" line, followed by the entity type.
        header = re.fullmatch(r"profile:\s*([^,]+),\s*type:\s*(\w+)", lines[0])
        if header:
            found_profile, found_type = header.groups()
            tail = lines[1:]
        else:
            require(len(lines) == 5 and lines[0].startswith("profile:")
                    and lines[1].startswith("object type:"), "Unexpected OAM record layout")
            found_profile = lines[0].split(":", 1)[1].strip()
            found_type = lines[1].split(":", 1)[1].strip()
            tail = lines[2:]
        require(found_profile.strip() == profile and found_type.lower() == "queue",
                "Generic or unexpected OAM profile")
        require(len(tail) == 3 and re.fullmatch(r"entity:\s*" + re.escape(entity), tail[0])
                and re.fullmatch(r"(?:entity type|type):\s*" + entity_type, tail[1]),
                "Unexpected OAM entity")
        match = re.fullmatch(r"authority:\s*([a-z, ]+)", tail[2])
        require(match is not None, "Unknown OAM authority record")
        values = set(match.group(1).replace(",", " ").split())
        # A retained exact record can have no granted rights.
        # Accept only the sole 'none' value after profile/entity validation.
        if values == {"none"}:
            continue
        require(values and "none" not in values, "Explicit deny or empty authority requires review")
        rights.update(values)
    return rights


def tz_record_rights(active, args, profiles=("SYSTEM.REST.REPLY.QUEUE.TZ", "@class")):
    # Linux group-based OAM may return no records for -p even when the
    # primary group has rights. Check both the explicit group and any
    # principal records. Refuse ambiguous multi-group identities.
    import pwd
    import grp
    flag = "-g" if "-g" in args else "-p"
    entity = args[args.index(flag) + 1]
    queries = [(flag, entity, "group" if flag == "-g" else "principal")]
    if flag == "-p":
        user = pwd.getpwnam(entity)
        primary = grp.getgrgid(user.pw_gid).gr_name
        require(primary == entity and set(os.getgrouplist(entity, user.pw_gid)) == {user.pw_gid},
                "Web identity must have its own sole primary group")
        queries.insert(0, ("-g", primary, "group"))
    result = set()
    for query_flag, query_entity, kind in queries:
        for profile in profiles:
            active()
            command = [MQ / "dmpmqaut", "-m", args[args.index("-m")+1],
                       "-t", "queue", "-n", profile, query_flag, query_entity]
            if profile != "@class":
                command.append("-x")
            env = {k:v for k,v in os.environ.items()
                   if not k.startswith("MQ") and k not in ("LD_PRELOAD", "LD_LIBRARY_PATH")}
            env["LC_ALL"] = "C"
            proc = subprocess.run([str(x) for x in command], capture_output=True,
                                  timeout=60, env=env)
            require(proc.returncode == 0, "OAM dump failed")
            output = (proc.stdout + proc.stderr).decode("utf-8").strip()
            values = parse_tz_records(output, profile, query_entity, kind)
            if profile == "@class":
                require(values <= {"crt"}, "Unexpected queue class authority")
            result.update(values)
    return result


def read_authority(active, args):
    if "-n" in args and args[args.index("-n")+1] == "SYSTEM.REST.REPLY.QUEUE.TZ":
        return tz_record_rights(active, args)
    active()
    raw = run([MQ / "dspmqaut", *args]).decode()
    require("following authorizations" in raw.lower(), "Unknown OAM readback")
    values = set(re.findall(r"(?m)^\s+([a-z]+)\s*$", raw))
    # dspmqaut includes class-wide CRT on every queue. Validate the class
    # grant separately; do not treat it as an object-specific permission.
    if "-t" in args and args[args.index("-t")+1] == "queue" and "crt" in values:
        require(tz_record_rights(active, args, profiles=("@class",)) == {"crt"},
                "Unverified queue class create authority")
        values.remove("crt")
    return values


def fresh_security(p, cfg, node, data_root, resume=False):
    """Only add a previously absent channel; reject preexisting rules or excess grants."""
    global STAGE
    active, mqsc = active_context(p, cfg, node, data_root)
    qm, channel = p["base"]["qm"]["name"], cfg["channel_name"]
    STAGE = "active_channels"
    channels = re.findall(r"CHANNEL\(([^)]*)\)", mqsc("DISPLAY CHANNEL(*) CHLTYPE"))
    require(channels and (channel in channels if resume else channel not in channels),
            "Web channel state differs from explicit enrollment mode")
    app_channel=p["application_channel"]
    require(re.fullmatch(r"[A-Z][A-Z0-9_.]{0,19}",app_channel) and app_channel!=channel
            and app_channel in channels and all(n.startswith("SYSTEM.") or n==app_channel or
                (resume and n==channel) for n in channels),
            "Unexpected existing non-system channel; do not extend shared trust")
    STAGE = "active_chlauth"
    raw = mqsc("DISPLAY CHLAUTH(*) ALL")
    records = [fields("CHLAUTH(" + item) for item in raw.split("CHLAUTH(")[1:]]
    require(records, "Missing channel authentication records")
    web_rules = [r for r in records if r.get("CHLAUTH") == channel]
    if resume:
        require(len(web_rules) == 4 and sorted(r.get("TYPE", "") for r in web_rules)
                == ["ADDRESSMAP", "SSLPEERMAP", "SSLPEERMAP", "SSLPEERMAP"],
                "Incomplete or unexpected Web rules; manual review required")
        verify_chlauth(raw, cfg)
        require(all(r.get("WARN") in {None, "NO"} for r in web_rules) and
                all(r.get("ADDRESS", "").strip() in {"", "*"} for r in web_rules if r.get("TYPE") == "SSLPEERMAP"),
                "Warning-only or address-restricted Web rule")
    else:
        require(not web_rules, "Existing Web channel rule")
    # Adding a trust anchor affects the whole application CMS. Refuse any
    # alternate allow rules that could accept this CA outside the dedicated channel.
    STAGE = "active_app_mapping"
    require(p["application_issuer"] != "CN="+cfg["issuer_cn"],"Remote CA issuer overlaps application issuer")
    app_users=p["application_users"]
    require(isinstance(app_users,list) and app_users and len(set(app_users))==len(app_users),
            "Missing application identity contract")
    auth=p.get("application_authentication","mtls")
    require(auth in {"mtls","os_password"},"Unknown application authentication")
    map_type="USERMAP" if auth=="os_password" else "SSLPEERMAP"
    app_maps=[r for r in records if r.get("CHLAUTH")==app_channel and r.get("TYPE")==map_type]
    require(len(app_maps)==len(app_users),"Unexpected application mappings")
    for user in app_users:
        expected={"USERSRC":"MAP","MCAUSER":user,
                  "CHCKCLNT":"REQUIRED" if auth=="os_password" else "ASQMGR"}
        if auth=="os_password":
            expected["CLNTUSER"]=user
        else:
            expected.update(SSLPEER="CN="+user,SSLCERTI=p["application_issuer"])
        require(sum(all(r.get(k)==v for k,v in expected.items()) for r in app_maps)==1,
                "Application identity mapping differs")
    for r in records:
        require(r in web_rules or r in app_maps or r.get("TYPE") in {"BLOCKUSER","BLOCKADDR"} or
                (r.get("TYPE")=="ADDRESSMAP" and r.get("USERSRC")=="NOACCESS"),
                "Unexpected allow rule outside approved application")
    for channel_pattern in ("*", "SYSTEM.*", "SYSTEM.ADMIN.SVRCONN", "SYSTEM.DEF.SVRCONN",app_channel):
        require(any(r.get("CHLAUTH")==channel_pattern and r.get("TYPE")=="ADDRESSMAP"
                    and r.get("ADDRESS")=="*" and r.get("USERSRC")=="NOACCESS" for r in records),
                "Missing application or inherited default deny")
    import fnmatch
    matching = [r for r in records if r not in web_rules and fnmatch.fnmatchcase(channel, r.get("CHLAUTH",""))]
    require(any(r.get("CHLAUTH")=="*" and r.get("TYPE")=="ADDRESSMAP"
                and r.get("ADDRESS")=="*" and r.get("USERSRC")=="NOACCESS" for r in matching),
            "Missing global default deny")
    require(all((r.get("TYPE")=="BLOCKUSER" and "*MQADMIN" in r.get("USERLIST","").split(",")) or r.get("TYPE")=="BLOCKADDR" or
                (r.get("TYPE")=="ADDRESSMAP" and r.get("USERSRC")=="NOACCESS") for r in matching),
            "Conflicting inherited channel rule")
    STAGE = "active_oam"
    for user in cfg["bridge_users"].values():
        for typ,name,rights in grants():
            args = authority_args(qm,user,typ,name)
            detail = {"SYSTEM.REST.REPLY.QUEUE": "rest", "SYSTEM.ADMIN.COMMAND.QUEUE": "admin",
                      "SYSTEM.REST.REPLY.QUEUE.TZ": "tz"}.get(name, "") if typ == "queue" else ""
            stage_type = typ + ("_" + detail if detail else "")
            STAGE = "active_oam_" + stage_type + "_group_query"
            group_rights = read_authority(active,args)
            STAGE = "active_oam_" + stage_type + "_group_excess"
            require(group_rights <= rights, "Unexpected preexisting bridge group authority")
            STAGE = "active_oam_" + stage_type + "_user_query"
            user_rights = read_authority(active,["-p" if x=="-g" else x for x in args])
            STAGE = "active_oam_" + stage_type + "_user_excess"
            require(user_rights <= rights, "Unexpected preexisting bridge user authority")
    return active,mqsc


def enroll_active(p, cfg, node, data_root, resume=False):
    global STAGE
    active,mqsc = fresh_security(p,cfg,node,data_root,resume=resume)
    qm,channel = p["base"]["qm"]["name"],cfg["channel_name"]
    # Deny and exact issuer mappings BEFORE creating the channel; no REPLACE used.
    if not resume:
        mqsc(f"SET CHLAUTH('{channel}') TYPE(ADDRESSMAP) ADDRESS('*') USERSRC(NOACCESS) ACTION(ADD)")
        for user in sorted(cfg["bridge_users"].values()):
            mqsc(f"SET CHLAUTH('{channel}') TYPE(SSLPEERMAP) SSLPEER('CN={user}') "
                 f"SSLCERTI('CN={cfg['issuer_cn']}') USERSRC(MAP) MCAUSER('{user}') CHCKCLNT(ASQMGR) ACTION(ADD)")
    STAGE = "enroll_chlauth_verify"
    verify_chlauth(mqsc(f"DISPLAY CHLAUTH('{channel}') ALL"),cfg)
    for user in sorted(cfg["bridge_users"].values()):
        for typ,name,rights in grants():
            STAGE = "enroll_oam_read_" + typ
            args=authority_args(qm,user,typ,name)
            missing=rights-read_authority(active,args)
            if missing:
                # Linux uses the lowercase @class profile for queue create.
                if typ == "queue" and "crt" in missing:
                    active()
                    class_args = authority_args(qm, user, "queue", "@class")
                    STAGE = "enroll_oam_class_write"
                    run([MQ/"setmqaut", *class_args, "+crt"])
                    missing = missing - {"crt"}
                if missing:
                    active()
                    STAGE = "enroll_oam_write_" + typ
                    run([MQ/"setmqaut",*args,*("+"+right for right in sorted(missing))])
            STAGE = "enroll_oam_verify_" + typ
            require(read_authority(active,args)==rights and
                    read_authority(active,["-p" if x=="-g" else x for x in args])==rights,"OAM readback differs")
    STAGE = "enroll_channel_define"
    mqsc(f"DEFINE CHANNEL('{channel}') CHLTYPE(SVRCONN) TRPTYPE(TCP) "
         "SSLCIPH('ANY_TLS12') SSLCAUTH(REQUIRED) MCAUSER('nobody')")
    STAGE = "enroll_verify_before_refresh"
    verify_active(p,cfg,node,data_root)
    # May disconnect TLS clients of this QM; explicit operator authorization required.
    STAGE = "enroll_tls_refresh"
    mqsc("REFRESH SECURITY TYPE(SSL)")
    verify_active(p,cfg,node,data_root)


def validate_runtime_paths(mq_bin_value, data_root_value, installation):
    mq_bin = Path(mq_bin_value)
    data_root = Path(data_root_value)
    require(mq_bin.is_absolute() and mq_bin.resolve() == mq_bin and mq_bin.is_dir(),
            "Invalid inventory MQ binary path")
    require(data_root.is_absolute() and data_root.resolve() == data_root and data_root.is_dir(),
            "Invalid inventory MQ data root")
    require(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", installation) is not None and installation not in {".", ".."},
            "Invalid MQ installation name")
    return mq_bin, data_root


def main(*, security_entry=False, existing_entry=False):
    global STAGE
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True)
    parser.add_argument("--node", required=True)
    parser.add_argument("--active", action="store_true")
    parser.add_argument("--resume-security", action="store_true")
    parser.add_argument("--jks-only", action="store_true")
    parser.set_defaults(security_preflight=False, cms_enroll=False, authorize_active=False)
    if security_entry:
        modes = parser.add_mutually_exclusive_group(required=True)
        modes.add_argument("--security-preflight", action="store_true")
        modes.add_argument("--cms-enroll", action="store_true")
        modes.add_argument("--authorize-active", action="store_true")
    parser.add_argument("--mq-bin", required=True)
    parser.add_argument("--mq-data-root", required=True)
    parser.add_argument("--mq-installation", required=True)
    args = parser.parse_args()
    require(not args.resume_security or (security_entry and (args.security_preflight or args.cms_enroll or args.authorize_active)), "Resume requires security mode")
    require(not (security_entry and args.jks_only), "Conflicting security and JKS modes")
    global MQ
    mq_bin, data_root = validate_runtime_paths(args.mq_bin, args.mq_data_root, args.mq_installation)
    MQ = mq_bin
    p = json.loads(args.plan)
    node = args.node
    cfg = p["config"].copy()
    nodes = p["base"]["nodes"]
    require(node in nodes and len(nodes) == 3, "Invalid local node")
    qm = p["base"]["qm"]["name"]
    require(re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", qm) and
            re.fullmatch(r"[A-Z][A-Z0-9_.]{0,19}", cfg["channel_name"]) and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,62}", cfg["issuer_cn"]),
            "Unsafe MQ name or certificate subject")
    STAGE = "bridge_identities"
    cfg["bridge_users"] = bridge_users(p)
    for user in cfg["bridge_users"].values():
        groups = run(["id", "-nG", user]).decode().split()
        require(groups == [user], "Bridge identity must have only its private group")
    pki = Path(args.mq_data_root) / "web" / "installations" / args.mq_installation / "servers" / "mqweb" / "fourvm-security"
    if args.jks_only:
        require(not args.active, "JKS-only verification cannot include active security")
        STAGE = "jks"
        password = sys.stdin.buffer.read(256).rstrip(b"\r\n").decode("ascii")
        require(re.fullmatch(r"[a-f0-9]{64}", password), "Incorrect derived credential format")
        verify_jks(pki / "remote" / qm, password, cfg, node)
        print("REMOTE JKS VERIFIED")
        return
    STAGE = "web_properties"
    key = private_file(pki / "remote-key")
    verify_properties(run([MQ / "dspmqweb", "properties", "-a", "-c"]).decode(), str(key))
    require(b"MQWB1124I" in run([MQ / "dspmqweb", "status"]), "mqweb is not ready")
    STAGE = "ccdt_schema"
    directory = pki / "remote" / qm
    existing = directory / "ccdt.json"
    if existing.exists() or existing.is_symlink():
        require(hashlib.sha256(private_file(existing).read_bytes()).hexdigest() == p["ccdt_sha256"],
                "Existing remote CCDT differs; refuse overwrite")
    schema = MQ.parent / "lib" / "ccdt_schema.json"
    require(hashlib.sha256(schema.read_bytes()).hexdigest() == p["schema_sha256"],
            "Installed CCDT schema differs from validated controller copy")
    STAGE = "application_checkpoint"
    app = Path(args.mq_data_root) / "qmgrs" / qm / "ssl" / "application"
    if not existing_entry:
        require((app / ".app-complete").is_file() and not (app / ".app-complete").is_symlink()
            and (app / ".app-complete").read_text().strip() == p["app_fingerprint"],
            "Application activation checkpoint missing or changed")
    if existing_entry:
        check_local_role(qm,node,"Active" if args.active else "Replica",nodes)
        endpoints = cfg.get("client_endpoints", {})
        cfg["expected_server_dns"] = endpoints.get(node) or nodes[node]["mq_client_connection_host"]
    STAGE = "jks"
    password = sys.stdin.buffer.read(256).rstrip(b"\r\n").decode("ascii")
    require(re.fullmatch(r"[a-f0-9]{64}", password), "Incorrect derived credential format")
    verify_jks(directory, password, cfg, node)
    STAGE = "cms"
    if args.security_preflight or args.cms_enroll:
        role = "Active" if args.active else "Replica"
        check_local_role(qm,node,role,nodes)
        present_remote = inspect_cms(app,cfg,node)
        require(not args.resume_security or present_remote, "Resume requires existing pinned remote CA")
        if args.active:
            STAGE = "active_security"
            fresh_security(p,cfg,node,data_root,resume=args.resume_security)
        if args.resume_security and args.security_preflight:
            require(present_remote, "Existing remote CA missing")
            verify_cms(app,cfg,node)
            if args.active:
                verify_active(p,cfg,node,data_root)
        if args.cms_enroll:
            check_local_role(qm,node,role,nodes)
            enroll_cms(app,directory,password,cfg,node)
            check_local_role(qm,node,role,nodes)
        print("WEB SECURITY PREFLIGHT VERIFIED" if args.security_preflight else "WEB CMS ENROLLED")
        return
    verify_cms(app, cfg, node)
    if args.authorize_active:
        require(args.active,"Security mutation requires the agreed Active")
        STAGE = "active_enrollment"
        require(inspect_cms(app,cfg,node),"Remote CA not enrolled")
        enroll_active(p,cfg,node,data_root,resume=args.resume_security)
        print("WEB SECURITY ENROLLED")
        return
    if args.active:
        STAGE = "active_channel_and_oam"
        verify_active(p, cfg, node, data_root)
    print("WEB PREFLIGHT VERIFIED; authenticated Console connection still requires UI acceptance")


if __name__ in {"__main__", "web_security_entry", "existing_web_entry", "external_security_entry"}:
    try:
        main(security_entry=__name__ in {"web_security_entry", "external_security_entry"}, existing_entry=__name__ in {"existing_web_entry", "external_security_entry"})
    except Exception as exc:
        # Only constant exception class leaves this process, no command args or vendor output.
        print("WEB_PREFLIGHT_STOP=" + STAGE)
        print("WEB_FAILURE=" + SAFE_FAILURE)
        raise SystemExit(1)





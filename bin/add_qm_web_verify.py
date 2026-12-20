#!/usr/bin/env python3
"""Read-only preflight for additive mqweb registration. Emits no vendor output or secrets."""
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

MQ = None  # Set only from the validated inventory supplied by the playbook.
STAGE = "input"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def run(argv, data=None, extra_env=None):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("MQ") and k not in ("LD_PRELOAD", "LD_LIBRARY_PATH")}
    env.update({"LC_ALL": "C", **(extra_env or {})})
    result = subprocess.run([str(x) for x in argv], input=data, capture_output=True,
                            timeout=60, env=env)
    require(result.returncode == 0, "Read-only command rejected: " + Path(argv[0]).name)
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
    require(directory.is_dir() and not directory.is_symlink() and directory.resolve() == directory
            and directory.stat().st_uid == os.getuid() and directory.stat().st_mode & 0o077 == 0,
            "Unsafe remote-console directory")
    for store, labels in (("client.jks", {"remote-console": "PrivateKeyEntry", "site-ca": "trustedCertEntry"}),
                          ("trust.jks", {"server-ca": "trustedCertEntry"})):
        path = private_file(directory / store)
        env = {"FOURVM_JKS": password}
        base = [MQ / "runmqktool", "-keystore", path, "-storepass:env", "FOURVM_JKS"]
        listing = run([base[0], "-list", *base[1:]], extra_env=env).decode("utf-8")
        entries = re.findall(r"(?m)^([^,\r\n]+),[^\r\n]*?,\s*(PrivateKeyEntry|trustedCertEntry),?\s*$", listing)
        require(len(entries) == len(labels) and dict(entries) == labels,
                "Unexpected JKS aliases or unapproved key/trust entries")
        for label in labels:
            der = run([base[0], "-exportcert", "-alias", label, *base[1:]], extra_env=env)
            if label == "remote-console":
                expected = cfg["node_client_sha256"][node]
            elif label == "site-ca":
                expected = cfg["remote_ca_sha256"]
            else:
                expected = cfg["server_ca_sha256"]
            pin(der, expected)
            run(["openssl", "x509", "-inform", "DER", "-checkend", "2592000", "-noout"], data=der)
            if label == "remote-console":
                client = der
            elif label == "site-ca":
                ca = der
    with tempfile.TemporaryDirectory(prefix="mq-public-web-") as work:
        ca_file, leaf_file = Path(work) / "ca.crt", Path(work) / "leaf.crt"
        ca_file.write_text(ssl.DER_cert_to_PEM_cert(ca))
        leaf_file.write_text(ssl.DER_cert_to_PEM_cert(client))
        run(["openssl", "verify", "-purpose", "sslclient", "-CAfile", ca_file, leaf_file])
        dn = run(["openssl", "x509", "-in", leaf_file, "-subject", "-issuer", "-nameopt", "RFC2253", "-noout"]).decode()
        require(f"subject=CN={cfg['bridge_users'][node]}" in dn.splitlines()
                and f"issuer=CN={cfg['issuer_cn']}" in dn.splitlines(),
                "Client certificate subject or issuer differs from mapping")


def verify_cms(path, cfg, node):
    for suffix in ("kdb", "sth"):
        private_file(path / ("keystore." + suffix))
    with tempfile.TemporaryDirectory(prefix="mq-public-web-cms-") as work:
        values = {
            "site-ca": cfg["server_ca_sha256"],
            "client-ca": cfg["client_ca_sha256"],
            "remote-ca": cfg["remote_ca_sha256"],
            "qm-application": cfg["node_server_sha256"][node],
        }
        for label, expected in values.items():
            output = Path(work) / (label + ".crt")
            run([MQ / "runmqakm", "-cert", "-extract", "-db", path / "keystore.kdb",
                 "-stashed", "-label", label, "-target", output, "-format", "ascii"])
            pem = output.read_text(encoding="ascii")
            require(pem.count("-----BEGIN CERTIFICATE-----") == 1, "Expected one public certificate")
            pin(ssl.PEM_cert_to_DER_cert(pem.strip()), expected)
            run(["openssl", "x509", "-in", output, "-checkend", "2592000", "-noout"])


def fields(text):
    return dict(re.findall(r"([A-Z]+)\(([^)]*)\)", text))


def verify_channel(text, expected_channel):
    values = fields(text)
    require(all(values.get(k) == v for k, v in {
        "CHANNEL": expected_channel, "CHLTYPE": "SVRCONN", "TRPTYPE": "TCP",
        "SSLCIPH": "ANY_TLS12", "SSLCAUTH": "REQUIRED", "MCAUSER": "nobody",
    }.items()), "Dedicated restricted mTLS channel does not match the approved definition")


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


def verify_active(p, cfg, node, data_root):
    qm = p["base"]["qm"]["name"]

    def active():
        status = run([MQ / "dspmq", "-m", qm, "-o", "nativeha", "-x"]).decode()
        header = next((line for line in status.splitlines() if line.startswith("QMNAME(")), "")
        require(f"QMNAME({qm})" in header and f"INSTANCE({node})" in header and
                "ROLE(Active)" in header and "QUORUM(3/3)" in header and "INSYNC(yes)" in header and
                status.count("BACKLOG(0)") == 3 and status.count("HASTATUS(Normal)") == 3,
                "Active role or synchronization changed")

    def mqsc(statement):
        active()
        raw = run([MQ / "runmqsc", qm], (statement + "\n").encode()).decode()
        require("All valid MQSC commands were processed." in raw and not
                re.search(r"\bAMQ\d{4}E\b|\b(?:AMQ8405|AMQ8426)\b", raw),
                "MQSC readback failed")
        return "\n".join(line for line in raw.splitlines() if not re.match(r"^\s*\d+\s*:", line))

    manager = fields(mqsc("DISPLAY QMGR CHLAUTH CONNAUTH SSLKEYR CERTLABL"))
    auth = manager.get("CONNAUTH", "")
    require(manager.get("CHLAUTH") == "ENABLED" and manager.get("CERTLABL") == "qm-application"
            and manager.get("SSLKEYR") == str(data_root / "qmgrs" / qm / "ssl" / "application" / "keystore")
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", auth), "Unexpected QM security settings")
    auth_info = fields(mqsc(f"DISPLAY AUTHINFO('{auth}') AUTHTYPE CHCKCLNT"))
    require(auth_info.get("AUTHTYPE") == "IDPWOS" and auth_info.get("CHCKCLNT") in {"OPTIONAL", "REQDADM"},
            "Existing CONNAUTH does not permit the approved nonprivileged certificate-only flow")
    channel = cfg["channel_name"]
    verify_channel(mqsc(f"DISPLAY CHANNEL('{channel}') CHLTYPE TRPTYPE SSLCIPH SSLCAUTH MCAUSER"), channel)
    verify_chlauth(mqsc(f"DISPLAY CHLAUTH('{channel}') ALL"), cfg)
    block = [fields("CHLAUTH(" + item) for item in mqsc("DISPLAY CHLAUTH('*') ALL").split("CHLAUTH(")[1:]]
    require(any(r.get("CHLAUTH") == "*" and r.get("TYPE") == "BLOCKUSER"
                and "*MQADMIN" in r.get("USERLIST", "").split(",") for r in block),
            "Default privileged-user block missing")
    minimum = [
        ("qmgr", None, {"inq", "setall", "dsp", "connect", "altusr"}),
        ("topic", "SYSTEM.ADMIN.TOPIC", {"sub", "dsp"}),
        ("queue", "SYSTEM.REST.REPLY.QUEUE", {"put", "get", "browse", "inq"}),
        ("queue", "SYSTEM.ADMIN.COMMAND.QUEUE", {"put", "setall"}),
        ("queue", "SYSTEM.REST.REPLY.QUEUE.TZ", {"crt", "inq", "dlt"}),
    ]
    for user in cfg["bridge_users"].values():
        for typ, name, permissions in minimum:
            # Recheck role immediately prior to each local MQ query.
            active()
            args = [MQ / "dspmqaut", "-m", qm, "-p", user, "-t", typ]
            if name:
                args += ["-n", name]
            values = set(re.findall(r"(?m)^\s+([a-z]+)\s*$", run(args).decode()))
            require(permissions <= values and not (values & {"all", "alladm", "allmqi", "system"}),
                    "Missing bridge authority or unsafe broad grant")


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


def main():
    global STAGE
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True)
    parser.add_argument("--node", required=True)
    parser.add_argument("--active", action="store_true")
    parser.add_argument("--mq-bin", required=True)
    parser.add_argument("--mq-data-root", required=True)
    parser.add_argument("--mq-installation", required=True)
    args = parser.parse_args()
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
    cfg["bridge_users"] = {n: f"mqrweb{i}" for i, n in enumerate(sorted(nodes), 1)}
    STAGE = "bridge_identities"
    for user in cfg["bridge_users"].values():
        groups = run(["id", "-nG", user]).decode().split()
        require(groups == [user], "Bridge identity must have only its private group")
    pki = Path(args.mq_data_root) / "web" / "installations" / args.mq_installation / "servers" / "mqweb" / "fourvm-security"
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
    require((app / ".app-complete").is_file() and not (app / ".app-complete").is_symlink()
            and (app / ".app-complete").read_text().strip() == p["app_fingerprint"],
            "Application activation checkpoint missing or changed")
    STAGE = "jks"
    password = sys.stdin.buffer.read(256).rstrip(b"\r\n").decode("ascii")
    require(re.fullmatch(r"[a-f0-9]{64}", password), "Incorrect derived credential format")
    verify_jks(directory, password, cfg, node)
    STAGE = "cms"
    verify_cms(app, cfg, node)
    if args.active:
        STAGE = "active_channel_and_oam"
        verify_active(p, cfg, node, data_root)
    print("WEB PREFLIGHT VERIFIED; authenticated Console connection still requires UI acceptance")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Only constant exception class leaves this process, no command args or vendor output.
        print("WEB_PREFLIGHT_STOP=" + STAGE)
        raise SystemExit(1)

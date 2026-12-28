#!/usr/bin/env python3
"""Immutable, additive remote Console plan for a new, application-enabled Native HA QM."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path

import jsonschema
from add_qm_plan import load, plan, require, ROOT
from add_qm_app import exact_json, object_name, private_dir, public_file, client_dns, require_same_client_dns
from remote_identity import configured


def web_identities(p):
    require(not {"identities", "remote_admin_identities"} & set(p["config"]),
            "Web identities must come from the approved inventory, not the Web request")
    mapping = configured(p["base"]["nodes"], p["base"])
    if "remote_admin_identities" in p:
        require(p["remote_admin_identities"] == mapping, "Runtime Web identity mapping drift")
    return mapping


def pin(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def web_plan(base, config):
    keys = {
        "authorize_web", "channel_name", "issuer_cn", "remote_ca_sha256",
        "server_ca_sha256", "client_ca_sha256", "node_client_sha256",
        "node_server_sha256", "vault_file",
    }
    require(keys <= set(config) <= keys | {"client_endpoints", "authorize_security_refresh"},
            "Missing or unexpected web config fields")
    require(type(config.get("authorize_security_refresh", False)) is bool,
            "Explicit boolean Web security refresh approval required")
    require(type(config["authorize_web"]) is bool, "Explicit boolean web approval required")
    require(object_name(config["channel_name"], 20), "Invalid dedicated web channel")
    require(isinstance(config["issuer_cn"], str) and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,62}", config["issuer_cn"]),
            "Require a simple exact CN-only remote-admin CA subject")
    client_dns(base, config)
    names = set(base["nodes"])
    pins = [base["ca_sha256"]]
    pins.extend(config[k] for k in ("remote_ca_sha256", "server_ca_sha256", "client_ca_sha256"))
    for key in ("node_client_sha256", "node_server_sha256"):
        require(isinstance(config[key], dict) and set(config[key]) == names, "Require a certificate pin for every node")
        pins.extend(config[key].values())
    require(all(pin(p) for p in pins) and len(set(pins)) == len(pins),
            "Require distinct SHA256 pins for trust domains and all leaves")
    path = Path(config["vault_file"])
    require(isinstance(config["vault_file"], str) and path.is_absolute() and
            path.resolve() == path and ROOT not in path.parents, "Vault must be an absolute private external file")
    output = {"base": base, "config": {k: v for k, v in config.items() if k != "authorize_web"},
              "state_dir": str(Path(base["state_dir"]) / "web")}
    web_identities(output)
    output["fingerprint"] = hashlib.sha256(json.dumps(output, sort_keys=True).encode()).hexdigest()
    return output


def ccdt(p):
    q = p["base"]["qm"]
    return {"channel": [{"name": p["config"]["channel_name"], "type": "clientConnection",
            "clientConnection": {"queueManager": q["name"], "connection": [
                {"host": client_dns(p["base"], p["config"])[node],
                 "port": q["listener_port"]} for node in sorted(p["base"]["nodes"])]},
            "transmissionSecurity": {"cipherSpecification": "ANY_TLS12"}}]}


def existing_json(path, expected):
    require(public_file(path) and json.loads(path.read_text()) == expected,
            "Missing or changed immutable web plan or CCDT")


def prepare_state(p, phase):
    state = Path(p["state_dir"])
    root = Path(p["base"]["state_dir"])
    private_dir(root)
    existing_json(root / "add-plan.json", p["base"])
    app_state = root / "application"
    private_dir(app_state)
    app = json.loads(public_file(app_state / "app-plan.json").read_text())
    require(app["base"] == p["base"] and
            app["config"]["channel_name"] != p["config"]["channel_name"] and
            all(app["config"][key] == p["config"][key] for key in ("server_ca_sha256", "client_ca_sha256")),
            "Approved separate application channel and matching CA pins required")
    require_same_client_dns(p["base"], app["config"], p["config"])
    require(pin(app["fingerprint"]), "Missing application fingerprint")
    vault = public_file(Path(p["config"]["vault_file"]))
    require(vault.stat().st_mode & 0o077 == 0, "Vault file must be private")
    with vault.open("rb") as file:
        require(file.readline().startswith(b"$ANSIBLE_VAULT;"), "Use the original encrypted Vault")
    schemas = [public_file(app_state / f"ccdt-schema-{n}.json").read_bytes() for n in p["base"]["nodes"]]
    digests = {hashlib.sha256(raw).hexdigest() for raw in schemas}
    require(len(digests) == 1, "Installed CCDT schemas differ; stop")
    data = ccdt(p)
    jsonschema.validate(data, json.loads(schemas[0]))
    p["app_fingerprint"] = app["fingerprint"]
    p["schema_sha256"] = next(iter(digests))
    private_dir(state, create=phase == "apply")
    name = p["base"]["qm"]["name"] + ".web.ccdt.json"
    if phase == "apply":
        exact_json(state / "web-plan.json", p)
        exact_json(state / name, data)
    else:
        existing_json(state / "web-plan.json", p)
        existing_json(state / name, data)
    p["ccdt_sha256"] = hashlib.sha256((state / name).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["plan", "secure", "apply", "verify"])
    parser.add_argument("inventory", type=Path)
    parser.add_argument("add", type=Path)
    parser.add_argument("web", type=Path)
    args = parser.parse_args()
    request = load(args.add)
    cfg = load(args.web)
    base = plan(load(args.inventory / "hosts.yml"), load(args.inventory / "group_vars/all/site.yml"), request)
    p = web_plan(base, cfg)
    if args.phase != "plan":
        require(request["authorize_add"] is True and cfg["authorize_web"] is True,
                "Explicit add and Web Console approvals required")
        if args.phase == "secure":
            from remote_pki_validate import validate_public_bundle
            validate_public_bundle(p, Path(p["state_dir"])/"bundle")
        prepare_state(p, "apply" if args.phase == "secure" else args.phase)
    if args.phase == "secure":
        # Runtime-only context; preserve original persistent Web plan fingerprint.
        from add_qm_app import validate_signed
        app = load(Path(base["state_dir"])/"application"/"app-plan.json")
        validate_signed(app)
        require(app["client_issuer"] != "CN=" + cfg["issuer_cn"],
                "Remote and application client issuer subjects must be distinct")
        p["application_channel"] = app["config"]["channel_name"]
        p["application_issuer"] = app["client_issuer"]
        p["application_users"] = [client["name"] for client in app["config"]["clients"]]
        p["application_authentication"] = app["config"].get("authentication","mtls")
    # Runtime-only for legacy plans; an explicit map is already frozen in base.
    p["remote_admin_identities"] = web_identities(p)
    print(json.dumps({"add_qm_plan": base, "web_plan": p, "web_phase": args.phase}, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception as exc:
        # Never echo credential content or arbitrary exception arguments.
        raise SystemExit("STOP: web plan rejected (" + type(exc).__name__ + ")")


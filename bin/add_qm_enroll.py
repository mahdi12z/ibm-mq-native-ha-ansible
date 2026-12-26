#!/usr/bin/env python3
"""Generate a private expanded inventory and monitoring configuration, without editing the original."""
import argparse
import copy
import json
import os
from pathlib import Path
import yaml
from add_qm_plan import load, plan, require, ROOT
from check_contract import validate
from remote_identity import configured

def enrollment(inv, site, request, config):
    p = plan(inv, site, request)
    require(request["authorize_add"] is True, "Explicit add authorization required")
    require(isinstance(config, dict), "Invalid monitoring config")
    allowed = {"monitoring_bundle_dir", "monitoring_user", "monitoring_group",
               "monitoring_bind_address", "monitoring_allow_remote_http",
               "monitoring_poll_interval", "monitoring_rediscover_interval",
               "monitoring_manage_oam", "monitoring_enable_online", "monitoring_level",
               "monitoring_queues", "monitoring_channels", "monitoring_topics",
               "monitoring_subscriptions", "monitoring_hide_jobname", "monitoring_ports",
               "monitoring_cluster", "monitoring_migrate_legacy",
               "monitoring_discovery_bind_address", "monitoring_discovery_port",
               "monitoring_discovery_allowed_cidrs", "monitoring_discovery_proxy_exporters",
               "monitoring_autodiscovery_enabled", "monitoring_autodiscovery_poll_interval"}
    require(not set(config)-allowed, "Unexpected monitoring configuration fields")
    require(isinstance(config.get("monitoring_bundle_dir"), str)
            and Path(config["monitoring_bundle_dir"]).is_absolute(), "Approved monitoring bundle required")
    configured(p["nodes"], p, occupied=[config.get("monitoring_user", "mqmetrics"),
                                        config.get("monitoring_group", "mqmetrics")])
    require(config.get("monitoring_manage_oam", True) is True,
            "New QM requires explicit monitoring OAM provisioning")
    require(config.get("monitoring_migrate_legacy", False) is False,
            "Do not combine legacy exporter migration with new-QM enrollment")
    require(config.get("monitoring_discovery_port", 9160) == p["discovery_port"],
            "Discovery port differs from the approved add plan")
    existing = {q["name"]: p["monitoring_ports"][q["name"]] for q in p["existing"]}
    old_ports = config.get("monitoring_ports", {})
    require(isinstance(old_ports, dict) and bool(old_ports),
            "Supply the verified existing monitoring_ports map, including a single QM")
    require(old_ports == existing or old_ports == p["monitoring_ports"],
            "Existing monitoring port allocation must remain unchanged")
    future = copy.deepcopy(site)
    future["mq_queue_managers"].append(copy.deepcopy(p["qm"]))
    validate(inv, future)
    new_config = copy.deepcopy(config)
    new_config["monitoring_ports"] = p["monitoring_ports"]
    new_config["monitoring_discovery_port"] = p["discovery_port"]
    return p, future, new_config

def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    require(path.is_dir() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and path.stat().st_mode & 0o077 == 0, "Unsafe enrollment directory")

def write_exact(path, data):
    text = yaml.safe_dump(data, sort_keys=False)
    if path.exists() or path.is_symlink():
        require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
                and path.stat().st_mode & 0o077 == 0 and load(path) == data,
                "Existing enrollment file differs; preserve it and inspect")
        return
    with path.open("x") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())

def materialize(inventory, request_file, monitor_file):
    inv = load(inventory/"hosts.yml")
    site = load(inventory/"group_vars/all/site.yml")
    request = load(request_file)
    p, future, monitor = enrollment(inv, site, request, load(monitor_file))
    state = Path(p["state_dir"])
    require(state.is_dir() and not state.is_symlink() and state.stat().st_uid == os.getuid()
            and state.stat().st_mode & 0o077 == 0, "Unsafe private add state")
    stamp = state/"add-plan.json"
    require(stamp.is_file() and not stamp.is_symlink() and json.loads(stamp.read_text()) == p,
            "Missing or changed add plan checkpoint")
    output = state/"enrollment"
    private_dir(output)
    private_dir(output/"inventory")
    private_dir(output/"inventory/group_vars")
    private_dir(output/"inventory/group_vars/all")
    write_exact(output/"inventory/hosts.yml", inv)
    write_exact(output/"inventory/group_vars/all/site.yml", future)
    write_exact(output/"monitoring.yml", monitor)
    return output

if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("inventory", type=Path)
    parser.add_argument("request", type=Path)
    parser.add_argument("monitoring", type=Path)
    a = parser.parse_args()
    try:
        print(materialize(a.inventory, a.request, a.monitoring))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, "STOP: "+str(exc)+"\n")

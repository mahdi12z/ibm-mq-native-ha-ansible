#!/usr/bin/env python3
"""Prepare private Grafana variables from the approved combined inventory."""
import argparse
import ipaddress
import json
from pathlib import Path
import subprocess
import yaml


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--grafana-host", required=True)
    parser.add_argument("--primary", required=True)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--prom-config", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--network-bind", action="store_true")
    args = parser.parse_args()
    inventory = json.loads(subprocess.check_output(
        ["ansible-inventory", "-i", str(args.inventory), "--list"], text=True))
    hosts = inventory["_meta"]["hostvars"]
    nodes = inventory["mq_nodes"]["hosts"]
    if args.primary not in nodes or args.grafana_host not in hosts:
        raise SystemExit("STOP: selected hosts not in inventory")
    for node in nodes + [args.grafana_host]:
        ip = ipaddress.ip_address(hosts[node]["ansible_host"])
        if ip.version != 4 or ip.is_loopback or ip.is_unspecified:
            raise SystemExit("STOP: expected inventory network IPv4")
    prom = yaml.safe_load(args.prom_config.read_text())
    port = int(prom["mq_prometheus_listen"].split(":")[-1])
    if not 1024 <= port <= 65535:
        raise SystemExit("STOP: invalid Prometheus port")
    bundle = args.bundle.resolve()
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=bundle, check=True)
    packages = list(bundle.glob("grafana_*.deb"))
    if len(packages) != 1:
        raise SystemExit("STOP: expected one Grafana package")
    def field(name):
        return subprocess.check_output(
            ["dpkg-deb", "-f", str(packages[0]), name], text=True).strip()
    if field("Package") != "grafana" or field("Architecture") != "amd64":
        raise SystemExit("STOP: unexpected package")
    example = Path(__file__).resolve().with_name("example.yml")
    cfg = yaml.safe_load(example.read_text())
    cfg.update({
        "grafana_deb_dir": str(bundle),
        "grafana_package_version": field("Version"),
        "grafana_prometheus_url": "http://%s:%d" % (hosts[args.primary]["ansible_host"], port),
        "grafana_federation_datasources_enabled": True,
        "grafana_primary_prometheus_node": args.primary,
        "grafana_prometheus_peer_port": port,
        "grafana_http_address": hosts[args.grafana_host]["ansible_host"] if args.network_bind else "127.0.0.1",
        "grafana_allow_remote_http": args.network_bind,
    })
    out = args.output_dir.resolve()
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    for name, data in (
        ("inventory.yml", {"all": {"children": {"grafana_nodes": {"hosts": {args.grafana_host: {}}}}}}),
        ("config.yml", cfg),
    ):
        path = out / name
        with path.open("x") as stream:
            path.chmod(0o600)
            yaml.safe_dump(data, stream, sort_keys=False)
    print("Prepared:", out)


if __name__ == "__main__":
    main()

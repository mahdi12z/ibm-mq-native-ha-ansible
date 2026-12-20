#!/usr/bin/env python3
"""Read-only Prometheus HTTP service discovery for local IBM MQ Native HA roles."""
import argparse
import ipaddress
import http.client
import json
import os
import stat
import re
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


FIELD = re.compile(r"([A-Z]+)\(([^)]*)\)")


def parse_nativeha(output, qm):
    lines = output.splitlines()
    headers = [line.strip() for line in lines if line.strip().startswith("QMNAME(")]
    if len(headers) != 1:
        raise ValueError("ambiguous QM state")
    fields = dict(FIELD.findall(headers[0]))
    if fields.get("QMNAME") != qm or not fields.get("INSTANCE") or fields.get("ROLE") not in {"Active", "Replica"}:
        raise ValueError("unrecognized queue manager state")
    quorum = re.fullmatch(r"(\d+)/(\d+)", fields.get("QUORUM", ""))
    if not quorum:
        raise ValueError("missing quorum state")
    members, total = map(int, quorum.groups())
    if total != 3 or members < 2 or members > total:
        raise ValueError("quorum is not sufficient")
    local = [dict(FIELD.findall(line.strip())) for line in lines if line.strip().startswith("INSTANCE(")]
    local = [item for item in local if item.get("INSTANCE") == fields.get("INSTANCE")]
    if len(local) != 1 or local[0].get("ROLE") != fields["ROLE"]:
        raise ValueError("local instance state is missing or inconsistent")
    healthy = fields.get("INSYNC") == "yes" and local[0].get("INSYNC") == "yes" and local[0].get("HASTATUS") == "Normal"
    return {"role": fields["ROLE"], "healthy": healthy, "quorum_members": members, "quorum_total": total}


def known_preempted(output, status, qm):
    headers = [dict(FIELD.findall(line.strip())) for line in output.splitlines()
               if line.strip().startswith("QMNAME(")]
    states = [dict(FIELD.findall(line.strip())) for line in status.splitlines()
              if line.strip().startswith("QMNAME(")]
    return (len(headers) == len(states) == 1 and headers[0].get("QMNAME") == qm
            and headers[0].get("ROLE") == "Unknown" and headers[0].get("QUORUM") == "0/3"
            and headers[0].get("INSYNC") == "no" and states[0].get("QMNAME") == qm
            and states[0].get("STATUS") == "Ended preemptively")


def read_state(mq_bin, qm):
    result = subprocess.run(
        [str(Path(mq_bin) / "dspmq"), "-m", qm, "-o", "nativeha", "-x"],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=8, check=False,
    )
    if result.returncode:
        raise RuntimeError("dspmq failed")
    try:
        return parse_nativeha(result.stdout, qm)
    except ValueError:
        # Only the exact documented local non-running state is accepted as non-active.
        status = subprocess.run([str(Path(mq_bin)/"dspmq"), "-m", qm, "-o", "status"],
                                text=True, capture_output=True, timeout=8, check=True)
        if known_preempted(result.stdout, status.stdout, qm):
            return {"role":"Unknown","healthy":False,"quorum_members":0,"quorum_total":3}
        raise


def load_config(path):
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ValueError("invalid discovery config")
    data = json.loads(p.read_text())
    if not isinstance(data, dict) or not isinstance(data.get("qms"), list) or not data["qms"]:
        raise ValueError("invalid discovery config schema")
    if not isinstance(data.get("allowed_cidrs"), list):
        raise ValueError("allowed_cidrs must be a list")
    networks = [ipaddress.ip_network(value, strict=False) for value in data["allowed_cidrs"]]
    names = set()
    ports = set()
    for item in data["qms"]:
        name, port = item.get("name"), item.get("port")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", name) or name in names:
            raise ValueError("invalid or duplicate queue manager")
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("invalid exporter port")
        if port in ports:
            raise ValueError("duplicate exporter port")
        names.add(name)
        ports.add(port)
    proxy = data.get("proxy_exporters", False)
    if type(proxy) is not bool:
        raise ValueError("invalid exporter proxy option")
    if any(n.prefixlen == 0 for n in networks):
        raise ValueError("unrestricted scraper networks are not allowed")
    if proxy and (type(data.get("discovery_port")) is not int
                  or not 1024 <= data["discovery_port"] <= 65535
                  or data["discovery_port"] in ports):
        raise ValueError("invalid exporter proxy port")
    address = data.get("advertise_address")
    if not isinstance(address, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", address):
        raise ValueError("invalid advertise_address")
    if "collector_textdir" in data:
        directory = data["collector_textdir"]
        age = data.get("collector_max_age_seconds", 60)
        if not isinstance(directory, str) or not Path(directory).is_absolute():
            raise ValueError("invalid collector directory")
        if type(age) is not int or not 15 <= age <= 120:
            raise ValueError("invalid collector max age")
    # Local health checks must work even when a remote scraper ACL is configured.
    networks.extend([ipaddress.ip_network("127.0.0.1/32"), ipaddress.ip_network("::1/128")])
    return data, networks


def read_collector_state(config, name):
    """Read the root-published atomic textfile, never reuse stale state."""
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", name):
        raise ValueError("invalid queue manager")
    path = Path(config["collector_textdir"]) / f"ibm_mq_nativeha_{name}.prom"
    # Refuse symlinks, pipes, devices and writable-by-other-users snapshots.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="ascii") as source:
        st = os.fstat(source.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o022:
            raise ValueError("unsafe collector snapshot")
        data = source.read(8193)
    if len(data) > 8192:
        raise ValueError("oversized collector snapshot")
    fields = {}
    boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    boot_comments = [line for line in data.splitlines() if line.startswith("# boot_id ")]
    if boot_comments != ["# boot_id " + boot_id]:
        raise ValueError("collector snapshot from another boot or missing boot identity")
    pattern = re.compile(r'mq_nativeha_([a-z_]+)\{qmgr="' + re.escape(name) + r'"\} ([0-9]+)')
    for line in data.splitlines():
        if line.startswith(("# TYPE mq_nativeha_", "# boot_id ")):
            continue
        match = pattern.fullmatch(line)
        if match is None or match[1] in fields:
            raise ValueError("invalid or duplicate collector sample")
        fields[match[1]] = int(match[2])
    if fields.get("collection_success") != 1:
        raise ValueError("collector failed")
    age = int(time.time()) - fields.get("last_collection_timestamp_seconds", -1)
    if not 0 <= age < config.get("collector_max_age_seconds", 60):
        raise ValueError("collector stale")
    if any(fields.get(k) not in {0, 1} for k in ("active", "in_sync", "normal")):
        raise ValueError("invalid role gauges")
    total = fields.get("quorum_total")
    members = fields.get("quorum_members")
    if total != 3 or members not in {0, 1, 2, 3}:
        raise ValueError("invalid collector quorum")
    return {"role": "Active" if fields["active"] else "Replica",
            "healthy": fields["in_sync"] == fields["normal"] == 1 and members >= 2,
            "quorum_members": members, "quorum_total": total}


def collect(config):
    groups, metrics, success = [], [], True
    now = int(time.time())
    for item in config["qms"]:
        name = item["name"]
        try:
            # Older private discovery configs remain readable until the add-on is reapplied.
            if "collector_textdir" in config:
                state = read_collector_state(config, name)
            else:
                state = read_state(config["mq_bin"], name)
            active = int(state["role"] == "Active" and state["healthy"])
            collected = 1
        except Exception:
            success = False
            active = 0
            collected = 0
        metrics.append(f'mq_http_sd_qmgr_active{{qmgr="{name}"}} {active}')
        metrics.append(f'mq_http_sd_qmgr_collection_success{{qmgr="{name}"}} {collected}')
        if active:
            target = f'{config["advertise_address"]}:{item["port"]}'
            labels = {"cluster": config["cluster"], "qmgr": name, "role": "Active"}
            if config.get("proxy_exporters", False):
                labels.update({"__metrics_path__": f"/qmgr/{name}/metrics", "instance": target})
                target = f'{config["advertise_address"]}:{config["discovery_port"]}'
            groups.append({"targets": [target], "labels": labels})
    metrics.extend([
        f"mq_http_sd_up {1 if success else 0}",
        f"mq_http_sd_last_refresh_timestamp_seconds {now}",
    ])
    return groups, "\n".join(metrics) + "\n"


def proxy_metrics(config, name):
    item = next((q for q in config["qms"] if q["name"] == name), None)
    if item is None:
        raise KeyError("unapproved QM")
    def active():
        if "collector_textdir" in config:
            snapshot = read_collector_state(config, name)
            if snapshot["role"] != "Active" or not snapshot["healthy"]:
                return False
        state = read_state(config["mq_bin"], name)
        return state["role"] == "Active" and state["healthy"]
    if not active():
        raise ValueError("not a healthy Active")
    # Fixed loopback endpoint from approved inventory. No redirects, host input or query forwarding.
    conn = http.client.HTTPConnection("127.0.0.1", item["port"], timeout=8)
    try:
        conn.request("GET", "/metrics", headers={"Accept":"text/plain"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("exporter unavailable")
        body = response.read(16*1024*1024 + 1)
        if len(body) > 16*1024*1024 or not active():
            raise ValueError("oversized or stale exporter response")
        return body
    finally:
        conn.close()


def make_handler(config, networks):
    class Handler(BaseHTTPRequestHandler):
        server_version = "MQNativeHADiscovery"
        sys_version = ""

        def do_GET(self):
            try:
                remote = ipaddress.ip_address(self.client_address[0])
            except ValueError:
                self.send_error(403)
                return
            if not any(remote in network for network in networks):
                self.send_error(403)
                return
            qm_path = re.fullmatch(r"/qmgr/([A-Z][A-Z0-9_]{0,47})/metrics", self.path)
            if self.path not in {"/discovery", "/metrics"} and not (config.get("proxy_exporters") and qm_path):
                self.send_error(404)
                return
            try:
                if qm_path:
                    body = proxy_metrics(config, qm_path[1])
                    content_type = "text/plain; version=0.0.4; charset=utf-8"
                else:
                    groups, metrics = collect(config)
                    if self.path == "/discovery":
                        body = json.dumps(groups, separators=(",", ":")).encode()
                        content_type = "application/json"
                    else:
                        body = metrics.encode()
                        content_type = "text/plain; version=0.0.4; charset=utf-8"
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except Exception:
                self.send_error(503)

        def log_message(self, fmt, *args):
            # Journald receives status only; no credentials or configuration are logged.
            super().log_message(fmt, *args)

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9160)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        raise SystemExit("invalid listen port")
    config, networks = load_config(args.config)
    server = ThreadingHTTPServer((args.bind, args.port), make_handler(config, networks))
    server.daemon_threads = True
    server.serve_forever()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""MQ Native HA monitoring: legacy per-QM reconciliation + dynamic discovery.
No MQ object, authorization, queue manager lifecycle or application changes.
Root reconciliation and unprivileged HTTP/exporter modes are separate processes.
"""
import argparse
import fcntl
import http.server
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

NAME = re.compile(r"[A-Za-z0-9_.-]{1,48}\Z")
MQ_BIN = os.environ.get("MQ_BIN", "/opt/mqm/bin/dspmq")
EXPORTER = os.environ.get("MQ_EXPORTER", "/opt/mq-exporter/mq_prometheus")
TEXT = Path(os.environ.get("MQ_TEXTFILE_DIR", "/var/lib/ibm-mq-monitoring/textfile"))
STATE = Path(os.environ.get("MQ_DISCOVERY_STATE", "/var/lib/ibm-mq-monitoring/discovery"))
PORTS = STATE / "ports.json"
SNAPSHOT = STATE / "snapshot.json"
FIRST = int(os.environ.get("MQ_PORT_FIRST", "19157"))
LAST = int(os.environ.get("MQ_PORT_LAST", "20156"))
HTTP_PORT = int(os.environ.get("MQ_DISCOVERY_PORT", "9160"))
MAX_AGE = int(os.environ.get("MQ_DISCOVERY_MAX_AGE", "90"))
LEGACY_PREFIX = "ibm-mq-prometheus@"
AUTO_PREFIX = "ibm-mq-prometheus-auto@"


def name_ok(q):
    return isinstance(q, str) and NAME.fullmatch(q) is not None and q not in (".", "..")


def legacy_ports():
    result = {}
    for item in filter(None, os.environ.get("MQ_LEGACY_PORTS", "").split(",")):
        q, p = item.split("=", 1)
        p = int(p)
        if not name_ok(q) or not 1024 <= p <= 65535 or p in result.values() or q in result:
            raise ValueError("Invalid MQ_LEGACY_PORTS")
        result[q] = p
    return result


def command(args, timeout=10, allowed=(0,)):
    r = subprocess.run(args, text=True, capture_output=True, timeout=timeout,
                       env={**os.environ, "LC_ALL": "C"})
    if r.returncode not in allowed:
        raise RuntimeError(f"{args[0]} rc={r.returncode}: {r.stderr.strip()[:500]}")
    return r.stdout


def dspmq(*args):
    return command(["/usr/sbin/runuser", "-u", "mqm", "--", MQ_BIN, *args], allowed=(0, 5))


def fields(line):
    return dict(re.findall(r"([A-Z]+)\(([^)]*)\)", line))


def discover_status(output):
    rows = {}
    for line in output.splitlines():
        if line.lstrip().startswith("QMNAME("):
            row = fields(line)
            q = row.get("QMNAME", "")
            if not name_ok(q) or q in rows:
                raise ValueError(f"Unsupported or duplicate QM name: {q!r}")
            rows[q] = row
    if output.strip() and not rows:
        raise ValueError("Unrecognized non-empty dspmq output")
    return rows


def discover(output):
    return sorted(discover_status(output))


def parse_ha(q, output, local_status=None):
    lines = output.splitlines()
    header = next((fields(line) for line in lines if line.lstrip().startswith("QMNAME(")
                   and fields(line).get("QMNAME") == q), {})
    role = header.get("ROLE", "").lower()
    quorum = re.fullmatch(r"(\d+)/(\d+)", header.get("QUORUM", ""))
    sync = header.get("INSYNC", "").lower()
    if role not in ("active", "replica") or not quorum or sync not in ("yes", "no"):
        # A local instance reported as Ended preemptively is unavailable, never Active.
        if (role == "unknown" and local_status and
                local_status.strip().casefold() == "ended preemptively"):
            return {"active": 0, "in_sync": 0, "quorum_members": 0,
                    "quorum_total": 3, "ha_state_valid": 0,
                    "local_qm_running": 0}
        raise ValueError("Unknown Native HA role, quorum or sync status")
    members, total = map(int, quorum.groups())
    if total != 3 or not 0 <= members <= total:
        raise ValueError("Expected a three-instance Native HA group")
    result = {"active": int(role == "active"), "in_sync": int(sync == "yes"),
              "quorum_members": members, "quorum_total": total,
              "ha_state_valid": 1, "local_qm_running": 1}
    for line in lines:
        if not line.lstrip().startswith("INSTANCE("):
            continue
        instance = fields(line)
        if instance.get("INSTANCE") != header.get("INSTANCE"):
            continue
        backlog = instance.get("BACKLOG", "")
        if backlog.isdigit():
            result["backlog_kilobytes"] = int(backlog)
        status = instance.get("HASTATUS")
        if status and status.lower() != "unknown":
            result["normal"] = int(status.lower() == "normal")
        break
    return result


def atomic(path, content):
    fd, tmp = tempfile.mkstemp(prefix=".mq-monitor-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(), 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json(path, value):
    atomic(path, json.dumps(value, sort_keys=True) + "\n")


def read_json(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        if default is not None:
            return default
        raise


def publish(q, metrics):
    # Retain exact original metric names and qmgr label for existing dashboards.
    atomic(TEXT / f"ibm_mq_nativeha_{q}.prom", "".join(
        f'# TYPE mq_nativeha_{k} gauge\nmq_nativeha_{k}{{qmgr="{q}"}} {v}\n'
        for k, v in metrics.items()))


def unit(q, legacy):
    return (LEGACY_PREFIX if legacy else AUTO_PREFIX) + q + ".service"


def action(u, verb):
    command(["/usr/bin/systemctl", "--no-block", verb, u])


def running(u):
    try:
        return command(["/usr/bin/systemctl", "is-active", u]).strip() == "active"
    except (RuntimeError, subprocess.SubprocessError, OSError):
        return False


def starting_or_running(u):
    try:
        return command(["/usr/bin/systemctl", "show", "-p", "ActiveState", "--value", u]).strip() in ("active", "activating", "reloading")
    except (RuntimeError, subprocess.SubprocessError, OSError):
        return False


def allowed_active(state):
    return state.get("active") == 1 and state.get("quorum_members", 0) >= 2


def reconcile_one(q, u, port=None, local_status=None):
    state = {}
    try:
        state = parse_ha(q, dspmq("-m", q, "-o", "nativeha", "-x"),
                         local_status=local_status)
        state["collection_success"] = 1
    except Exception as exc:
        print(f"{q}: HA collection failed: {exc}", file=sys.stderr, flush=True)
        state = {"collection_success": 0}
    desired = "start" if state["collection_success"] and allowed_active(state) else "stop"
    try:
        # Do not request a new listener on an occupied port if unit is stopped.
        if desired == "start" and port is not None and not starting_or_running(u) and not port_free(port):
            raise RuntimeError(f"Loopback port {port} is occupied; refusing start")
        action(u, desired)
        state["control_success"] = 1
    except Exception as exc:
        print(f"{q}: exporter control failed: {exc}", file=sys.stderr, flush=True)
        state = {"collection_success": 0, "control_success": 0}
        if desired == "start":
            try:
                action(u, "stop")
            except Exception:
                pass
    state["last_collection_timestamp_seconds"] = int(time.time())
    publish(q, state)
    print(f"QM={q} ACTIVE={state.get('active', 'unknown')} "
          f"QUORUM={state.get('quorum_members', '?')}/{state.get('quorum_total', '?')} "
          f"ACTION={desired} SUCCESS={state['collection_success']}", flush=True)
    return state


def port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def validate_ports(ports, legacy):
    if not isinstance(ports, dict) or not 1024 <= FIRST <= LAST <= 65535:
        raise ValueError("Invalid port ledger/range")
    used = {HTTP_PORT, *legacy.values()}
    for q, p in ports.items():
        if not name_ok(q) or type(p) is not int or not FIRST <= p <= LAST or p in used or q in legacy:
            raise ValueError("Invalid or conflicting reserved port ledger")
        used.add(p)


def reserve(q, ports, legacy):
    if q in ports:
        return ports[q]
    used = {HTTP_PORT, *legacy.values(), *ports.values()}
    for p in range(FIRST, LAST + 1):
        if p not in used and port_free(p):
            ports[q] = p
            # Persist before requesting any service start; never reuse deleted QM ports implicitly.
            write_json(PORTS, ports)
            return p
    raise RuntimeError("No available exporter port in configured range")


def reconcile_all():
    start = int(time.time())
    legacy = legacy_ports()
    ports = read_json(PORTS, {})
    validate_ports(ports, legacy)
    try:
        status_rows = discover_status(dspmq("-o", "status"))
        names = sorted(status_rows)
    except Exception as exc:
        # Retain last target inventory, fail closed, and do not infer deletion on an error.
        previous = read_json(SNAPSHOT, {"qms": {}, "timestamp": 0})
        old = previous.get("qms", {})
        for q in sorted(set(ports) | set(legacy)):
            try:
                action(unit(q, q in legacy), "stop")
                publish(q, {"collection_success": 0, "last_collection_timestamp_seconds": int(time.time())})
            except Exception as e:
                print(f"{q}: fail-closed action failed: {e}", file=sys.stderr)
        write_json(SNAPSHOT, {"success": 0, "timestamp": previous.get("timestamp", 0), "qms": old})
        raise RuntimeError(f"QM discovery failed: {exc}") from exc
    rows = {}
    failed = False
    for q in names:
        is_legacy = q in legacy
        u = unit(q, is_legacy)
        try:
            p = legacy[q] if is_legacy else reserve(q, ports, legacy)
            s = reconcile_one(q, u, None if is_legacy else p,
                              local_status=status_rows[q].get("STATUS"))
            rows[q] = {"port": p, "legacy": is_legacy, "state": s}
            failed |= not bool(s.get("collection_success") and s.get("control_success"))
        except Exception as exc:
            failed = True
            print(f"{q}: reconciliation failed: {exc}", file=sys.stderr)
            try:
                action(u, "stop")
                publish(q, {"collection_success": 0, "last_collection_timestamp_seconds": int(time.time())})
            except Exception as e:
                print(f"{q}: fail-closed action failed: {e}", file=sys.stderr)
            rows[q] = {"port": legacy.get(q, ports.get(q)), "legacy": is_legacy,
                       "state": {"collection_success": 0, "control_success": 0}}
    # Stop only previously owned dynamic services for actually removed QMs.
    # Legacy services remain operator-managed, except for role-based control above.
    for q in sorted(set(ports) - set(names)):
        try:
            action(unit(q, False), "stop")
            (TEXT / f"ibm_mq_nativeha_{q}.prom").unlink(missing_ok=True)
        except Exception as exc:
            failed = True
            print(f"{q}: removal reconciliation failed: {exc}", file=sys.stderr)
    # Do not delete legacy metric files automatically. Existing legacy timers can still run.
    write_json(SNAPSHOT, {"success": 1, "timestamp": start, "qms": rows})
    return int(failed)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def fresh(snapshot):
    age = time.time() - snapshot.get("timestamp", 0)
    return snapshot.get("success") == 1 and 0 <= age <= MAX_AGE


def groups(snapshot, address, include_legacy):
    return [{"targets": [f"{address}:{HTTP_PORT}"], "labels": {
        "queue_manager": q, "node": socket.gethostname(),
        "__metrics_path__": f"/qm/{urllib.parse.quote(q, safe='')}/metrics"}}
        for q, row in sorted(snapshot.get("qms", {}).items())
        if name_ok(q) and (include_legacy or not row.get("legacy"))]


def gateway_metrics(snapshot):
    lines = ["# TYPE mq_discovery_success gauge", f"mq_discovery_success {int(fresh(snapshot))}",
             "# TYPE mq_discovery_last_success_timestamp_seconds gauge",
             f"mq_discovery_last_success_timestamp_seconds {snapshot.get('timestamp', 0)}"]
    for q, row in sorted(snapshot.get("qms", {}).items()):
        if name_ok(q):
            lines.append(f'mq_discovery_registered{{queue_manager="{q}"}} 1')
            st = row.get("state", {})
            if fresh(snapshot) and st.get("collection_success"):
                for key in ("active", "in_sync", "quorum_members", "quorum_total",
                            "ha_state_valid", "local_qm_running"):
                    if key in st:
                        metric = "quorum_configured" if key == "quorum_total" else key
                        lines.append(f'mq_discovery_{metric}{{queue_manager="{q}"}} {st[key]}')
            lines.append(f'mq_discovery_exporter_control_success{{queue_manager="{q}"}} '
                         f'{int(fresh(snapshot) and row.get("state", {}).get("control_success") == 1)}')
    return ("\n".join(lines) + "\n").encode()


class Handler(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def reply(self, body, status=200, ctype="text/plain; version=0.0.4; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            self.handle_get()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except (OSError, ValueError, KeyError) as exc:
            print(f"HTTP failure: {type(exc).__name__}", file=sys.stderr)
            self.reply(b"Monitoring state unavailable\n", 503)

    def handle_get(self):
        if not any(ipaddress.ip_address(self.client_address[0]) in n for n in self.server.networks):
            return self.reply(b"Forbidden\n", 403)
        s = read_json(SNAPSHOT, {"success": 0, "qms": {}, "timestamp": 0})
        if self.path == "/discovery":
            # HTTP SD retains previous targets on non-200, rather than deleting them on an error.
            if not fresh(s):
                return self.reply(b"Discovery stale or unavailable\n", 503)
            return self.reply(json.dumps(groups(s, self.server.address, self.server.include_legacy)).encode(),
                              ctype="application/json")
        if self.path == "/metrics":
            return self.reply(gateway_metrics(s))
        m = re.fullmatch(r"/qm/([^/]+)/metrics", self.path)
        if not m:
            return self.reply(b"Not found\n", 404)
        q = urllib.parse.unquote(m[1])
        row = s.get("qms", {}).get(q)
        if not name_ok(q) or not row or (row.get("legacy") and not self.server.include_legacy):
            return self.reply(b"Unknown QM\n", 404)
        st = row.get("state", {})
        if not fresh(s) or not st.get("collection_success") or not st.get("control_success"):
            return self.reply(b"HA state or exporter control unavailable\n", 503)
        if st.get("quorum_members", 0) < 2:
            return self.reply(b"No majority quorum\n", 503)
        if st.get("active") == 0:
            # Expected Replica: no object metrics. Do not equate scrape UP with MQ Active.
            return self.reply(b"mq_discovery_local_exporter_active 0\n")
        p = row.get("port")
        if not allowed_active(st) or type(p) is not int or not 1024 <= p <= 65535:
            return self.reply(b"Active exporter unavailable\n", 503)
        if row.get("legacy"):
            if legacy_ports().get(q) != p:
                return self.reply(b"Unexpected legacy port\n", 503)
        elif read_json(PORTS, {}).get(q) != p or not FIRST <= p <= LAST:
            return self.reply(b"Unexpected reserved port\n", 503)
        if not running(unit(q, row.get("legacy"))):
            return self.reply(b"Active exporter service unavailable\n", 503)
        try:
            with OPENER.open(f"http://127.0.0.1:{p}/metrics", timeout=7) as r:
                body = r.read(32 * 1024 * 1024 + 1)
                if len(body) > 32 * 1024 * 1024:
                    raise ValueError("Oversize exporter response")
                ctype = r.headers.get("Content-Type", "text/plain; version=0.0.4")
            if not body.strip():
                raise ValueError("Empty exporter response")
            return self.reply(body, ctype=ctype)
        except (OSError, ValueError):
            return self.reply(b"Active exporter scrape failed\n", 503)

    def log_message(self, *_):
        pass


def valid_advertise_host(value):
    if not isinstance(value, str) or not value or len(value) > 253:
        raise ValueError("MQ_ADVERTISE_HOST must be an IPv4 address or DNS hostname")
    try:
        return str(ipaddress.IPv4Address(value))
    except ipaddress.AddressValueError:
        label = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
        if not re.fullmatch(label + r"(?:\." + label + r")*", value):
            raise ValueError("MQ_ADVERTISE_HOST must be an IPv4 address or DNS hostname")
        return value


def serve():
    address = valid_advertise_host(os.environ["MQ_ADVERTISE_HOST"])
    networks = [ipaddress.ip_network(x.strip(), strict=False) for x in
                os.environ["MQ_ALLOWED_NETWORKS"].split(",") if x.strip()]
    if not networks or any(n.prefixlen == 0 for n in networks):
        raise ValueError("Explicit monitoring source IPs/subnets required")
    httpd = http.server.ThreadingHTTPServer((os.environ.get("MQ_DISCOVERY_BIND", "0.0.0.0"), HTTP_PORT), Handler)
    httpd.networks = networks + [ipaddress.ip_network("127.0.0.0/8")]
    httpd.address = address
    httpd.include_legacy = os.environ.get("MQ_DISCOVER_LEGACY", "0") == "1"
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()


def exporter(q):
    ports = read_json(PORTS)
    validate_ports(ports, legacy_ports())
    port = ports[q]
    args = [EXPORTER, "-ibmmq.queueManager=" + q, "-ibmmq.client=false",
            "-ibmmq.httpListenHost=127.0.0.1", "-ibmmq.httpListenPort=" + str(port),
            "-ibmmq.monitoredQueues=" + os.environ.get("MQ_MONITORED_QUEUES", "*,!SYSTEM.*"),
            "-ibmmq.monitoredChannels=" + os.environ.get("MQ_MONITORED_CHANNELS", "*"),
            "-ibmmq.useStatus=true"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("IBMMQ_") and
           k not in ("MQSERVER", "MQCCDTURL", "MQCHLLIB", "MQCHLTAB")}
    os.execve(EXPORTER, args, env)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--all", action="store_true", help="Discover and reconcile all local Native HA QMs")
    mode.add_argument("--serve", action="store_true", help="Read-only HTTP SD and scrape gateway")
    mode.add_argument("--exporter", metavar="QM", help="Start a systemd-owned local binding exporter")
    mode.add_argument("qm", nargs="?", help="Legacy single-QM interface")
    a = p.parse_args()
    if a.serve:
        serve()
        return 0
    if a.exporter:
        if not name_ok(a.exporter):
            p.error("Invalid QM name")
        exporter(a.exporter)
        return 0
    if os.geteuid() != 0:
        p.error("Reconciliation must run as root")
    # Legacy timers and the all-QM timer serialize on the same lock.
    STATE.mkdir(mode=0o755, parents=True, exist_ok=True)
    with (STATE / "reconcile.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if a.all:
            return reconcile_all()
        if not name_ok(a.qm):
            p.error("Invalid QM name")
        s = reconcile_one(a.qm, unit(a.qm, True))
        return int(not (s.get("collection_success") and s.get("control_success")))


if __name__ == "__main__":
    sys.exit(main())
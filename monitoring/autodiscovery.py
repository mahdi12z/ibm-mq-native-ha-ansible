#!/usr/bin/env python3
"""Read-only, local IBM MQ Native HA inventory discovery with atomic state persistence.

This agent never creates or modifies queue managers, channels, OAM, certificates,
CCDTs, mqweb registrations, or exporter services. Unknown command output is
recorded as unknown; it is never interpreted as permission to reconcile.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
QM_RE = re.compile(r"[A-Z][A-Z0-9_]{0,47}\Z")
FIELD_RE = re.compile(r"([A-Z][A-Z0-9_]*)\(([^()]*)\)")
MAX_STATE_BYTES = 2 * 1024 * 1024
MIN_POLL_SECONDS = 10
MAX_POLL_SECONDS = 300


def valid_qm_name(value: Any) -> str:
    if not isinstance(value, str) or not QM_RE.fullmatch(value):
        raise ValueError("invalid queue manager name")
    return value


def parse_fields(line: str) -> dict[str, str]:
    pairs = FIELD_RE.findall(line)
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate fields in IBM MQ command output")
    return fields


def parse_local_qm_listing(output: str) -> list[str]:
    """Parse dspmq -o all output; reject malformed/duplicate QM headers."""
    names: list[str] = []
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped.startswith("QMNAME("):
            continue
        fields = parse_fields(stripped)
        name = valid_qm_name(fields.get("QMNAME"))
        names.append(name)
    if len(names) != len(set(names)):
        raise ValueError("duplicate queue manager in local dspmq listing")
    return sorted(names)


def parse_nativeha(output: str, qm: str) -> dict[str, Any]:
    """Validate a complete three-member local Native HA view."""
    qm = valid_qm_name(qm)
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    headers = [parse_fields(line) for line in lines if line.startswith("QMNAME(")]
    if len(headers) != 1:
        raise ValueError("ambiguous Native HA header")
    header = headers[0]
    if header.get("QMNAME") != qm:
        raise ValueError("Native HA response names a different queue manager")
    role = header.get("ROLE")
    local_instance = header.get("INSTANCE")
    if role not in {"Active", "Replica"} or not local_instance:
        raise ValueError("unknown local Native HA role or instance")
    quorum = re.fullmatch(r"([0-3])/3", header.get("QUORUM", ""))
    if not quorum:
        raise ValueError("invalid Native HA quorum")
    quorum_members = int(quorum.group(1))
    if header.get("INSYNC") not in {"yes", "no"}:
        raise ValueError("invalid Native HA synchronization state")
    members = [parse_fields(line) for line in lines if line.startswith("INSTANCE(")]
    if len(members) != 3:
        raise ValueError("Native HA view must contain exactly three members")
    instances = [m.get("INSTANCE") for m in members]
    if any(not x for x in instances) or len(set(instances)) != 3:
        raise ValueError("missing or duplicate Native HA instance")
    if any(m.get("ROLE") not in {"Active", "Replica"} for m in members):
        raise ValueError("unknown peer role")
    if sum(m["ROLE"] == "Active" for m in members) != 1:
        raise ValueError("Native HA view must identify exactly one Active")
    local = [m for m in members if m.get("INSTANCE") == local_instance]
    if len(local) != 1 or local[0].get("ROLE") != role:
        raise ValueError("local Native HA member is missing or inconsistent")
    if local[0].get("INSYNC") != header["INSYNC"]:
        raise ValueError("local synchronization state is inconsistent")
    backlog = local[0].get("BACKLOG")
    if backlog is None or not re.fullmatch(r"\d+", backlog):
        raise ValueError("invalid local replication backlog")
    if local[0].get("HASTATUS") not in {"Normal", "Warning", "Error"}:
        raise ValueError("unknown local Native HA health state")
    return {
        "classification": "nativeha", "qmgr": qm, "role": role,
        "local_instance": local_instance,
        "members": [{"instance": m["INSTANCE"], "role": m["ROLE"],
                     "in_sync": m.get("INSYNC") == "yes",
                     "ha_status": m.get("HASTATUS", "unknown")}
                    for m in sorted(members, key=lambda x: x["INSTANCE"])],
        "quorum_members": quorum_members, "quorum_total": 3,
        "in_sync": header["INSYNC"] == "yes",
        "backlog_kilobytes": int(backlog), "ha_status": local[0]["HASTATUS"],
        "group_lsn": header.get("GRPLSN"),
        "healthy_local_active": (role == "Active" and quorum_members >= 2
                                 and header["INSYNC"] == "yes"
                                 and local[0]["HASTATUS"] == "Normal"),
    }


def boot_id() -> str:
    try:
        value = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except OSError as exc:
        raise RuntimeError("cannot read kernel boot identity") from exc
    if not re.fullmatch(r"[0-9a-fA-F-]{16,64}", value):
        raise RuntimeError("invalid kernel boot identity")
    return value


def run_command(argv: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    if not argv or not all(isinstance(x, str) and x for x in argv):
        raise ValueError("invalid command arguments")
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}
    mq_bin = Path(argv[0]).parent
    install_root = mq_bin.parent
    library_dirs = [str(install_root / "lib64"), str(install_root / "lib")]
    env["LD_LIBRARY_PATH"] = ":".join(p for p in library_dirs if Path(p).is_dir())
    return subprocess.run(argv, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, check=False, env=env)


def discover(mq_bin: str, timeout: int = 8) -> dict[str, Any]:
    binary_dir = Path(mq_bin)
    dspmq = binary_dir / "dspmq"
    if not binary_dir.is_absolute() or not dspmq.is_file() or dspmq.is_symlink():
        raise ValueError("invalid IBM MQ binary directory")
    listing = run_command([str(dspmq), "-o", "all"], timeout)
    if listing.returncode != 0:
        raise RuntimeError("local queue manager enumeration failed")
    names = parse_local_qm_listing(listing.stdout)
    observations = []
    for name in names:
        result = run_command([str(dspmq), "-m", name, "-o", "nativeha", "-x"], timeout)
        if result.returncode != 0:
            observations.append({"qmgr": name, "classification": "unknown",
                                 "state": "unknown", "reason": "nativeha_query_failed"})
            continue
        try:
            state = parse_nativeha(result.stdout, name)
        except ValueError:
            observations.append({"qmgr": name, "classification": "unknown",
                                 "state": "unknown", "reason": "nativeha_output_unrecognized"})
            continue
        state["state"] = "observed"
        observations.append(state)
    return {"schema_version": SCHEMA_VERSION, "node": socket.gethostname(),
            "boot_id": boot_id(), "observed_at_epoch": int(time.time()),
            "queue_managers": observations}


def validate_state(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict) or state.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported discovery state schema")
    if not isinstance(state.get("node"), str) or not state["node"]:
        raise ValueError("invalid node identity")
    if not isinstance(state.get("boot_id"), str) or not re.fullmatch(r"[0-9a-fA-F-]{16,64}", state["boot_id"]):
        raise ValueError("invalid boot identity")
    if type(state.get("observed_at_epoch")) is not int or state["observed_at_epoch"] < 0:
        raise ValueError("invalid observation timestamp")
    qms = state.get("queue_managers")
    if not isinstance(qms, list):
        raise ValueError("invalid queue manager observations")
    seen = set()
    for item in qms:
        if not isinstance(item, dict):
            raise ValueError("invalid queue manager observation")
        name = valid_qm_name(item.get("qmgr"))
        if name in seen:
            raise ValueError("duplicate queue manager observation")
        seen.add(name)
        if item.get("classification") not in {"nativeha", "unknown"}:
            raise ValueError("invalid queue manager classification")
        if item.get("state") not in {"observed", "unknown"}:
            raise ValueError("invalid queue manager state")
        if item["classification"] == "nativeha":
            if item["state"] != "observed":
                raise ValueError("Native HA observation state mismatch")
            if item.get("role") not in {"Active", "Replica"}:
                raise ValueError("invalid Native HA role in state")
            if not isinstance(item.get("local_instance"), str) or not item["local_instance"]:
                raise ValueError("invalid Native HA local instance")
            if type(item.get("quorum_members")) is not int or item["quorum_members"] not in {0, 1, 2, 3}:
                raise ValueError("invalid Native HA quorum member count")
            if item.get("quorum_total") != 3:
                raise ValueError("invalid Native HA quorum total")
            if type(item.get("in_sync")) is not bool or type(item.get("healthy_local_active")) is not bool:
                raise ValueError("invalid Native HA health flags")
            if type(item.get("backlog_kilobytes")) is not int or item["backlog_kilobytes"] < 0:
                raise ValueError("invalid Native HA backlog")
            if item.get("ha_status") not in {"Normal", "Warning", "Error"}:
                raise ValueError("invalid Native HA health status")
            members = item.get("members")
            if not isinstance(members, list) or len(members) != 3:
                raise ValueError("invalid Native HA member list")
            member_ids = []
            for member in members:
                if not isinstance(member, dict) or not isinstance(member.get("instance"), str) or not member["instance"]:
                    raise ValueError("invalid Native HA member")
                if member.get("role") not in {"Active", "Replica"}:
                    raise ValueError("invalid Native HA peer role")
                if type(member.get("in_sync")) is not bool or member.get("ha_status") not in {"Normal", "Warning", "Error", "unknown"}:
                    raise ValueError("invalid Native HA peer health")
                member_ids.append(member["instance"])
            if len(set(member_ids)) != 3 or item["local_instance"] not in member_ids:
                raise ValueError("duplicate or missing Native HA member")
            if item.get("group_lsn") is not None and not isinstance(item.get("group_lsn"), str):
                raise ValueError("invalid Native HA group LSN")
        else:
            if item["state"] != "unknown" or item.get("reason") not in {
                "nativeha_query_failed", "nativeha_output_unrecognized"
            }:
                raise ValueError("unknown observation state mismatch")
    return state


def load_state(path: str | Path) -> dict[str, Any] | None:
    target = Path(path)
    if target.is_symlink():
        raise ValueError("discovery state must not be a symlink")
    try:
        fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "r", encoding="utf-8") as source:
        st = os.fstat(source.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError("discovery state must be a private regular file owned by the service user")
        if st.st_size > MAX_STATE_BYTES:
            raise ValueError("discovery state exceeds size limit")
        raw = source.read(MAX_STATE_BYTES + 1)
    if len(raw) > MAX_STATE_BYTES:
        raise ValueError("discovery state exceeds size limit")
    try:
        return validate_state(json.loads(raw))
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError("discovery state is corrupt") from exc


def atomic_write_state(path: str | Path, state: dict[str, Any]) -> None:
    state = validate_state(state)
    target = Path(path)
    parent = target.parent
    if parent.is_symlink() or not parent.is_dir():
        raise ValueError("discovery state directory must exist and must not be a symlink")
    parent_stat = parent.stat()
    if parent_stat.st_uid != os.geteuid() or parent_stat.st_mode & 0o022:
        raise ValueError("discovery state directory must be owned by the service user and not writable by others")
    encoded = (json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    if len(encoded) > MAX_STATE_BYTES:
        raise ValueError("discovery state exceeds size limit")
    fd, temp_name = tempfile.mkstemp(prefix=".autodiscovery-", dir=str(parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
        dir_fd = os.open(parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def poll_once(config: dict[str, Any]) -> dict[str, Any]:
    mq_bin, state_file = config.get("mq_bin"), config.get("state_file")
    if not isinstance(mq_bin, str) or not isinstance(state_file, str) or not Path(state_file).is_absolute():
        raise ValueError("mq_bin and absolute state_file are required")
    state = discover(mq_bin)
    atomic_write_state(state_file, state)
    return state


def load_config(path: str) -> dict[str, Any]:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ValueError("invalid autodiscovery config")
    config_stat = p.stat()
    if config_stat.st_uid != 0 or config_stat.st_mode & 0o022:
        raise ValueError("autodiscovery config must be root-owned and not writable by group or others")
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("invalid autodiscovery config")
    interval = data.get("poll_interval_seconds", 30)
    if type(interval) is not int or not MIN_POLL_SECONDS <= interval <= MAX_POLL_SECONDS:
        raise ValueError("poll interval outside safe bounds")
    if not isinstance(data.get("mq_bin"), str) or not isinstance(data.get("state_file"), str):
        raise ValueError("mq_bin and state_file are required")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    config = load_config(args.config)
    lock_path = Path(config["state_file"] + ".lock")
    if lock_path.parent.is_symlink() or not lock_path.parent.is_dir():
        raise SystemExit("unsafe state directory")
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    lock_stat = os.fstat(lock_fd)
    if not stat.S_ISREG(lock_stat.st_mode) or lock_stat.st_uid != os.geteuid() or lock_stat.st_mode & 0o077:
        os.close(lock_fd)
        raise SystemExit("unsafe autodiscovery lock file")
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("another autodiscovery instance is running")
        while True:
            try:
                state = poll_once(config)
                print(json.dumps({"event": "discovery_complete",
                                  "qmgr_count": len(state["queue_managers"]),
                                  "unknown_count": sum(x["state"] == "unknown" for x in state["queue_managers"])}),
                      flush=True)
            except Exception as exc:
                print(json.dumps({"event": "discovery_failed", "error": type(exc).__name__}),
                      file=sys.stderr, flush=True)
                if args.once:
                    return 1
            if args.once:
                return 0
            time.sleep(config.get("poll_interval_seconds", 30))
    finally:
        os.close(lock_fd)


if __name__ == "__main__":
    raise SystemExit(main())

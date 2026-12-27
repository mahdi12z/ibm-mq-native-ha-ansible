#!/usr/bin/env python3
"""Read-only, local IBM MQ Native HA inventory discovery with atomic state persistence.

This agent never creates or modifies queue managers, channels, OAM, certificates,
CCDTs, mqweb registrations, or exporter services. Unknown command output is
recorded as unknown; it is never interpreted as permission to reconcile.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import socket
import signal
import threading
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


def normalize_yes_no(value: str | None) -> bool | None:
    if value is None:
        return None
    lowered = value.strip().lower()
    if lowered == "yes":
        return True
    if lowered == "no":
        return False
    return None


def parse_nativeha(output: str, qm: str) -> dict[str, Any]:
    """Parse documented IBM MQ 10 Native HA output without promoting ambiguity."""
    qm = valid_qm_name(qm)
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    headers = [parse_fields(line) for line in lines if line.startswith("QMNAME(")]
    if len(headers) != 1:
        raise ValueError("ambiguous Native HA header")
    header = headers[0]
    if header.get("QMNAME") != qm:
        raise ValueError("Native HA response names a different queue manager")

    role = header.get("ROLE")
    known_roles = {"Active", "Replica", "Unknown", "Leader", "Not configured"}
    if role not in known_roles:
        raise ValueError("unrecognized Native HA role")
    group_role = header.get("GRPROLE") or None
    known_group_roles = {"Live", "Recovery", "Pending live", "Pending recovery",
                         "Unknown", "Not configured"}
    if group_role is not None and group_role not in known_group_roles:
        raise ValueError("unrecognized Native HA group role")

    # IBM documents ROLE(Not configured) and GRPROLE(Not configured) for
    # queue managers that are not configured for Native HA. Do not infer this
    # state from a nonzero command exit or an unrecognized response.
    if role == "Not configured" or group_role == "Not configured":
        return {
            "classification": "not_nativeha",
            "state": "not_nativeha",
            "qmgr": qm,
            "role": "Not configured",
            "group_role": group_role,
            "reason": "nativeha_not_configured",
        }

    quorum_match = re.fullmatch(r"(\d+)/(\d+)", header.get("QUORUM", ""))
    if not quorum_match:
        raise ValueError("invalid Native HA quorum")
    quorum_members, quorum_total = map(int, quorum_match.groups())
    if quorum_total != 3 or not 0 <= quorum_members <= quorum_total:
        raise ValueError("unexpected Native HA group size or quorum")

    header_sync = normalize_yes_no(header.get("INSYNC"))
    if header_sync is None:
        raise ValueError("invalid Native HA synchronization state")

    member_lines = [line for line in lines if line.startswith("INSTANCE(")]
    members: list[dict[str, Any]] = []
    local_instance = header.get("INSTANCE") or None
    backlog_kb: int | None = None
    local_status = "Unknown"
    allowed_statuses = {"Normal", "Checking", "Synchronizing", "Rebasing",
                        "Disk full", "Disconnected", "Unknown"}

    for line in member_lines:
        fields = parse_fields(line)
        instance = fields.get("INSTANCE")
        member_role = fields.get("ROLE")
        member_sync = normalize_yes_no(fields.get("INSYNC"))
        status = fields.get("HASTATUS")
        if not instance or member_role not in known_roles - {"Not configured"}:
            raise ValueError("invalid Native HA member identity or role")
        if member_sync is None or status not in allowed_statuses:
            raise ValueError("invalid Native HA member health fields")
        members.append({
            "instance": instance,
            "role": member_role,
            "in_sync": member_sync,
            "ha_status": status,
        })

    if members:
        instance_names = [member["instance"] for member in members]
        if len(members) != 3 or len(set(instance_names)) != 3:
            raise ValueError("Native HA view must contain exactly three unique members")
        if role in {"Active", "Replica"}:
            if sum(member["role"] == "Active" for member in members) != 1:
                raise ValueError("Native HA view must identify exactly one Active")
            local = [member for member in members if member["instance"] == local_instance]
            if len(local) != 1 or local[0]["role"] != role:
                raise ValueError("local Native HA member is missing or inconsistent")
            if local[0]["in_sync"] != header_sync:
                raise ValueError("local synchronization state is inconsistent")
            local_fields = [parse_fields(line) for line in member_lines
                            if parse_fields(line).get("INSTANCE") == local_instance]
            if len(local_fields) != 1:
                raise ValueError("ambiguous local Native HA member")
            backlog = local_fields[0].get("BACKLOG")
            if backlog is None or not re.fullmatch(r"\d+", backlog):
                raise ValueError("invalid local replication backlog")
            backlog_kb = int(backlog)
            local_status = local[0]["ha_status"]
        elif local_instance:
            local = [member for member in members if member["instance"] == local_instance]
            if len(local) > 1:
                raise ValueError("ambiguous local Native HA member")
            if local:
                local_status = local[0]["ha_status"]
    elif role in {"Active", "Replica"}:
        raise ValueError("missing Native HA member list")

    return {
        "classification": "nativeha",
        "state": "observed",
        "qmgr": qm,
        "role": role,
        "local_instance": local_instance,
        "members": sorted(members, key=lambda member: member["instance"]),
        "quorum_members": quorum_members,
        "quorum_total": quorum_total,
        "in_sync": header_sync,
        "backlog_kilobytes": backlog_kb,
        "ha_status": local_status,
        "group_lsn": header.get("GRPLSN") or None,
        "group_name": header.get("GRPNAME") or None,
        "group_role": group_role,
        "healthy_local_active": (
            role == "Active"
            and quorum_members >= 2
            and header_sync
            and local_status == "Normal"
            and group_role in {None, "Live"}
        ),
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


def discover(mq_bin: str, timeout: int = 8, stop_event: threading.Event | None = None) -> dict[str, Any]:
    binary_dir = Path(mq_bin)
    dspmq = binary_dir / "dspmq"
    if not binary_dir.is_absolute() or not dspmq.is_file() or dspmq.is_symlink():
        raise ValueError("invalid IBM MQ binary directory")
    listing = run_command([str(dspmq), "-o", "all"], timeout)
    if listing.returncode not in {0, 5}:
        raise RuntimeError("local queue manager enumeration failed")
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError("autodiscovery shutdown requested")
    names = parse_local_qm_listing(listing.stdout)
    observations = []
    for name in names:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError("autodiscovery shutdown requested")
        observed = int(time.time())
        try:
            result = run_command([str(dspmq), "-m", name, "-o", "nativeha", "-x"], timeout)
        except subprocess.TimeoutExpired:
            observations.append({"qmgr": name, "classification": "unknown", "state": "unknown",
                                 "reason": "nativeha_query_failed", "observed_at_epoch": observed})
            continue
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError("autodiscovery shutdown requested")
        if result.returncode not in {0, 5}:
            observations.append({"qmgr": name, "classification": "unknown",
                                 "state": "unknown", "reason": "nativeha_query_failed", "observed_at_epoch": observed})
            continue
        try:
            state = parse_nativeha(result.stdout, name)
        except ValueError:
            observations.append({"qmgr": name, "classification": "unknown",
                                 "state": "unknown", "reason": "nativeha_output_unrecognized", "observed_at_epoch": observed})
            continue
        state["observed_at_epoch"] = observed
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
        item_time = item.get("observed_at_epoch", state["observed_at_epoch"])
        if type(item_time) is not int or not 0 <= item_time <= state["observed_at_epoch"]:
            raise ValueError("invalid per-QM observation timestamp")
        name = valid_qm_name(item.get("qmgr"))
        if name in seen:
            raise ValueError("duplicate queue manager observation")
        seen.add(name)
        if item.get("classification") not in {"nativeha", "not_nativeha", "unknown"}:
            raise ValueError("invalid queue manager classification")
        if item.get("classification") == "not_nativeha":
            if item.get("state") != "not_nativeha" or item.get("reason") != "nativeha_not_configured":
                raise ValueError("invalid non-NativeHA classification")
            continue
        if item.get("state") not in {"observed", "unknown"}:
            raise ValueError("invalid queue manager state")
        if item["classification"] == "unknown":
            if item["state"] != "unknown" or item.get("reason") not in {
                "nativeha_query_failed", "nativeha_output_unrecognized"
            }:
                raise ValueError("unknown observation state mismatch")
            continue

        if item["state"] != "observed":
            raise ValueError("Native HA observation state mismatch")
        if item.get("role") not in {"Active", "Replica", "Unknown", "Leader"}:
            raise ValueError("invalid Native HA role in state")
        local_instance = item.get("local_instance")
        if local_instance is not None and (not isinstance(local_instance, str) or not local_instance):
            raise ValueError("invalid Native HA local instance")
        if type(item.get("quorum_members")) is not int or item["quorum_members"] not in {0, 1, 2, 3}:
            raise ValueError("invalid Native HA quorum member count")
        if item.get("quorum_total") != 3:
            raise ValueError("invalid Native HA quorum total")
        if type(item.get("in_sync")) is not bool or type(item.get("healthy_local_active")) is not bool:
            raise ValueError("invalid Native HA health flags")
        backlog = item.get("backlog_kilobytes")
        if backlog is not None and (type(backlog) is not int or backlog < 0):
            raise ValueError("invalid Native HA backlog")
        allowed_statuses = {"Normal", "Checking", "Synchronizing", "Rebasing",
                            "Disk full", "Disconnected", "Unknown"}
        if item.get("ha_status") not in allowed_statuses:
            raise ValueError("invalid Native HA health status")
        group_role = item.get("group_role")
        if group_role is not None and group_role not in {
            "Live", "Recovery", "Pending live", "Pending recovery", "Unknown"
        }:
            raise ValueError("invalid Native HA group role")
        members = item.get("members")
        if not isinstance(members, list) or len(members) not in {0, 3}:
            raise ValueError("invalid Native HA member list")
        member_ids = []
        for member in members:
            if not isinstance(member, dict) or not isinstance(member.get("instance"), str) or not member["instance"]:
                raise ValueError("invalid Native HA member")
            if member.get("role") not in {"Active", "Replica", "Unknown", "Leader"}:
                raise ValueError("invalid Native HA peer role")
            if type(member.get("in_sync")) is not bool or member.get("ha_status") not in allowed_statuses:
                raise ValueError("invalid Native HA peer health")
            member_ids.append(member["instance"])
        if members and (len(set(member_ids)) != 3 or (local_instance and local_instance not in member_ids)):
            raise ValueError("duplicate or missing Native HA member")
        if item["role"] in {"Active", "Replica"} and (
            len(members) != 3 or not local_instance or backlog is None
        ):
            raise ValueError("incomplete Active/Replica Native HA observation")
        if item.get("group_lsn") is not None and not isinstance(item.get("group_lsn"), str):
            raise ValueError("invalid Native HA group LSN")
        if item.get("group_name") is not None and not isinstance(item.get("group_name"), str):
            raise ValueError("invalid Native HA group name")
    transitions = state.get("transitions", [])
    if not isinstance(transitions, list) or len(transitions) > 10000:
        raise ValueError("invalid discovery transition list")
    allowed_events = {
        "initial_observation", "node_rebooted", "previous_observation_stale",
        "observation_unknown", "not_nativeha", "discovered_pending_approval",
        "pending_approval", "approved_qm_discovered", "classification_changed",
        "role_changed", "health_changed", "unchanged", "not_seen_in_current_enumeration",
    }
    allowed_policy = {"not_applicable", "block_mutations", "pending_approval",
                      "web_prerequisites_required"}
    for event in transitions:
        if not isinstance(event, dict) or event.get("event") not in allowed_events:
            raise ValueError("invalid discovery transition event")
        if event.get("policy") not in allowed_policy:
            raise ValueError("invalid discovery transition policy")
        if event.get("qmgr") is not None:
            valid_qm_name(event["qmgr"])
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


def reconcile_observation(
    previous: dict[str, Any] | None,
    current: dict[str, Any],
    approved_qms: list[str] | None = None,
    stale_after_seconds: int = 900,
) -> list[dict[str, Any]]:
    """Describe safe state transitions only; never execute MQ or mqweb mutations."""
    current = validate_state(current)
    if type(stale_after_seconds) is not int or stale_after_seconds < 60:
        raise ValueError("invalid previous-state freshness limit")
    approved = set(approved_qms or [])
    for name in approved:
        valid_qm_name(name)
    now = current["observed_at_epoch"]
    current_by_name = {item["qmgr"]: item for item in current["queue_managers"]}
    if previous is None:
        old_by_name: dict[str, dict[str, Any]] = {}
        events: list[dict[str, Any]] = []
        boot_changed = False
        previous_stale = False
    else:
        previous = validate_state(previous)
        if previous["node"] != current["node"]:
            raise ValueError("cannot reconcile observations from different nodes")
        old_by_name = {item["qmgr"]: item for item in previous["queue_managers"]}
        boot_changed = previous["boot_id"] != current["boot_id"]
        previous_stale = not 0 <= now - previous["observed_at_epoch"] <= stale_after_seconds
        events = []

    if previous is None:
        events.append({"qmgr": None, "event": "initial_observation",
                       "policy": "not_applicable"})
    else:
        if boot_changed:
            events.append({"qmgr": None, "event": "node_rebooted",
                           "policy": "block_mutations"})
        if previous_stale:
            events.append({"qmgr": None, "event": "previous_observation_stale",
                           "policy": "block_mutations"})

    for name, item in current_by_name.items():
        old = old_by_name.get(name)
        role = item.get("role")
        if item["classification"] == "unknown":
            event = "observation_unknown"
            policy = "block_mutations"
        elif item["classification"] == "not_nativeha":
            event = "not_nativeha"
            policy = "not_applicable"
        elif name not in approved:
            event = "discovered_pending_approval" if old is None else "pending_approval"
            policy = "pending_approval"
        elif old is None:
            event = "approved_qm_discovered"
            policy = "web_prerequisites_required"
        elif old.get("classification") != item.get("classification"):
            event = "classification_changed"
            policy = "block_mutations"
        elif old.get("role") != role:
            event = "role_changed"
            policy = "web_prerequisites_required"
        elif old.get("healthy_local_active") != item.get("healthy_local_active"):
            event = "health_changed"
            policy = "block_mutations" if not item.get("healthy_local_active") else "web_prerequisites_required"
        else:
            event = "unchanged"
            policy = "web_prerequisites_required"
        events.append({
            "qmgr": name,
            "event": event,
            "previous_role": old.get("role") if old else None,
            "current_role": role,
            "policy": policy,
        })

    for name, old in old_by_name.items():
        if name not in current_by_name:
            events.append({
                "qmgr": name,
                "event": "not_seen_in_current_enumeration",
                "previous_role": old.get("role"),
                "current_role": None,
                "policy": "block_mutations",
            })
    return events


def load_approved_qms(policy_dir: str | Path, node_identity: str, expected_owner_uid: int = 0) -> list[str]:
    """Read only root-owned, node-scoped Web approval markers; never trust names alone."""
    directory = Path(policy_dir)
    if directory.is_symlink():
        raise ValueError("Web policy directory must not be a symlink")
    if not directory.exists():
        return []
    directory_stat = directory.stat()
    if not stat.S_ISDIR(directory_stat.st_mode) or directory_stat.st_uid != expected_owner_uid or directory_stat.st_mode & 0o022:
        raise ValueError("Web policy directory ownership or mode is unsafe")
    approved: list[str] = []
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink():
            continue
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "r", encoding="utf-8") as source:
                st = os.fstat(source.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_uid != expected_owner_uid or st.st_mode & 0o022 or st.st_size > 2 * 1024 * 1024:
                    continue
                policy = json.loads(source.read(2 * 1024 * 1024 + 1))
            name = valid_qm_name(policy.get("qmgr")) if isinstance(policy, dict) else None
            if (path.name == f"{name}.json" and policy.get("approved") is True
                    and policy.get("node") == node_identity):
                approved.append(name)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return sorted(set(approved))


def poll_once(config: dict[str, Any], stop_event: threading.Event | None = None) -> dict[str, Any]:
    mq_bin, state_file = config.get("mq_bin"), config.get("state_file")
    if not isinstance(mq_bin, str) or not isinstance(state_file, str) or not Path(state_file).is_absolute():
        raise ValueError("mq_bin and absolute state_file are required")
    previous = load_state(state_file)
    state = discover(mq_bin, stop_event=stop_event)
    node_identity = config.get("node_identity")
    if node_identity is not None:
        if not isinstance(node_identity, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", node_identity):
            raise ValueError("invalid configured node identity")
        state["node"] = node_identity
    policy_dir = config.get("web_policy_dir", "/etc/mq-exporter/web-policy")
    if not isinstance(policy_dir, str) or not Path(policy_dir).is_absolute():
        raise ValueError("web_policy_dir must be an absolute path")
    approved = load_approved_qms(policy_dir, state["node"])
    state["transitions"] = reconcile_observation(previous, state, approved)
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError("autodiscovery shutdown requested")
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
    node_identity = data.get("node_identity")
    if node_identity is not None and (
        not isinstance(node_identity, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", node_identity)
    ):
        raise ValueError("invalid configured node identity")
    policy_dir = data.get("web_policy_dir", "/etc/mq-exporter/web-policy")
    if not isinstance(policy_dir, str) or not Path(policy_dir).is_absolute():
        raise ValueError("web_policy_dir must be an absolute path")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--once", action="store_true", help="perform one discovery pass")
    args = parser.parse_args()
    config = load_config(args.config)
    lock_path = Path(config["state_file"] + ".lock")
    lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if lock_path.is_symlink():
        raise SystemExit("unsafe lock file")
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    lock_stat = os.fstat(lock_fd)
    if not stat.S_ISREG(lock_stat.st_mode) or lock_stat.st_uid != os.geteuid() or lock_stat.st_mode & 0o077:
        os.close(lock_fd)
        raise SystemExit("unsafe autodiscovery lock file")
    stop_event = threading.Event()
    old_sigterm = signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    old_sigint = signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("another autodiscovery instance is running")
        interval = config.get("poll_interval_seconds", 30)
        identity = config.get("node_identity") or socket.gethostname()
        jitter_window = max(1, interval // 10)
        jitter = int.from_bytes(hashlib.sha256(identity.encode("utf-8")).digest()[:2], "big") % jitter_window
        while not stop_event.is_set():
            try:
                state = poll_once(config, stop_event=stop_event)
                print(json.dumps({
                    "event": "discovery_complete",
                    "qmgr_count": len(state["queue_managers"]),
                    "unknown_count": sum(x["state"] == "unknown" for x in state["queue_managers"]),
                }), flush=True)
            except Exception as exc:
                if stop_event.is_set():
                    break
                print(json.dumps({"event": "discovery_failed", "error": type(exc).__name__}), file=sys.stderr, flush=True)
                if args.once:
                    return 1
            if args.once:
                return 0
            if stop_event.wait(interval + jitter):
                break
        return 0
    finally:
        signal.signal(signal.SIGTERM, old_sigterm)
        signal.signal(signal.SIGINT, old_sigint)
        os.close(lock_fd)


if __name__ == "__main__":
    raise SystemExit(main())

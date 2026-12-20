#!/usr/bin/env python3
"""Fail-closed, idempotent IBM MQ Web Console remote-registration reconciler.

This helper only enrolls QMs with a policy emitted by the separately approved
add-qm-web workflow. It never creates MQ users/channels, changes OAM/CHLAUTH,
issues certificates, rewrites CCDTs, overwrites remote definitions, or restarts
mqweb. Secrets are supplied only by systemd credentials on stdin to existing
IBM-aware verification/registration helpers.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import autodiscovery

QM_RE = re.compile(r"[A-Z][A-Z0-9_]{0,47}\Z")
SECRET_RE = re.compile(rb"[a-f0-9]{64}\Z")
MAX_POLICY_BYTES = 2 * 1024 * 1024
MAX_CREDENTIAL_BYTES = 256
COOLDOWN_SECONDS = 300


def valid_qm(value: Any) -> str:
    if not isinstance(value, str) or not QM_RE.fullmatch(value):
        raise ValueError("invalid queue manager name")
    return value


def read_json_file(path: str | Path, *, owner_uid: int, max_bytes: int = MAX_POLICY_BYTES) -> dict[str, Any]:
    target = Path(path)
    if target.is_symlink():
        raise ValueError("policy path is a symlink")
    fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as source:
        st = os.fstat(source.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != owner_uid or st.st_mode & 0o022:
            raise ValueError("policy file ownership or mode is unsafe")
        if st.st_size > max_bytes:
            raise ValueError("policy file exceeds size limit")
        raw = source.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("policy file exceeds size limit")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("policy file schema is invalid")
    return value


def load_policy(path: str | Path, qmgr: str, node: str, expected_owner_uid: int = 0) -> dict[str, Any]:
    policy = read_json_file(path, owner_uid=expected_owner_uid)
    qmgr = valid_qm(qmgr)
    if policy.get("approved") is not True or policy.get("qmgr") != qmgr:
        raise ValueError("QM is not explicitly approved by the Web enrollment workflow")
    if policy.get("node") != node or not isinstance(node, str) or not node:
        raise ValueError("policy node identity does not match local discovery")
    plan = policy.get("plan")
    if not isinstance(plan, dict) or not isinstance(plan.get("base"), dict):
        raise ValueError("approved Web plan is missing")
    base = plan["base"]
    if not isinstance(base.get("qm"), dict) or base["qm"].get("name") != qmgr:
        raise ValueError("approved Web plan names a different QM")
    nodes = base.get("nodes")
    if not isinstance(nodes, dict) or len(nodes) != 3 or node not in nodes:
        raise ValueError("approved Web plan does not contain the three local cluster nodes")
    config = plan.get("config")
    if not isinstance(config, dict) or not isinstance(config.get("channel_name"), str):
        raise ValueError("approved Web plan has no validated channel identity")
    paths = {}
    for key in ("mq_bin", "remote_dir", "remote_config", "remote_key", "mq_data_root",
                "verify_helper", "register_helper", "state_file", "checkpoint_dir"):
        value = policy.get(key)
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError(f"invalid approved path: {key}")
        paths[key] = value
    installation = policy.get("mq_installation")
    if not isinstance(installation, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", installation) or installation in {".", ".."}:
        raise ValueError("invalid approved MQ installation")
    return {**policy, **paths, "plan": plan}


def read_credential(path: str | Path) -> bytes:
    target = Path(path)
    if target.is_symlink():
        raise ValueError("credential path is a symlink")
    fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        st = os.fstat(source.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError("systemd credential ownership or mode is unsafe")
        if st.st_size > MAX_CREDENTIAL_BYTES:
            raise ValueError("systemd credential exceeds size limit")
        secret = source.read(MAX_CREDENTIAL_BYTES + 1).strip()
    if not SECRET_RE.fullmatch(secret):
        raise ValueError("systemd credential format is invalid")
    return secret


def healthy_nativeha_for_web(snapshot: dict[str, Any], qmgr: str) -> dict[str, Any]:
    autodiscovery.validate_state(snapshot)
    now = time.time()
    if snapshot["boot_id"] != autodiscovery.boot_id():
        raise ValueError("Native HA discovery snapshot belongs to a previous boot")
    if now - snapshot["observed_at_epoch"] > 90 or snapshot["observed_at_epoch"] > now + 5:
        raise ValueError("Native HA discovery snapshot is stale")
    matches = [item for item in snapshot["queue_managers"] if item["qmgr"] == qmgr]
    if len(matches) != 1:
        raise ValueError("QM is missing or ambiguous in local discovery")
    item = matches[0]
    observed = item.get("observed_at_epoch", snapshot["observed_at_epoch"])
    if not -5 <= now - observed <= 90:
        raise ValueError("per-QM Native HA observation is stale")
    if item["classification"] != "nativeha" or item["state"] != "observed":
        raise ValueError("QM is not a validated Native HA member")
    if item["role"] not in {"Active", "Replica"} or item["quorum_members"] != 3:
        raise ValueError("Native HA role or quorum is not safe for Web enrollment")
    if item["quorum_total"] != 3 or not item["in_sync"] or item["ha_status"] != "Normal":
        raise ValueError("local Native HA member is not synchronized and healthy")
    if item.get("group_role") not in {None, "Live"}:
        raise ValueError("Native HA group is not Live")
    members = item.get("members", [])
    if len(members) != 3 or sum(m["role"] == "Active" for m in members) != 1:
        raise ValueError("Native HA member view is incomplete or has no unique Active")
    if any(not m["in_sync"] or m["ha_status"] != "Normal" for m in members):
        raise ValueError("Native HA peer health is not fully Normal")
    local = [m for m in members if m["instance"] == item["local_instance"]]
    if len(local) != 1 or local[0]["role"] != item["role"]:
        raise ValueError("local instance role conflicts with Native HA member view")
    return item


def load_checkpoint(path: Path) -> dict[str, Any] | None:
    if path.is_symlink():
        raise ValueError("checkpoint path is a symlink")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "r", encoding="utf-8") as source:
        st = os.fstat(source.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError("checkpoint ownership or mode is unsafe")
        if st.st_size > 8192:
            raise ValueError("checkpoint exceeds size limit")
        value = json.loads(source.read(8193))
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise ValueError("checkpoint schema is invalid")
    return value


def save_checkpoint(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.parent.stat().st_uid != os.geteuid() or path.parent.stat().st_mode & 0o022:
        raise ValueError("checkpoint directory ownership or mode is unsafe")
    import tempfile
    fd, temp_name = tempfile.mkstemp(prefix=".web-reconcile-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
        dir_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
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


def helper(argv: list[str], secret: bytes | None = None, timeout: int = 180) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(argv, input=secret, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, check=False, env={
                              "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                              "LANG": "C", "LC_ALL": "C",
                          })


def reconcile(policy: dict[str, Any], credential_path: str | Path) -> str:
    qmgr = valid_qm(policy["qmgr"])
    checkpoint_path = Path(policy["checkpoint_dir"]) / f"{qmgr}.json"
    policy_hash = hashlib.sha256(json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    checkpoint = load_checkpoint(checkpoint_path)
    now = int(time.time())
    if checkpoint:
        last_success = checkpoint.get("last_success_epoch")
        if type(last_success) is not int or last_success < 0:
            raise ValueError("checkpoint timestamp is invalid")
        if (checkpoint.get("policy_sha256") == policy_hash
                and checkpoint.get("result") in {"registered", "already_registered"}
                and 0 <= now - last_success < COOLDOWN_SECONDS):
            return "cooldown"

    snapshot = autodiscovery.load_state(policy["state_file"])
    if snapshot is None or snapshot["node"] != policy["node"]:
        raise ValueError("local Native HA discovery state is missing or belongs to another node")
    item = healthy_nativeha_for_web(snapshot, qmgr)
    secret = read_credential(credential_path)
    plan_json = json.dumps(policy["plan"], separators=(",", ":"))
    verify_args = [sys.executable, policy["verify_helper"], "--plan", plan_json, "--node", policy["node"],
                   "--mq-bin", policy["mq_bin"], "--mq-data-root", policy["mq_data_root"],
                   "--mq-installation", policy["mq_installation"]]
    if item["role"] == "Active":
        verify_args.append("--active")
    verified = helper(verify_args, secret=secret, timeout=180)
    if verified.returncode != 0 or b"WEB PREFLIGHT VERIFIED" not in verified.stdout:
        raise RuntimeError("web_preflight_failed")

    common = [
        "--bin-dir", policy["mq_bin"],
        "--remote-dir", policy["remote_dir"],
        "--config", policy["remote_config"],
        "--keyfile", policy["remote_key"],
        "--qm", qmgr,
    ]
    probe = helper([sys.executable, policy["register_helper"], *common, "--check-existing"], timeout=200)
    if probe.returncode == 0:
        result = "already_registered"
    elif probe.returncode == 11:
        return "registration_busy"
    elif probe.returncode == 10:
        registered = helper([sys.executable, policy["register_helper"], *common], secret=secret, timeout=600)
        if registered.returncode == 11:
            return "registration_busy"
        if registered.returncode != 0 or b"REMOTE REGISTRATION READBACK: PASS" not in registered.stdout:
            raise RuntimeError("web_registration_failed")
        result = "registered"
    else:
        raise RuntimeError("existing_remote_definition_conflict")

    save_checkpoint(checkpoint_path, {
        "schema_version": 1,
        "qmgr": qmgr,
        "policy_sha256": policy_hash,
        "last_success_epoch": now,
        "result": result,
    })
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qmgr", required=True)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--credential", required=True)
    args = parser.parse_args()
    try:
        raw = read_json_file(args.policy, owner_uid=0)
        node = raw.get("node")
        policy = load_policy(args.policy, args.qmgr, node)
        checkpoint_dir = Path(policy["checkpoint_dir"])
        if checkpoint_dir.is_symlink() or not checkpoint_dir.is_dir():
            raise ValueError("systemd checkpoint directory is missing or unsafe")
        lock_path = checkpoint_dir / f".{args.qmgr}.lock"
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        lock_stat = os.fstat(lock_fd)
        if not stat.S_ISREG(lock_stat.st_mode) or lock_stat.st_uid != os.geteuid() or lock_stat.st_mode & 0o077:
            os.close(lock_fd)
            raise ValueError("reconciliation lock file is unsafe")
        try:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(json.dumps({"qmgr": args.qmgr, "result": "already_running"}))
                return 0
            result = reconcile(policy, args.credential)
            print(json.dumps({"qmgr": args.qmgr, "result": result}))
            return 0
        finally:
            os.close(lock_fd)
    except Exception as exc:
        print(json.dumps({"qmgr": args.qmgr, "result": "blocked",
                          "reason": type(exc).__name__}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

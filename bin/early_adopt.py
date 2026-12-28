#!/usr/bin/env python3
"""Manage the documented ChlauthEarlyAdopt spelling without restarting MQ."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

def require(condition, message):
    if not condition:
        raise ValueError(message)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def render(data):
    # Preserve all bytes outside the single setting in the Channels stanza.
    text = data.decode("utf-8")
    headers = list(re.finditer(r"(?m)^([A-Za-z][A-Za-z0-9]*):[ \t]*(?:#[^\r\n]*)?\r?$", text))
    matches = [i for i, h in enumerate(headers) if h.group(1).lower() == "channels"]
    require(len(matches) == 1, "Expected exactly one Channels stanza")
    i = matches[0]
    start = headers[i].end()
    end = headers[i+1].start() if i+1 < len(headers) else len(text)
    stanza = text[start:end]
    pattern = r"(?im)^([ \t]*ChlauthEarlyAdopt[ \t]*=[ \t]*)([^#\s]+)([ \t]*(?:#[^\r\n]*)?\r?)$"
    found = list(re.finditer(pattern, stanza))
    require(len(found) == 1, "Expected exactly one explicit ChlauthEarlyAdopt")
    value = found[0].group(2)
    require(value in {"Y", "Yes"}, "Unexpected value; manual security review required")
    a, b = found[0].span(2)
    return (text[:start] + stanza[:a] + "Y" + stanza[b:] + text[end:]).encode(), value

def atomic_write(path, data):
    original = path.lstat()
    require(stat.S_ISREG(original.st_mode) and original.st_nlink == 1, "Unsafe target")
    fd, tmp = tempfile.mkstemp(prefix=".early-adopt-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchown(f.fileno(), original.st_uid, original.st_gid)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        shutil.copystat(path, tmp, follow_symlinks=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def registration(binary, qm, root, installation):
    env = {k:v for k,v in os.environ.items() if not k.startswith("MQ") and k not in ("LD_PRELOAD","LD_LIBRARY_PATH")}
    env["LC_ALL"] = "C"
    raw = subprocess.run(["runuser","-u","mqm","--",str(binary / "dspmqinf"),qm],
                         capture_output=True,text=True,timeout=60,env=env,check=True).stdout
    fields = {}
    for line in raw.splitlines():
        m = re.fullmatch(r"\s*(Name|Directory|Prefix|InstallationName)=([^\r\n]+)\s*", line)
        if m:
            require(m[1] not in fields, "Duplicate registration field")
            fields[m[1]] = m[2].strip()
    require(set(fields) == {"Name","Directory","Prefix","InstallationName"}, "Incomplete registration")
    require(fields["Name"] == qm and fields["Prefix"] == str(root) and fields["InstallationName"] == installation,
            "Registration does not match inventory")
    directory = fields["Directory"]
    require(re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", directory) and directory not in {".",".."}, "Unsafe directory")
    path = root / "qmgrs" / directory / "qm.ini"
    require(path.resolve() == path and path.is_file() and not path.is_symlink(), "Unsafe qm.ini path")
    return path

def main():
    p = argparse.ArgumentParser()
    for name in ("qm","root","bin","installation","state","change-id","node","mode"):
        p.add_argument("--"+name, required=True)
    a = p.parse_args()
    require(os.geteuid() == 0, "Root required")
    require(re.fullmatch(r"[A-Z][A-Z0-9_.]{0,47}", a.qm), "Invalid QM")
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,80}", a.change_id) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", a.node), "Invalid change or node ID")
    require(a.mode in {"plan","apply","verify","rollback","rollback-plan"}, "Invalid mode")
    os.umask(0o077)
    root, binary, state = Path(a.root), Path(a.bin), Path(a.state)
    require(all(x.is_absolute() and x.resolve() == x for x in (root,binary,state)), "Paths must be absolute and canonical")
    target = registration(binary, a.qm, root, a.installation)
    before = target.read_bytes()
    directory = state / a.change_id / a.node / a.qm
    backup = directory / "qm.ini.backup"
    journal = directory / "journal.json"
    require(directory.resolve() == directory, "Unsafe state path")
    if a.mode in {"rollback", "rollback-plan"}:
        require(state.is_dir() and state.stat().st_uid == 0 and state.stat().st_mode & 0o077 == 0
                and directory.is_dir() and directory.stat().st_uid == 0 and directory.stat().st_mode & 0o077 == 0,
                "Unsafe backup state permissions")
        require(journal.is_file() and backup.is_file() and not journal.is_symlink() and not backup.is_symlink(), "Missing owned backup")
        record = json.loads(journal.read_text())
        require(record["target"] == str(target) and record["change_id"] == a.change_id, "Journal mismatch")
        original = backup.read_bytes()
        require(digest(original) == record["before"], "Backup checksum mismatch")
        require(digest(before) in {record["before"],record["after"]}, "Target changed since backup")
        if a.mode == "rollback" and digest(before) != record["before"]:
            atomic_write(target, original)
        print(json.dumps({"qm":a.qm,"mode":a.mode,"restored":a.mode == "rollback","restart_required_for_effect":a.mode == "rollback"}))
        return
    after, value = render(before)
    if a.mode == "verify":
        require(value == "Y", "Canonical Y not present")
    changed = False
    if a.mode == "apply" and before != after:
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(state.stat().st_uid == 0 and state.stat().st_mode & 0o077 == 0, "State root must be root-only")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(directory.stat().st_uid == 0 and directory.stat().st_mode & 0o077 == 0, "State directory must be root-only")
        record = {"target":str(target),"change_id":a.change_id,"before":digest(before),"after":digest(after)}
        if journal.exists() or backup.exists():
            require(not journal.is_symlink() and not backup.is_symlink() and journal.is_file() and backup.is_file(), "Incomplete journal; inspect manually")
            require(json.loads(journal.read_text()) == record and digest(backup.read_bytes()) == record["before"], "Conflicting journal")
        else:
            for path, payload in ((backup,before),(journal,json.dumps(record).encode())):
                with path.open("xb") as f:
                    os.chmod(path,0o600)
                    f.write(payload)
                    f.flush()
                    os.fsync(f.fileno())
        require(target.read_bytes() == before, "Target changed during operation")
        atomic_write(target, after)
        changed = True
    print(json.dumps({"qm":a.qm,"mode":a.mode,"value":value,"file_changed":changed,
                      "would_change":before != after,"restart_required_for_effect":before != after}))
if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("STOP: " + str(exc))

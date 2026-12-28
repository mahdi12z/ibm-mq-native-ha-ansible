#!/usr/bin/env python3
"""Remote registration with a controlling terminal; only fixed diagnostic codes leave process."""
import argparse
import errno
import fcntl
import stat
from contextlib import contextmanager
import json
import os
import pty
import re
import select
import signal
import subprocess
import sys
import termios
import time
from pathlib import Path

PROMPT = re.compile(rb'(?i)(?:password|passphrase|value|keystore|truststore)[^\r\n]{0,180}[:?][ \t]*$')


def diagnostic(output):
    codes = sorted(set(re.findall(rb'\b(?:MQWB|CWWK|AMQ)\d{4}[A-Z]\b', output)))
    return ','.join(x.decode('ascii') for x in codes) or 'none'


def run_pty(argv, secret, timeout=180):
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.execv(argv[0], argv)
        except OSError:
            os._exit(127)
    output = bytearray()
    pending = bytearray()
    sent = 0
    deadline = time.monotonic() + timeout
    timed_out = False
    try:
        # Never echo typed credentials, even when the vendor does not disable echo.
        t = termios.tcgetattr(fd)
        t[3] &= ~termios.ECHO
        termios.tcsetattr(fd, termios.TCSANOW, t)
        while time.monotonic() < deadline:
            if not select.select([fd], [], [], min(0.5, max(0, deadline-time.monotonic())))[0]:
                continue
            try:
                chunk = os.read(fd, 8192)
            except OSError as exc:
                if exc.errno == errno.EIO:
                    break
                raise
            if not chunk:
                break
            output.extend(chunk)
            pending.extend(chunk)
            if len(output) > 1024*1024:
                timed_out = True
                break
            if PROMPT.search(pending):
                if sent >= 2:
                    timed_out = True
                    break
                t = termios.tcgetattr(fd)
                t[3] &= ~termios.ECHO
                termios.tcsetattr(fd, termios.TCSANOW, t)
                os.write(fd, secret + b'\n')
                sent += 1
                pending.clear()
            elif len(pending) > 4096:
                del pending[:-4096]
        else:
            timed_out = True
        if timed_out:
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        while True:
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                break
            if time.monotonic() >= deadline:
                timed_out = True
                try: os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError: pass
                _, status = os.waitpid(pid, 0)
                break
            time.sleep(0.05)
        return (124 if timed_out else os.waitstatus_to_exitcode(status)), bytes(output), sent
    finally:
        os.close(fd)
        try:
            done, _ = os.waitpid(pid, os.WNOHANG)
            if not done:
                os.killpg(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
        except (ChildProcessError, ProcessLookupError):
            pass


def inspect(bin_dir, *args):
    return subprocess.run([str(bin_dir/'dspmqweb'), *args], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=90, check=False)


def values_for(obj, key):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.casefold() == key.casefold():
                yield v
            yield from values_for(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from values_for(v, key)


def verify_definition(entry, args):
    # Validate public values and presence of stored credential fields only.
    # Never emit any configuration values, even on failure.
    expected = {
        'uniqueName': args.name, 'qmgrName': args.qm,
        'ccdtURL': str(args.remote_dir/'ccdt.json'),
        'keyStorePath': str(args.remote_dir/'client.jks'),
        'trustStorePath': str(args.remote_dir/'trust.jks'),
        'visibility': 'console', 'enableMutualTLS': True,
    }
    bad = []
    for key, wanted in expected.items():
        vals = list(values_for(entry, key))
        if len(vals) != 1:
            bad.append(key); continue
        actual = vals[0]
        if key == 'enableMutualTLS':
            ok = actual is True or (isinstance(actual, str) and actual.lower() == 'true')
        elif key == 'visibility':
            ok = actual == 'console' or actual == ['console']
        elif key == 'ccdtURL':
            ok = actual in (wanted, 'file://'+wanted)
        else:
            ok = actual == wanted
        if not ok:
            bad.append(key)
    for key in ('keyStorePassword', 'trustStorePassword'):
        vals = list(values_for(entry, key))
        if len(vals)!=1 or not isinstance(vals[0], str) or not vals[0].strip():
            bad.append(key)
    # This workflow intentionally uses the certificate-mapped identity, not MQCSP credentials.
    for key in ('username', 'password'):
        if any(value not in (None, '') for value in values_for(entry, key)):
            bad.append(key)
    return bad


def verify_existing(args):
    # 0: exact target already exists; 10: no target; 5: conflict/unreadable.
    ids = inspect(args.bin_dir, 'remote','-li')
    if ids.returncode:
        print('READBACK_STOP=identifier_list codes='+diagnostic(ids.stdout)); return 5
    listed = re.search(rb'(?<![A-Za-z0-9._-])'+re.escape(args.name.encode())+rb'(?![A-Za-z0-9._-])', ids.stdout) is not None
    cfg = args.config
    if not cfg.exists():
        if listed:
            print('READBACK_STOP=config_missing'); return 5
        print('REMOTE DEFINITION ABSENT'); return 10
    try:
        doc = json.loads(cfg.read_text())
        entries = doc['connections']
        if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
            raise ValueError('unexpected connections')
    except (OSError, ValueError, KeyError, TypeError):
        print('READBACK_STOP=config_schema_or_access'); return 5
    matches = [e for e in entries if e.get('uniqueName') == args.name]
    if any(e.get('qmgrName') == args.qm and e.get('uniqueName') != args.name for e in entries):
        print('READBACK_STOP=duplicate_qm_definition'); return 5
    if not matches and not listed:
        print('REMOTE DEFINITION ABSENT'); return 10
    if len(matches) != 1 or not listed:
        print('READBACK_STOP=identifier_mismatch'); return 5
    bad = verify_definition(matches[0], args)
    detail = inspect(args.bin_dir, 'remote','-uniqueName',args.name)
    if detail.returncode:
        print('READBACK_STOP=detail_command codes='+diagnostic(detail.stdout)); return 5
    if bad:
        print('READBACK_FIELDS_FAILED='+','.join(bad)); return 5
    print('REMOTE REGISTRATION READBACK: PASS'); return 0


@contextmanager
def registration_lock(config):
    # All QMs on a node share one remoteqmgrs.json. Never overlap read/modify/readback.
    path = config.parent / ".remote-registration.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("Unsafe remote registration lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bin-dir', type=Path, required=True)
    parser.add_argument('--remote-dir', type=Path, required=True)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--keyfile', type=Path, required=True)
    parser.add_argument('--qm', required=True)
    parser.add_argument('--check-existing', action='store_true')
    parser.add_argument('--managed-action', choices=['apply','rollback','probe'])
    parser.add_argument('--ownership')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}', args.qm) or not all(p.is_absolute() for p in (args.bin_dir,args.remote_dir,args.config,args.keyfile)):
        return 2
    args.name = args.qm + '-remote'
    try:
        with registration_lock(args.config):
            if args.managed_action:
                return managed_registration(args)
            return register(args)
    except BlockingIOError:
        print("REGISTER_STOP=local_registration_busy")
        return 11


def ownership_marker(args):
    """Journal only registrations absent before our first write; never claim an existing entry."""
    if not re.fullmatch(r'[a-f0-9]{64}', args.ownership or ''):
        raise ValueError('Invalid registration ownership')
    directory = args.remote_dir
    st = directory.lstat()
    if directory.resolve() != directory or not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise ValueError('Unsafe ownership directory')
    path = directory / '.existing-web-registration.json'
    expected = {'registration_id': args.ownership, 'name': args.name}
    if path.exists() or path.is_symlink():
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_nlink != 1 or st.st_mode & 0o077:
            raise ValueError('Unsafe registration journal')
        if json.loads(path.read_text()) != expected:
            raise ValueError('Registration journal belongs to another plan')
        return path, expected, True
    return path, expected, False


def managed_registration(args):
    if args.check_existing:
        raise ValueError('Conflicting registration mode')
    path, expected, owned = ownership_marker(args)
    state = verify_existing(args)
    if state not in (0, 10):
        return state
    if args.managed_action == 'probe':
        return state
    if args.managed_action == 'rollback':
        if not owned:
            print('NO OWNED REGISTRATION TO REMOVE')
            return 0
        if state == 10:
            path.unlink()
            print('NO OWNED REGISTRATION TO REMOVE')
            return 0
        # A shared file must never be restored from an old whole-file backup.
        result = subprocess.run([str(args.bin_dir/'setmqweb'), 'remote', '-uniqueName', args.name, '-d'],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90, check=False)
        if result.returncode or verify_existing(args) != 10:
            print('ROLLBACK_STOP=delete_not_verified')
            return 5
        path.unlink()
        print('OWNED REGISTRATION REMOVED')
        return 0
    if state == 0:
        print('EXISTING REMOTE DEFINITION PRESERVED')
        return 0
    if not owned:
        fd = os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(expected,f,sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        dirfd = os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    # Caller holds the per-node shared registration lock.
    return register(args)


def register(args):
    state = verify_existing(args)
    if args.check_existing:
        return state
    if state == 0:
        print('EXISTING REMOTE DEFINITION PRESERVED'); return 0
    if state != 10:
        return state
    secret = sys.stdin.buffer.read(256).rstrip(b'\r\n')
    if not re.fullmatch(rb'[a-f0-9]{64}', secret):
        print('STOP: invalid derived credential format'); return 2
    argv = [str(args.bin_dir/'setmqweb'),'remote','add','-uniqueName',args.name,'-qmgrName',args.qm,
            '-ccdtURL',str(args.remote_dir/'ccdt.json'),'-visibility','console','-enableMutualTLS','true',
            '-keyStorePath',str(args.remote_dir/'client.jks'),'-trustStorePath',str(args.remote_dir/'trust.jks'),
            '-sf',str(args.keyfile),'-keyStorePassword','-i','-trustStorePassword','-i']
    rc, out, sent = run_pty(argv, secret)
    print(f'REGISTER_RC={rc} PROMPTS_ANSWERED={sent} IBM_CODES={diagnostic(out)}')
    if b'MQWB1159E' in out:
        fields = (
            'ccdtURL', 'uniqueName', 'qmgrName',
            'visibility', 'enableMutualTLS',
            'keyStorePath', 'trustStorePath',
            'keyStorePassword', 'trustStorePassword',
            'username', 'password', 'remoteKeyfile'
        )
        matches = [
            field for field in fields
            if re.search(
                rb'MQWB1159E[^\r\n]*?property\s+[\"\']?'
                + field.encode()
                + rb'(?=[\"\'\s.,:]|$)',
                out, re.I
            )
        ]
        print('INVALID_PROPERTY=' + (
            matches[0] if len(matches) == 1 else 'unknown'
        ))
    if rc or sent != 2:
        print('STOP: registration not proven'); return 4
    return verify_existing(args)

if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print('STOP: helper exception type='+type(exc).__name__)
        sys.exit(6)

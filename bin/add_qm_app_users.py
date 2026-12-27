#!/usr/bin/env python3
"""Read-only, fail-closed check of dedicated locked OS identities."""
import grp
import os
import pwd
import re
import subprocess
import sys

def verify(name, mode):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,11}",name):
        raise ValueError("Invalid user")
    try: u=pwd.getpwnam(name)
    except KeyError: u=None
    try: g=grp.getgrnam(name)
    except KeyError: g=None
    if mode=="fresh":
        if u is not None or g is not None:
            raise ValueError("Existing OS identity must not be adopted implicitly")
        return
    if mode not in {"verify","os-password","password-active"} or u is None or g is None or not 0<u.pw_uid<1000 or not 0<g.gr_gid<1000:
        raise ValueError("Missing or invalid dedicated OS identity")
    if (u.pw_gid!=g.gr_gid or u.pw_shell!="/usr/sbin/nologin"
            or set(os.getgrouplist(name,u.pw_gid))!={g.gr_gid}
            or set(g.gr_mem)-{name}
            or any(p.pw_name!=name for p in pwd.getpwall() if p.pw_gid==g.gr_gid)):
        raise ValueError("Identity is privileged, shared or interactive")
    status=subprocess.check_output(["passwd","-S",name],text=True).split()
    allowed = {"L"} if mode == "verify" else ({"P"} if mode == "password-active" else {"L", "P"})
    if len(status)<2 or status[1] not in allowed:
        raise ValueError("Unexpected password status")

if __name__=="__main__":
    try: verify(sys.argv[1],sys.argv[2])
    except Exception as exc: raise SystemExit("STOP: "+str(exc))


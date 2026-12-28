#!/usr/bin/env python3
"""Inspect a dedicated Web identity. Never change accounts or print passwords."""
import grp
import os
import pwd
import re
import subprocess
import sys


def state(name):
    if not re.fullmatch(r'[a-z][a-z0-9_-]{0,11}', name) or name in {'root', 'mqm'}:
        raise ValueError('invalid identity')
    try:
        user = pwd.getpwnam(name)
    except KeyError:
        user = None
    try:
        group = grp.getgrnam(name)
    except KeyError:
        group = None
    if user is None and group is None:
        return 'absent'
    if (user is None or group is None or not 0 < user.pw_uid < 1000 or
            not 0 < group.gr_gid < 1000 or user.pw_gid != group.gr_gid or
            user.pw_shell != '/usr/sbin/nologin' or
            set(os.getgrouplist(name, user.pw_gid)) != {group.gr_gid} or
            set(group.gr_mem) - {name} or
            any(p.pw_name != name and p.pw_gid == group.gr_gid for p in pwd.getpwall())):
        raise ValueError('existing identity is not isolated')
    status = subprocess.check_output(['passwd', '-S', name], text=True).split()
    if len(status) < 2 or status[1] != 'L':
        raise ValueError('existing identity is not locked')
    return 'verified'


if __name__ == '__main__':
    try:
        print(state(sys.argv[1]))
    except Exception:
        raise SystemExit('STOP: unsafe or unreadable Web identity')

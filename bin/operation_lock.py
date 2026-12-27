#!/usr/bin/env python3
"""Resolve a private per-controller/per-UID lock for the exact physical MQ cluster."""
import hashlib
import os
from pathlib import Path
import stat
import sys

from add_qm_plan import load
from check_contract import validate


def lock_path(inventory):
    inv=load(inventory/'hosts.yml')
    site=load(inventory/'group_vars/all/site.yml')
    validate(inv,site)
    nodes=inv['all']['children']['mq_nodes']['hosts']
    key=hashlib.sha256('\n'.join(sorted(x['ansible_host'] for x in nodes.values())).encode()).hexdigest()
    directory=Path.home()/'.ibm-mq-operation-locks'
    directory.mkdir(mode=0o700,exist_ok=True)
    s=directory.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode & 0o077:
        raise ValueError('Unsafe controller lock directory')
    path=directory/(key+'.lock')
    fd=os.open(path,os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_WRONLY,0o600)
    try:
        s=os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode & 0o077 or s.st_nlink!=1:
            raise ValueError('Unsafe controller lock file')
    finally:
        os.close(fd)
    return path


if __name__=='__main__':
    try:
        print(lock_path(Path(sys.argv[1])))
    except (ValueError,OSError,KeyError,TypeError,IndexError) as exc:
        sys.exit('STOP: cannot resolve cluster operation lock: '+str(exc))

#!/usr/bin/env python3
"""Run an explicitly approved frozen late application enrollment under the cluster lock."""
import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path
from add_qm_plan import load, require
from bulk_qm import private_file, private_dir, require_operation_lock
from late_application_plan import candidate, revision_directory
from sign_add_qm import secure_file, publish_noreplace, fsync_directory, load_ca
from sign_add_qm_application import sign

ROOT = Path(__file__).resolve().parents[1]
PHASES = ('prepared', 'signed', 'activated', 'verified')


def approved(batch, qm, application, revision=None):
    private_file(application)
    cfg = load(application)
    require(cfg.get('authorize_application') is True, 'Explicit application approval required')
    p = candidate(batch, qm, dict(cfg, authorize_application=False))
    if revision is None:
        frozen = batch/'late-application-plans'/(qm+'.json')
    else:
        require(revision == p['fingerprint'], 'Revision fingerprint mismatch')
        frozen = revision_directory(batch, qm, revision)/'plan.json'
    require(load(secure_file(frozen)) == p, 'Frozen plan mismatch')
    return p


def checkpoint(directory, phase, fingerprint):
    fd, tmp = tempfile.mkstemp(prefix='.phase-', dir=directory)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump({'phase': phase, 'fingerprint': fingerprint}, f)
            f.flush(); os.fsync(f.fileno())
        publish_noreplace(Path(tmp), directory/(phase+'.json'))
        fsync_directory(directory)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def run(a):
    p = approved(a.batch, a.qm, a.application, a.revision)
    inv = a.batch/a.qm/'inventory'; req = a.batch/a.qm/'request.yml'
    require_operation_lock(inv)
    p = approved(a.batch, a.qm, a.application, a.revision)
    directory = (revision_directory(a.batch, a.qm, a.revision) if a.revision else
                 a.batch/'late-application-plans'/a.qm)
    private_dir(directory, create=True)
    if a.revision:
        legacy = a.batch/'late-application-plans'/a.qm
        require(not legacy.exists() and not legacy.is_symlink(),
                'Original enrollment has checkpoints; separate migration required')
    done = []
    for phase in PHASES:
        path = directory/(phase+'.json')
        if path.exists() or path.is_symlink():
            require(len(done) == PHASES.index(phase), 'Noncontiguous checkpoints')
            require(load(secure_file(path)) == {'phase':phase,'fingerprint':p['fingerprint']}, 'Checkpoint drift')
            done.append(phase)
    flags = [f for f, enabled in [('--ask-pass',a.ask_pass),('--ask-become-pass',a.ask_become_pass)] if enabled]
    def wrapper(mode):
        require(approved(a.batch,a.qm,a.application,a.revision)==p,'Approval drift')
        subprocess.run(['bash',str(ROOT/'bin/add-qm-app.sh'),mode,str(inv),str(req),str(a.application),*flags],cwd=ROOT,pass_fds=(8,),check=True)
    if 'verified' in done:
        wrapper('verify'); return
    require(type(a.days) is int and 31 <= a.days <= 3650, 'Invalid validity days')
    load_ca(a.server_cert,a.server_key,p['config']['server_ca_sha256'])
    if p['config'].get('authentication','mtls')=='os_password':
        from pki_policy import read, check_ca, fingerprint
        from datetime import datetime, timezone
        ca=read(secure_file(a.client_cert))
        check_ca(ca,datetime.now(timezone.utc))
        require(fingerprint(ca)==p['config']['client_ca_sha256'],'Client CA pin mismatch')
    else:
        require(a.client_csrs is not None and a.client_key is not None,'Client signing inputs required')
        private_dir(a.client_csrs)
        load_ca(a.client_cert,a.client_key,p['config']['client_ca_sha256'])
    if 'prepared' not in done:
        wrapper('prepare'); checkpoint(directory,'prepared',p['fingerprint'])
    if 'activated' not in done:
        sign(p,a.server_cert,a.server_key,a.client_cert,a.client_key,a.client_csrs,a.days)
        if 'signed' not in done: checkpoint(directory,'signed',p['fingerprint'])
        wrapper('activate'); checkpoint(directory,'activated',p['fingerprint'])
    wrapper('verify'); checkpoint(directory,'verified',p['fingerprint'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('batch','application','server-cert','server-key','client-cert'):
        parser.add_argument('--'+name,type=Path,required=True)
    for name in ('client-key','client-csrs'):
        parser.add_argument('--'+name,type=Path)
    parser.add_argument('--qm',required=True)
    parser.add_argument('--revision', help='Exact approved revision fingerprint')
    parser.add_argument('--days',type=int,required=True)
    parser.add_argument('--ask-pass',action='store_true')
    parser.add_argument('--ask-become-pass',action='store_true')
    a=parser.parse_args(); run(a)

if __name__=='__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: '+str(exc))


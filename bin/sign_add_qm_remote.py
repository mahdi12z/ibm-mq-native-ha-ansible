#!/usr/bin/env python3
"""Issue remote-admin certificates against an approved Web configuration."""
import argparse
import copy
import fcntl
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from add_qm_plan import load, plan, require, verify_certificates
from add_qm_app import private_dir
from add_qm_web import web_plan, web_identities
from pki_policy import fingerprint, read
from remote_pki_validate import validate_public_bundle
from sign_add_qm import load_ca, secure_file, write_new, publish_noreplace, fsync_directory
from sign_add_qm_application import issue
from add_qm_app import require_same_client_dns


def sign(base, config, identities, cert_path, key_path, days):
    require(config['authorize_web'] is True, 'Web approval required')
    require(type(days) is int and 31 <= days <= 3650, 'Invalid validity days')
    p = web_plan(base, config)
    root = Path(base['state_dir']); state = Path(p['state_dir'])
    for directory in (root, state, state/'csr', root/'application'/'signed'):
        require(directory.is_absolute() and directory.resolve() == directory, 'Unsafe state path')
        private_dir(directory)
    require(identities == web_identities(p), 'Identity mapping differs from approved Web plan')
    require(all(re.fullmatch(r'[A-Za-z0-9_.-]+', n) and n not in ('.','..') for n in identities), 'Unsafe node name')
    lock = os.open(state/'.remote-sign.lock', os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(lock)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1, 'Unsafe lock')
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(json.loads(secure_file(root/'add-plan.json').read_text()) == base, 'Add checkpoint mismatch')
        app = json.loads(secure_file(root/'application'/'app-plan.json').read_text())
        require(app['base']==base and app['config']['channel_name']!=config['channel_name'] and all(app['config'][k]==config[k] for k in ('server_ca_sha256','client_ca_sha256')), 'Application checkpoint mismatch')
        require_same_client_dns(base, app["config"], config)
        verify_certificates(base)
        ca,key = load_ca(cert_path,key_path,config['remote_ca_sha256'])
        server = read(secure_file(root/'application'/'signed'/'server-ca.crt'))
        qm = base['qm']['name']; output = state/'bundle'
        def validate(directory):
            cfg = copy.deepcopy(config)
            cfg['node_client_sha256'] = {n:fingerprint(read(secure_file(directory/'issued'/(n+'.crt')))) for n in identities}
            actual = web_plan(base,cfg)
            validate_public_bundle(actual,directory)
            return cfg
        if output.exists() or output.is_symlink():
            private_dir(output)
            cfg=validate(output)
            require(json.loads(secure_file(output/'signing-result.json').read_text())=={'config':cfg,'days':days,'identities':identities}, 'Existing bundle differs')
            return cfg
        staging=Path(tempfile.mkdtemp(prefix='.remote-sign-',dir=state))
        try:
            for name in ('ca','issued'): (staging/name).mkdir(mode=0o700)
            write_new(staging/'ca'/f'remote-admin-{qm}.crt',ca.public_bytes(serialization.Encoding.PEM))
            write_new(staging/'ca'/f'application-server-{qm}.crt',server.public_bytes(serialization.Encoding.PEM))
            for node,cn in sorted(identities.items()):
                csr=x509.load_pem_x509_csr(secure_file(state/'csr'/(node+'.csr')).read_bytes())
                leaf=issue(csr,ca,key,cn,None,'clientAuth',days)
                write_new(staging/'issued'/(node+'.crt'),leaf.public_bytes(serialization.Encoding.PEM))
            cfg=validate(staging)
            write_new(staging/'signing-result.json',json.dumps({'config':cfg,'days':days,'identities':identities},sort_keys=True).encode())
            for name in ('ca','issued'): fsync_directory(staging/name)
            fsync_directory(staging); publish_noreplace(staging,output); fsync_directory(state)
            return cfg
        finally:
            if staging.exists(): shutil.rmtree(staging)
    finally: os.close(lock)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('inventory','add','web','identities','ca-cert','ca-key'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--days',type=int,required=True)
    a=parser.parse_args(); req=load(a.add)
    require(req['authorize_add'] is True,'Add approval required')
    base=plan(load(a.inventory/'hosts.yml'),load(a.inventory/'group_vars/all/site.yml'),req)
    cfg=sign(base,load(a.web),load(a.identities),a.ca_cert,a.ca_key,a.days)
    print(json.dumps(cfg,sort_keys=True,indent=2))

if __name__=='__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: remote signing rejected ('+type(exc).__name__+')')

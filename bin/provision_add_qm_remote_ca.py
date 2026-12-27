#!/usr/bin/env python3
"""Provision a dedicated lab remote-admin CA after application PKI approval."""
import argparse
import fcntl
import json
import os
import re
import shutil
import stat
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from add_qm_plan import ROOT, load, plan, require, verify_certificates
from add_qm_app import private_dir
from pki import root, pem
from pki_policy import read, fingerprint, spki, check_ca
from sign_add_qm import secure_file, load_ca, write_new, publish_noreplace, fsync_directory


def provision(base, output, days):
    require(type(days) is int and 32 <= days <= 3650, 'Invalid CA validity')
    state = Path(base['state_dir'])
    app = state/'application'
    for directory in (state, app, app/'signed'):
        private_dir(directory)
        require(directory.is_absolute() and directory.resolve()==directory, 'Unsafe state path')
    require(json.loads(secure_file(state/'add-plan.json').read_text())==base, 'Add checkpoint mismatch')
    verify_certificates(base)
    ap=json.loads(secure_file(app/'app-plan.json').read_text())
    require(ap['base']==base, 'Application checkpoint mismatch')
    qm=base['qm']['name']
    require(re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}',qm), 'Invalid QM name')
    domain='r-'+qm
    issuer='FourVM '+domain
    require(output.is_absolute() and output.resolve()==output and ROOT not in output.parents and output!=ROOT and state not in output.parents and output!=state, 'Separate private CA storage required')
    private_dir(output.parent)
    keys=set()
    for path,pin in [(state/'signed'/'replication-ca.crt',base['ca_sha256']), *((app/'signed'/(r+'-ca.crt'),ap['config'][r+'_ca_sha256']) for r in ('server','client'))]:
        cert=read(secure_file(path)); check_ca(cert,datetime.now(timezone.utc))
        require(fingerprint(cert)==pin and spki(cert) not in keys,'Existing CA pin or key mismatch'); keys.add(spki(cert))
    for path in [*(state/'signed'/(n+'.crt') for n in base['nodes']), *(app/'signed'/('server-'+n+'.crt') for n in base['nodes']), *(app/'signed'/('client-'+c['name']+'.crt') for c in ap['config']['clients'])]:
        cert=read(secure_file(path)); require(spki(cert) not in keys,'Existing endpoint key reuse'); keys.add(spki(cert))
    lock=os.open(output.parent/('.'+output.name+'.lock'),os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        st=os.fstat(lock)
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,'Unsafe lock')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        def validate(directory):
            private_dir(directory)
            require({p.name for p in directory.iterdir()}=={'manifest.json','remote-ca.crt','remote-ca.key'},'Unexpected CA files')
            m=json.loads(secure_file(directory/'manifest.json').read_text())
            require(set(m)=={'base','application','days','pin'} and m['base']==base and m['application']==ap and m['days']==days,'CA checkpoint mismatch')
            cert,_=load_ca(directory/'remote-ca.crt',directory/'remote-ca.key',m['pin'])
            require(cert.subject.rfc4514_string()=='CN='+issuer and spki(cert) not in keys,'Remote CA identity or key reuse')
            require(cert.not_valid_after_utc-cert.not_valid_before_utc==timedelta(days=days),'CA validity mismatch')
            return {'remote_ca_sha256':m['pin'],'issuer_cn':issuer}
        if output.exists() or output.is_symlink():
            result=validate(output); fsync_directory(output.parent); return result
        staging=Path(tempfile.mkdtemp(prefix='.remote-ca-',dir=output.parent))
        try:
            start=datetime.now(timezone.utc).replace(microsecond=0)-timedelta(minutes=5)
            key,cert=root(domain,start,start+timedelta(days=days))
            write_new(staging/'remote-ca.key',pem(key))
            write_new(staging/'remote-ca.crt',cert.public_bytes(serialization.Encoding.PEM))
            write_new(staging/'manifest.json',json.dumps({'base':base,'application':ap,'days':days,'pin':fingerprint(cert)},sort_keys=True).encode())
            result=validate(staging); fsync_directory(staging); publish_noreplace(staging,output); fsync_directory(output.parent); return result
        finally:
            if staging.exists(): shutil.rmtree(staging)
    finally: os.close(lock)


def main():
    a=argparse.ArgumentParser(description=__doc__)
    for name in ('inventory','add','output'): a.add_argument('--'+name,type=Path,required=True)
    a.add_argument('--days',type=int,required=True)
    a.add_argument('--authorize-lab-ca',action='store_true',required=True)
    args=a.parse_args(); req=load(args.add); site=load(args.inventory/'group_vars/all/site.yml')
    require(req['authorize_add'] is True and site.get('mq_license_profile')=='developer_lab','Explicit approved lab add required')
    print(json.dumps(provision(plan(load(args.inventory/'hosts.yml'),site,req),args.output,args.days),sort_keys=True,indent=2))

if __name__=='__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: '+str(exc))

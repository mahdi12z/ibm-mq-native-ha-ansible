#!/usr/bin/env python3
"""Provision independent lab application roots for an approved Add-QM plan."""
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
from pki_policy import read, fingerprint, spki
from sign_add_qm import secure_file, load_ca, write_new, publish_noreplace, fsync_directory


def provision(base, output, days):
    require(type(days) is int and 32 <= days <= 3650, 'Invalid CA validity days')
    state = Path(base['state_dir'])
    private_dir(state)
    require(state.resolve() == state, 'Unsafe add state')
    require(json.loads(secure_file(state/'add-plan.json').read_text()) == base, 'Add checkpoint mismatch')
    verify_certificates(base)
    qm = base['qm']['name']
    require(re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}', qm), 'Invalid QM name')
    require(output.is_absolute() and output.resolve() == output and ROOT not in output.parents and output != ROOT and state not in output.parents and output != state, 'Use separate private CA storage outside repository and add state')
    private_dir(output.parent)
    lock = os.open(output.parent/('.'+output.name+'.lock'), os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    try:
        st=os.fstat(lock)
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1, 'Unsafe lock')
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        domains={role: role[0]+'-'+qm for role in ('server','client')}
        def validate(directory):
            private_dir(directory)
            manifest=json.loads(secure_file(directory/'manifest.json').read_text())
            require(set(manifest)=={'base','days','pins'} and manifest['base']==base and manifest['days']==days and set(manifest['pins'])==set(domains), 'CA checkpoint mismatch')
            require({p.name for p in directory.iterdir()}=={'manifest.json','server-ca.crt','server-ca.key','client-ca.crt','client-ca.key'}, 'Unexpected CA files')
            keys={spki(read(state/'signed'/name)) for name in ['replication-ca.crt',*(n+'.crt' for n in base['nodes'])]}
            for role,domain in domains.items():
                ca,_=load_ca(directory/(role+'-ca.crt'),directory/(role+'-ca.key'),manifest['pins'][role])
                require(ca.subject.rfc4514_string()=='CN=FourVM '+domain and spki(ca) not in keys, 'CA identity or key reuse')
                require(ca.not_valid_after_utc-ca.not_valid_before_utc==timedelta(days=days), 'CA validity mismatch')
                keys.add(spki(ca))
            return {role+'_ca_sha256':pin for role,pin in manifest['pins'].items()}
        if output.exists():
            result=validate(output); fsync_directory(output.parent); return result
        staging=Path(tempfile.mkdtemp(prefix='.ca-stage-',dir=output.parent))
        try:
            start=datetime.now(timezone.utc).replace(microsecond=0)-timedelta(minutes=5)
            pins={}
            for role,domain in domains.items():
                key,cert=root(domain,start,start+timedelta(days=days))
                write_new(staging/(role+'-ca.key'),pem(key))
                write_new(staging/(role+'-ca.crt'),cert.public_bytes(serialization.Encoding.PEM))
                pins[role]=fingerprint(cert)
            write_new(staging/'manifest.json',json.dumps({'base':base,'days':days,'pins':pins},sort_keys=True).encode())
            result=validate(staging)
            fsync_directory(staging); publish_noreplace(staging,output); fsync_directory(output.parent)
            return result
        finally:
            if staging.exists(): shutil.rmtree(staging)
    finally:
        os.close(lock)


def main():
    a=argparse.ArgumentParser(description=__doc__)
    for name in ('inventory','add','output'): a.add_argument('--'+name,type=Path,required=True)
    a.add_argument('--days',type=int,required=True)
    a.add_argument('--authorize-lab-ca',action='store_true',required=True)
    args=a.parse_args(); req=load(args.add); site=load(args.inventory/'group_vars/all/site.yml')
    require(req['authorize_add'] is True and site.get('mq_license_profile')=='developer_lab','Explicit approved lab add required')
    base=plan(load(args.inventory/'hosts.yml'),site,req)
    print(json.dumps(provision(base,args.output,args.days),sort_keys=True,indent=2))

if __name__=='__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: '+str(exc))

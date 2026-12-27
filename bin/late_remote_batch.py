#!/usr/bin/env python3
"""Run remote PKI and optional Web enrollment for a completed bulk batch subset."""
import argparse
import os
import re
from pathlib import Path
from types import SimpleNamespace
from add_qm_plan import load, require
from bulk_qm import private_dir, private_file, read_progress, step_name, require_operation_lock
from late_remote_run import inputs, run
from pki_policy import read, spki


def selection(a):
    require(bool(getattr(a,'enroll',False)) == bool(getattr(a,'authorize_tls_refresh',False)),
            'Full enrollment requires --enroll and --authorize-tls-refresh together')
    private_dir(a.batch)
    require_operation_lock(a.batch/'final-inventory')
    private_file(a.manifest)
    private_file(a.batch/'plan.json')
    batch = load(a.batch/'plan.json')
    require(batch['state_dir']==str(a.batch), 'Batch path mismatch')
    require(all(v=='complete' for v in read_progress(batch).values()), 'Batch is incomplete')
    manifest = load(a.manifest)
    require(set(manifest)=={'authorize_remote_batch','queue_managers'} and
            manifest['authorize_remote_batch'] is True, 'Explicit batch approval required')
    choices = manifest['queue_managers']
    require(isinstance(choices,dict) and bool(choices), 'Explicit QM selection required')
    steps = {step_name(s):s for s in batch['steps']}
    require(len(steps)==len(batch['steps']) and set(choices)<=set(steps), 'Unknown or duplicate QM')
    result=[]
    remote_pins=set()
    remote_keys=set()
    for qm, step in steps.items():
        if qm not in choices: continue
        require(re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}',qm), 'Invalid QM name')
        cfg=choices[qm]
        require(isinstance(cfg,dict) and set(cfg)=={'application','web','ca_cert','ca_key','days'}, 'Invalid integration fields')
        inv=a.batch/qm/'inventory'
        req=a.batch/qm/'request.yml'
        require(Path(step['inventory_path'])==inv and Path(step['request_path'])==req,'Snapshot path drift')
        for path in (inv/'hosts.yml', inv/'group_vars/all/site.yml', req): private_file(path)
        require(load(inv/'hosts.yml')==batch['inventory'] and load(inv/'group_vars/all/site.yml')==step['site']
                and load(req)==step['request'], 'Snapshot drift')
        for name in ('application','web','ca_cert','ca_key'):
            require(isinstance(cfg[name],str), 'Path required')
        entry=SimpleNamespace(inventory=inv,add=req,days=cfg['days'],
                              ask_pass=a.ask_pass,ask_become_pass=a.ask_become_pass,
                              enroll=getattr(a,"enroll",False),authorize_tls_refresh=getattr(a,"authorize_tls_refresh",False),
                              **{k:Path(cfg[k]) for k in ('application','web','ca_cert','ca_key')})
        require_operation_lock(inv)
        base, approved, web = inputs(entry)
        # Reissuing a root with the same key cannot bypass trust isolation.
        private_file(entry.ca_cert)
        key = spki(read(entry.ca_cert))
        pin = approved['remote_ca_sha256']
        require(pin not in remote_pins and key not in remote_keys,
                'Remote-admin CA reused across selected queue managers')
        remote_pins.add(pin)
        remote_keys.add(key)
        entry.expected_inputs = (base, approved, web)
        require(base['fingerprint']==step['fingerprint'] and base['qm']['name']==qm, 'Add plan drift')
        result.append(entry)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch',type=Path,required=True)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--enroll',action='store_true')
    parser.add_argument('--authorize-tls-refresh',action='store_true')
    parser.add_argument('--ask-pass',action='store_true')
    parser.add_argument('--ask-become-pass',action='store_true')
    a=parser.parse_args()
    # Entire selected set must pass local validation before the first remote command.
    chosen=selection(a)
    for entry in chosen:
        run(entry)
    if a.enroll:
        print('BATCH_REMOTE_WEB_READBACK_VERIFIED: browser acceptance not performed.')
    else:
        print('BATCH_REMOTE_PKI_VERIFIED: registration and CMS authorization not performed.')


if __name__=='__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: Remote batch failed ('+type(exc).__name__+'); preserve state.')

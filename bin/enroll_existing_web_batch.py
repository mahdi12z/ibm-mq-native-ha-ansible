#!/usr/bin/env python3
"""Enroll an explicit set of application-ready managed QMs from multiple historical batches."""
import argparse
import os
import subprocess
from pathlib import Path
from add_qm_plan import ROOT, load, require
from bulk_qm import private_dir, private_file, require_operation_lock, read_progress, step_name
from add_qm_app import application_plan, validate_signed


def selected(inventory, manifest):
    require_operation_lock(inventory)
    private_file(manifest)
    cfg = load(manifest)
    require(set(cfg)=={'authorize','authorize_tls_refresh','ca_config','vault','days','queue_managers'}
            and cfg['authorize'] is True and cfg['authorize_tls_refresh'] is True,
            'Explicit batch and TLS refresh approvals required')
    require(type(cfg['days']) is int and 31<=cfg['days']<=3650,'Invalid certificate days')
    ca,vault=(Path(cfg[k]) for k in ('ca_config','vault'))
    for path in (ca,vault): private_file(path)
    with vault.open('rb') as f:
        require(f.readline().startswith(b'$ANSIBLE_VAULT;'),'Original Vault required')
    subprocess.run([str(ROOT/'.venv/bin/python'),str(ROOT/'bin/check-existing-ca.py'),'--config',str(ca)],
                   cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
    site=load(inventory/'group_vars/all/site.yml')
    hosts=load(inventory/'hosts.yml')
    registry={q['name']:q for q in site['mq_queue_managers']}
    require(len(registry)==len(site['mq_queue_managers']),'Duplicate current QM')
    choices=cfg['queue_managers']
    require(isinstance(choices,dict) and bool(choices) and set(choices)<=registry.keys(),'Unknown or empty selection')
    workdirs=set()
    result=[]
    for qm,entry in choices.items():
        require(isinstance(entry,dict) and set(entry)=={'batch','application','work','channel'},'Invalid selection fields')
        batch,app,work=(Path(entry[k]) for k in ('batch','application','work'))
        private_dir(batch); private_dir(work); private_file(app)
        require(work not in workdirs,'Duplicate work directory')
        workdirs.add(work)
        original=batch/qm/'inventory'
        request=batch/qm/'request.yml'
        for path in (request,original/'hosts.yml',original/'group_vars/all/site.yml'): private_file(path)
        require_operation_lock(original)
        require(load(original/'hosts.yml')==hosts,'Original physical inventory differs')
        batchplan=load(batch/'plan.json')
        require(batchplan['state_dir']==str(batch) and all(v=='complete' for v in read_progress(batchplan).values()),'Batch incomplete')
        matches=[s for s in batchplan['steps'] if step_name(s)==qm]
        require(len(matches)==1,'QM not in original batch')
        step=matches[0]
        req=load(request)
        require(req==step['request'] and req['authorize_add'] is True and req['queue_manager']==registry[qm],
                'Original request or current QM drift')
        require(step['site']==load(original/'group_vars/all/site.yml'),'Original site drift')
        state=Path(req['state_dir'])
        saved=state/'application'/'app-plan.json'
        private_file(saved)
        base=load(state/'add-plan.json')
        require(base['fingerprint']==step['fingerprint'] and base['qm']==registry[qm],'Original plan drift')
        app_cfg=load(app)
        require(app_cfg['authorize_application'] is True,'Application not approved')
        ap=application_plan(base,app_cfg)
        require(ap==load(saved),'Application plan drift')
        validate_signed(ap)
        # Reuse the real request builder for every selected QM before any remote writes.
        import importlib.util
        spec=importlib.util.spec_from_file_location('managed_web_request',ROOT/'bin/make-managed-web-request.py')
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.build(state/'application',ca,vault,entry['channel'])
        result.append([str(inventory),str(original),str(request),str(app),str(ca),str(vault),
                       str(work),entry['channel'],str(cfg['days']),'--authorize-tls-refresh'])
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory',type=Path)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--ask-pass',action='store_true')
    parser.add_argument('--ask-become-pass',action='store_true')
    args=parser.parse_args()
    flags=[f for f,yes in [('--ask-pass',args.ask_pass),('--ask-become-pass',args.ask_become_pass)] if yes]
    entries=selected(args.inventory,args.manifest)
    for entry in entries:
        subprocess.run(['bash',str(ROOT/'bin/enroll-managed-existing-web.sh'),*entry,*flags],
                       cwd=ROOT,pass_fds=(8,),check=True)
    print('SELECTED EXISTING WEB REGISTRATIONS VERIFIED; browser acceptance remains separate')


if __name__=='__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: existing Web batch failed ('+type(exc).__name__+'); preserve state')

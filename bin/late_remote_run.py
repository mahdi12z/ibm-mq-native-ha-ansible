#!/usr/bin/env python3
"""Approved remote PKI runner with optional separate security and Web enrollment."""
import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

from add_qm_plan import ROOT, load, plan, require, verify_certificates
from add_qm_app import application_plan, validate_signed, verify_schema, require_same_client_dns
from add_qm_web import web_plan, web_identities, ccdt
from bulk_qm import private_dir, private_file, private_location, require_operation_lock, write_exact
from late_application_run import checkpoint
from pki_policy import read, spki
from remote_pki_validate import validate_public_bundle
from sign_add_qm import load_ca, secure_file
from sign_add_qm_remote import sign
from cryptography import x509
import jsonschema

PHASES = ('prepared', 'signed', 'import-started', 'verified')


def application_leaf_paths(signed, app):
    """Only mTLS application identities have issued client certificates."""
    if app.get('authentication', 'mtls') == 'os_password':
        return []
    return [signed/('client-'+u['name']+'.crt') for u in app['clients']]


def inputs(a):
    private_location(a.inventory)
    for path in (a.inventory/'hosts.yml', a.inventory/'group_vars/all/site.yml',
                 a.add, a.application, a.web, a.ca_cert, a.ca_key):
        private_file(path)
    req, app, cfg = map(load, (a.add, a.application, a.web))
    require(req.get('authorize_add') is True and app.get('authorize_application') is True
            and cfg.get('authorize_web') is True, 'All three explicit approvals required')
    base = plan(load(a.inventory/'hosts.yml'), load(a.inventory/'group_vars/all/site.yml'), req)
    state = Path(base['state_dir'])
    private_dir(state)
    require(load(secure_file(state/'add-plan.json')) == base, 'Add checkpoint mismatch')
    verify_certificates(base)
    ap = application_plan(base, app)
    require(load(secure_file(state/'application'/'app-plan.json')) == ap, 'Application checkpoint mismatch')
    verify_schema(ap, write=False)
    validate_signed(ap)
    p = web_plan(base, cfg)
    require_same_client_dns(base, app, cfg)
    require(cfg['channel_name'] != app['channel_name'], 'Dedicated Web channel required')
    require(all(cfg[k] == app[k] for k in ('server_ca_sha256','client_ca_sha256')), 'Application CA drift')
    require(cfg['node_server_sha256'] == {n: v['qm-application'] for n,v in ap['pins'].items()},
            'Application server leaf drift')
    vault = Path(cfg['vault_file'])
    private_file(vault)
    with vault.open('rb') as f:
        require(f.readline().startswith(b'$ANSIBLE_VAULT;'), 'Original encrypted vault required')
    require(type(a.days) is int and 31 <= a.days <= 3650, 'Invalid days')
    ca, _ = load_ca(a.ca_cert, a.ca_key, cfg['remote_ca_sha256'])
    require(ca.subject == x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, cfg['issuer_cn'])]),
            'Remote CA subject mismatch')
    signed = state/'application'/'signed'
    existing = [state/'signed'/'replication-ca.crt', signed/'server-ca.crt', signed/'client-ca.crt']
    existing += [state/'signed'/(n+'.crt') for n in base['nodes']]
    existing += [signed/('server-'+n+'.crt') for n in base['nodes']]
    existing += application_leaf_paths(signed, app)
    require(all(spki(read(secure_file(f))) != spki(ca) for f in existing), 'Remote CA key reuse')
    for n in base['nodes']:
        jsonschema.validate(ccdt(p), load(secure_file(state/'application'/('ccdt-schema-'+n+'.json'))))
    return base, cfg, p


def read_done(directory, fingerprint):
    done = []
    for phase in PHASES:
        f = directory/(phase+'.json')
        if f.exists() or f.is_symlink():
            require(len(done) == PHASES.index(phase), 'Noncontiguous checkpoints')
            require(load(secure_file(f)) == {'phase':phase, 'fingerprint':fingerprint}, 'Checkpoint drift')
            done.append(phase)
    return done


ENROLL_PHASES = ('security-started','secured','registered','verified')


def enroll_web(a, directory, signed_cfg, wrapper, final):
    require(getattr(a,'authorize_tls_refresh',False), 'Explicit TLS refresh approval required')
    state = directory/'enrollment'
    private_dir(state, create=True)
    frozen = {'configuration':signed_cfg,'authorize_tls_refresh':True}
    fingerprint = hashlib.sha256(json.dumps(frozen,sort_keys=True).encode()).hexdigest()
    write_exact(state/'plan.json',frozen,as_json=True)
    done=[]
    for phase in ENROLL_PHASES:
        path=state/(phase+'.json')
        if path.exists() or path.is_symlink():
            require(len(done)==ENROLL_PHASES.index(phase),'Noncontiguous enrollment checkpoints')
            require(load(secure_file(path))=={'phase':phase,'fingerprint':fingerprint},'Enrollment checkpoint drift')
            done.append(phase)
    require('security-started' not in done or 'secured' in done,
            'Interrupted security enrollment; manual recovery required, never replay TLS refresh')
    if 'secured' not in done:
        checkpoint(state,'security-started',fingerprint)
        wrapper('add-qm-web.sh','secure',final)
        checkpoint(state,'secured',fingerprint)
    if 'registered' not in done:
        wrapper('add-qm-web.sh','apply',final)
        checkpoint(state,'registered',fingerprint)
    wrapper('add-qm-web.sh','verify',final)
    if 'verified' not in done:
        checkpoint(state,'verified',fingerprint)
    print('REMOTE_WEB_READBACK_VERIFIED: authenticated Console acceptance remains separate.')


def run(a):
    require(bool(getattr(a,'enroll',False)) == bool(getattr(a,'authorize_tls_refresh',False)),
            'Full enrollment requires --enroll and --authorize-tls-refresh together')
    require_operation_lock(a.inventory)
    base, cfg, p = inputs(a)
    require(getattr(a, 'expected_inputs', (base,cfg,p)) == (base,cfg,p), 'Batch approval drift')
    web = Path(p['state_dir'])
    private_dir(web, create=True)
    directory = web/'runner'
    private_dir(directory, create=True)
    frozen = {'plan':p, 'days':a.days, 'application':load(a.application)}
    fingerprint = hashlib.sha256(json.dumps(frozen,sort_keys=True).encode()).hexdigest()
    write_exact(directory/'plan.json', frozen, as_json=True)
    done = read_done(directory, fingerprint)
    # Use immutable private copies for downstream calls. Re-check the approved inputs before each command.
    snapshot = directory/'approved-web.yml'
    write_exact(snapshot, cfg)
    flags = [f for f, yes in [('--ask-pass',a.ask_pass),('--ask-become-pass',a.ask_become_pass)] if yes]
    final = directory/'final-web.yml'
    def check_inputs():
        require(inputs(a)==(base,cfg,p) and load(a.application)==frozen['application'],
                'Approval or input drift')
        private_file(snapshot)
        require(load(snapshot)==cfg, 'Approved Web snapshot drift')
        require(load(secure_file(directory/'plan.json'))==frozen, 'Runner plan drift')

    def check_signed(expected):
        private_file(final)
        require(load(final)==expected, 'Signed Web snapshot drift')
        require({k:v for k,v in expected.items() if k!='node_client_sha256'} ==
                {k:v for k,v in cfg.items() if k!='node_client_sha256'}, 'Signed config drift')
        actual = web_plan(base, expected)
        require(load(secure_file(web/'bundle'/'signing-result.json')) ==
                {'config':expected,'days':a.days,'identities':web_identities(p)}, 'Signed bundle drift')
        validate_public_bundle(actual,web/'bundle')

    def wrapper(script, phase, config):
        check_inputs()
        if config == final:
            check_signed(signed_cfg)
        subprocess.run(['bash', str(ROOT/'bin'/script), phase, str(a.inventory), str(a.add),
                        str(config), *flags, *(['--authorize-tls-refresh'] if phase=='secure' else [])], cwd=ROOT, pass_fds=(8,), check=True)
        check_inputs()
        if config == final:
            check_signed(signed_cfg)
    wrapper('add-qm-app.sh', 'verify', a.application)
    if 'prepared' not in done:
        require(not (web/'bundle').exists() and not (web/'bundle').is_symlink(), 'Untracked existing signed bundle')
        wrapper('add-qm-web-pki.sh', 'prepare', snapshot)
        checkpoint(directory,'prepared',fingerprint)
    if 'signed' not in done:
        check_inputs()
        signed_cfg = sign(base, cfg, web_identities(p), a.ca_cert, a.ca_key, a.days)
        write_exact(final, signed_cfg)
        checkpoint(directory,'signed',fingerprint)
    private_file(final)
    signed_cfg = load(final)
    check_signed(signed_cfg)
    # Never blindly retry interrupted JKS writes. A successful readback can recover a lost checkpoint.
    if 'import-started' not in done:
        checkpoint(directory,'import-started',fingerprint)
        wrapper('add-qm-web-pki.sh','import',final)
    wrapper('add-qm-web-pki.sh','verify',final)
    if 'verified' not in done:
        checkpoint(directory,'verified',fingerprint)
    if getattr(a,'enroll',False):
        enroll_web(a,directory,signed_cfg,wrapper,final)
    else:
        print('REMOTE_PKI_VERIFIED: CMS trust, MQ authorization and Web registration remain separate.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('inventory','add','application','web','ca-cert','ca-key'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--days', type=int, required=True)
    parser.add_argument('--enroll', action='store_true')
    parser.add_argument('--authorize-tls-refresh', action='store_true')
    parser.add_argument('--ask-pass', action='store_true')
    parser.add_argument('--ask-become-pass', action='store_true')
    run(parser.parse_args())


if __name__ == '__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: Remote runner failed ('+type(exc).__name__+'); inspect phase and preserve state.')

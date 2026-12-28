#!/usr/bin/env python3
"""Validate draft inputs and sign node-local CSRs for an existing QM."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import yaml
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.x509.oid import NameOID

from add_qm_web import web_plan, ccdt
from bulk_qm import private_dir, private_file, write_exact
from pki_policy import read, fingerprint, check_ca, spki
from remote_identity import configured
from sign_add_qm import load_ca, write_new, publish_noreplace, fsync_directory
from sign_add_qm_application import issue
from remote_pki_validate import validate_remote_identity
import runpy
attach_app_contract = runpy.run_path(str(Path(__file__).with_name('plan-existing-web-security.py')))['attach_app_contract']

def require(ok, message):
    if not ok:
        raise ValueError(message)


def build(inventory, draft, contract, days):
    from existing_qm_web import local_schema
    import jsonschema
    for path in (draft, contract):
        private_file(path)
    cfg = yaml.safe_load(draft.read_text())
    require(set(cfg) == {'authorize_registration','queue_manager','state_dir','ca_config','schema','web'}
            and cfg['authorize_registration'] is True, 'Explicit registration approval required')
    web = cfg['web']
    require(web.get('authorize_web') is True and web.get('authorize_security_refresh') is True
            and web.get('node_client_sha256') == {}, 'Draft must have empty client pins and explicit approvals')
    require(31 <= days <= 3650, 'Invalid certificate lifetime')
    state = Path(cfg['state_dir'])
    private_dir(state)
    ca_path = Path(cfg['ca_config'])
    private_file(ca_path)
    ca_cfg = yaml.safe_load(ca_path.read_text())
    require(set(ca_cfg) == {'replication','application_server','application_client','remote_admin'}, 'Invalid CA roles')
    pins, keys = {}, set()
    from add_qm_app import public_file
    for role, entry in ca_cfg.items():
        cert_path = Path(entry['certificate'])
        require(cert_path.is_absolute() and cert_path.resolve() == cert_path, 'Unsafe CA path')
        cert = read(public_file(cert_path))
        check_ca(cert, datetime.now(timezone.utc))
        pins[role] = fingerprint(cert)
        require(pins[role] == entry['sha256'] and spki(cert) not in keys, 'CA pin or separation mismatch')
        keys.add(spki(cert))
    for field, role in [('remote_ca_sha256','remote_admin'), ('server_ca_sha256','application_server'),
                        ('client_ca_sha256','application_client')]:
        require(web[field] == pins[role], 'CA pin mismatch')
    remote = read(Path(ca_cfg['remote_admin']['certificate']))
    cn = remote.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    require(len(remote.subject) == len(cn) == 1 and cn[0].value == web['issuer_cn'], 'Issuer mismatch')
    inv = yaml.safe_load((inventory/'hosts.yml').read_text())
    site = yaml.safe_load((inventory/'group_vars/all/site.yml').read_text())
    nodes = inv['all']['children']['mq_nodes']['hosts']
    require(len(nodes) == 3 and all(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', n) for n in nodes), 'Invalid nodes')
    qms = [q for q in site['mq_queue_managers'] if q['name'] == cfg['queue_manager']]
    require(len(qms) == 1 and re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}', cfg['queue_manager']), 'Invalid QM')
    require(sum(q['listener_port'] == qms[0]['listener_port'] for q in site['mq_queue_managers']) == 1,
            'Listener collision')
    identities = configured(nodes, site, occupied=[inv['all']['vars']['ansible_user']])
    require(set(web.get('client_endpoints', {})) == set(nodes), 'Explicit DNS endpoints required')
    # Shape validation only. These placeholders never leave this function and
    # cannot authorize import or security enrollment.
    shape = dict(web, node_client_sha256={
        n: hashlib.sha256(('shape-only:' + n).encode()).hexdigest() for n in nodes})
    base = {'qm': qms[0], 'nodes': nodes, 'ca_sha256': pins['replication'],
            'state_dir': str(state), 'remote_admin_identities': identities}
    shape_plan = web_plan(base, shape)
    shape_plan['remote_admin_identities'] = identities
    attach_app_contract(shape_plan, yaml.safe_load(contract.read_text()))
    schema = Path(cfg['schema'])
    schema_data = json.loads(public_file(schema).read_text())
    local_schema(schema_data)
    jsonschema.validate(ccdt(shape_plan), schema_data)
    vault = Path(web['vault_file'])
    private_file(vault)
    require(vault.read_bytes().startswith(b'$ANSIBLE_VAULT;'), 'Encrypted Vault required')
    return {'inventory': str(inventory), 'draft': str(draft), 'contract': str(contract),
            'state': str(state), 'qm': cfg['queue_manager'], 'identities': identities,
            'qms': [q['name'] for q in site['mq_queue_managers']],
            'vault': str(vault), 'days': days, 'ca_config': str(ca_path),
            'input_sha256': hashlib.sha256(json.dumps([cfg, yaml.safe_load(contract.read_text()),
                inv, site, ca_cfg], sort_keys=True).encode()).hexdigest()}


def sign(plan):
    state = Path(plan['state'])
    stage = state/'bootstrap'
    private_dir(stage)
    csr_dir = stage/'csr'
    private_dir(csr_dir)
    cfg = yaml.safe_load(Path(plan['draft']).read_text())
    ca_cfg = yaml.safe_load(Path(plan['ca_config']).read_text())
    remote = ca_cfg['remote_admin']
    ca, key = load_ca(remote['certificate'], remote['private_key'], remote['sha256'])
    server = read(Path(ca_cfg['application_server']['certificate']))
    require(fingerprint(server) == cfg['web']['server_ca_sha256'], 'Server CA changed')
    leaves = {}
    seen = set()
    for node, user in sorted(plan['identities'].items()):
        path = csr_dir/(node + '.csr')
        private_file(path)
        csr = x509.load_pem_x509_csr(path.read_bytes())
        public = csr.public_key().public_bytes(serialization.Encoding.DER,
                                               serialization.PublicFormat.SubjectPublicKeyInfo)
        require(public not in seen, 'Duplicate CSR key')
        seen.add(public)
        leaves[node] = issue(csr, ca, key, user, None, 'clientAuth', plan['days'])
    final = dict(cfg)
    final['web'] = dict(cfg['web'], node_client_sha256={n: fingerprint(c) for n,c in leaves.items()})
    from add_qm_web import web_plan
    # The final request is independently checked by existing_qm_web before import.
    output = stage/'bundle'
    require(not output.exists() and not output.is_symlink(), 'Signed bundle already exists')
    tmp = Path(tempfile.mkdtemp(prefix='.sign-', dir=stage))
    try:
        (tmp/'ca').mkdir(mode=0o700)
        (tmp/'issued').mkdir(mode=0o700)
        qm = plan['qm']
        write_new(tmp/'ca'/('remote-admin-' + qm + '.crt'), ca.public_bytes(serialization.Encoding.PEM))
        write_new(tmp/'ca'/('application-server-' + qm + '.crt'), server.public_bytes(serialization.Encoding.PEM))
        for node, cert in leaves.items():
            pem = cert.public_bytes(serialization.Encoding.PEM)
            validate_remote_identity((csr_dir/(node+'.csr')).read_bytes(), pem, ca,
                                     plan['identities'][node], final['web']['node_client_sha256'][node])
            write_new(tmp/'issued'/(node+'.crt'), pem)
        fsync_directory(tmp/'ca')
        fsync_directory(tmp/'issued')
        fsync_directory(tmp)
        publish_noreplace(tmp, output)
        fsync_directory(stage)
    finally:
        import shutil
        if tmp.exists():
            shutil.rmtree(tmp)
    write_exact(stage/'approved-web.yml', final)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase', choices=['plan','sign','verify'])
    p.add_argument('--inventory', type=Path, required=True)
    p.add_argument('--draft', type=Path, required=True)
    p.add_argument('--contract', type=Path, required=True)
    p.add_argument('--days', type=int, required=True)
    a = p.parse_args()
    os.umask(0o077)
    plan = build(a.inventory, a.draft, a.contract, a.days)
    if a.phase == 'plan':
        print(json.dumps({'bootstrap': plan}))
        return
    stage = Path(plan['state'])/'bootstrap'
    private_dir(stage)
    frozen = stage/'plan.json'
    private_file(frozen)
    require(json.loads(frozen.read_text()) == {'bootstrap': plan}, 'Bootstrap input drift')
    if a.phase == 'sign':
        sign(plan)
    else:
        from existing_qm_web import prepare
        final = stage/'approved-web.yml'
        prepare(a.inventory, final, 'plan')
        cfg = yaml.safe_load(final.read_text())
        ca_cfg = yaml.safe_load(Path(plan['ca_config']).read_text())
        ca = read(Path(ca_cfg['remote_admin']['certificate']))
        for node, user in plan['identities'].items():
            csr, leaf = stage/'csr'/(node+'.csr'), stage/'bundle/issued'/(node+'.crt')
            private_file(csr)
            private_file(leaf)
            validate_remote_identity(csr.read_bytes(), leaf.read_bytes(), ca, user,
                                     cfg['web']['node_client_sha256'][node])
        for path, pin in [(stage/'bundle/ca'/('remote-admin-'+plan['qm']+'.crt'), cfg['web']['remote_ca_sha256']),
                          (stage/'bundle/ca'/('application-server-'+plan['qm']+'.crt'), cfg['web']['server_ca_sha256'])]:
            private_file(path)
            require(fingerprint(read(path)) == pin, 'Bundle CA changed')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('STOP: external PKI validation failed (' + type(exc).__name__ + ')', file=sys.stderr)
        sys.exit(1)

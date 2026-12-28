#!/usr/bin/env python3
"""Freeze a registration-only existing-QM plan; no Add-QM checkpoint is fabricated."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from datetime import datetime, timezone
import jsonschema
from add_qm_plan import load, require, ROOT
from add_qm_web import web_plan, web_identities, ccdt
from add_qm_app import public_file
from pki_policy import read, check_ca, fingerprint, spki
from remote_identity import configured
from bulk_qm import private_dir, private_file, write_exact, require_operation_lock


def local_schema(value):
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ('$ref', '$dynamicRef'):
                require(isinstance(v, str) and v.startswith('#'), 'External schema reference')
            local_schema(v)
    elif isinstance(value, list):
        for v in value:
            local_schema(v)


def prepare(inventory, request, phase):
    private_file(request)
    cfg = load(request)
    require(set(cfg) == {'authorize_registration','queue_manager','state_dir','ca_config','schema','web'},
            'Unexpected adoption request fields')
    require(type(cfg['authorize_registration']) is bool, 'Explicit registration approval required')
    require(phase == 'plan' or cfg['authorize_registration'] is True, 'Registration approval required')
    inv = load(inventory/'hosts.yml')
    site = load(inventory/'group_vars/all/site.yml')
    nodes = inv['all']['children']['mq_nodes']['hosts']
    require(len(nodes)==3, 'Require three MQ nodes')
    qms = site['mq_queue_managers']
    names = [q['name'] for q in qms]
    require(len(names)==len(set(names)) and all(re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}', n) for n in names),
            'Invalid QM registry')
    target = [q for q in qms if q['name']==cfg['queue_manager']]
    require(len(target)==1 and type(target[0]['listener_port']) is int and 1024<=target[0]['listener_port']<=65535,
            'Unknown QM or invalid listener')
    require(sum(q['listener_port']==target[0]['listener_port'] for q in qms)==1, 'Listener collision')
    state = Path(cfg['state_dir'])
    require(state.is_absolute() and state.resolve()==state and ROOT not in (state,*state.parents),
            'Private external state required')
    private_dir(state)
    ca_path = Path(cfg['ca_config'])
    private_file(ca_path)
    ca_cfg = load(ca_path)
    roles = ('replication','application_server','application_client','remote_admin')
    require(set(ca_cfg)==set(roles), 'Expected existing CA contract')
    pins, keys = {}, set()
    remote_cn = None
    for role in roles:
        path = Path(ca_cfg[role]['certificate'])
        require(path.is_absolute() and path.resolve()==path, 'Unsafe CA path')
        ca = read(public_file(path))
        check_ca(ca,datetime.now(timezone.utc))
        pins[role] = fingerprint(ca)
        require(pins[role]==ca_cfg[role]['sha256'] and spki(ca) not in keys, 'CA pin or key separation failed')
        keys.add(spki(ca))
        if role == 'remote_admin':
            from cryptography.x509.oid import NameOID
            cn = ca.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
            require(len(cn)==len(ca.subject)==1, 'Expected simple remote CA subject')
            remote_cn = cn[0].value
    web = cfg['web']
    require(web['authorize_web'] is True and web['issuer_cn']==remote_cn, 'Web approval or CA subject mismatch')
    require(all(web[k]==pins[r] for k,r in [('remote_ca_sha256','remote_admin'),('server_ca_sha256','application_server'),('client_ca_sha256','application_client')]),
            'Web CA pins differ from original')
    base = {'qm':target[0], 'nodes':nodes, 'ca_sha256':pins['replication'], 'state_dir':str(state)}
    base['remote_admin_identities'] = configured(nodes,site,occupied=[inv['all']['vars']['ansible_user']])
    p = web_plan(base,web)
    p['state_dir'] = str(state)
    p['remote_admin_identities'] = web_identities(p)
    schema = public_file(Path(cfg['schema'])).read_bytes()
    parsed = json.loads(schema)
    local_schema(parsed)
    data = ccdt(p)
    jsonschema.validate(data, parsed)
    p['schema_sha256'] = hashlib.sha256(schema).hexdigest()
    vault = Path(web['vault_file'])
    private_file(vault)
    with vault.open('rb') as f:
        require(f.readline().startswith(b'$ANSIBLE_VAULT;'), 'Encrypted Vault required')
    # Match the existing add_qm_app.exact_json serialization, including no newline.
    raw = json.dumps(data,indent=2,sort_keys=True)
    p['ccdt_sha256'] = hashlib.sha256(raw.encode()).hexdigest()
    p['registration_id'] = hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest()
    if phase != 'plan':
        require_operation_lock(inventory)
        if phase != 'apply':
            private_file(state/'existing-web-plan.json')
        write_exact(state/'existing-web-plan.json',p,as_json=True)
        file = state/(target[0]['name']+'.web.ccdt.json')
        if file.exists() or file.is_symlink():
            private_file(file)
            require(file.read_text()==raw,'CCDT drift')
        else:
            require(phase == 'apply', 'Missing frozen CCDT')
            fd=os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'w') as f:
                f.write(raw); f.flush(); os.fsync(f.fileno())
    return {'existing_web_plan':p,'existing_web_phase':phase,'existing_web_qms':names}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=['plan','apply','verify','rollback'])
    parser.add_argument('inventory',type=Path)
    parser.add_argument('request',type=Path)
    a=parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(prepare(a.inventory,a.request,a.phase)))
    except Exception as exc:
        parser.exit(1,'STOP: existing Web plan rejected ('+type(exc).__name__+')\n')


if __name__=='__main__':
    main()

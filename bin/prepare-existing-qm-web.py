#!/usr/bin/env python3
"""Prepare private, per-QM Web requests from audited site inputs. No MQ writes."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys

import yaml
from cryptography.x509.oid import NameOID

from add_qm_app import public_file
from bulk_qm import private_dir, private_file, write_exact
from pki_policy import read, fingerprint, check_ca
from remote_identity import configured


def require(ok, message):
    if not ok:
        raise ValueError(message)


def prepare(a):
    for path in (a.policy, a.report, a.ca_config, a.vault):
        private_file(path)
    private_dir(a.output)
    require(a.schema.is_absolute() and a.schema.resolve() == a.schema, 'Canonical schema path required')
    public_file(a.schema)
    require(a.vault.read_bytes().startswith(b'$ANSIBLE_VAULT;'), 'Encrypted Web Vault required')
    inv = yaml.safe_load((a.inventory / 'hosts.yml').read_text())
    site = yaml.safe_load((a.inventory / 'group_vars/all/site.yml').read_text())
    nodes = inv['all']['children']['mq_nodes']['hosts']
    require(len(nodes) == 3 and re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}', a.qm), 'Invalid inventory or QM')
    require(sum(q['name'] == a.qm for q in site['mq_queue_managers']) == 1, 'QM not uniquely registered')
    require('remote_admin_identities' in site or a.allow_legacy_identities,
            'Set explicit remote_admin_identities in site.yml or approve legacy mapping')
    identities = configured(nodes, site, occupied=[inv['all']['vars']['ansible_user']])
    policy = yaml.safe_load(a.policy.read_text())
    require(set(policy) == {'queue_managers'}, 'Invalid site policy')
    p = policy['queue_managers'][a.qm]
    require({'application', 'web_channel'} <= set(p) <=
            {'application', 'web_channel', 'client_endpoints'},
            'Invalid QM policy fields')
    app = p['application']
    require(set(app) == {'authentication', 'channel', 'users'} and
            app['authentication'] in {'os_password', 'mtls'}, 'Invalid application contract')
    require(isinstance(app['users'], list) and app['users'] and
            len(set(app['users'])) == len(app['users']) and
            all(isinstance(u, str) and re.fullmatch(r'[a-z][a-z0-9_-]{0,11}', u)
                and u not in {'root', 'mqm'} for u in app['users']), 'Invalid application users')
    require(not set(app['users']) & set(identities.values()), 'Application and Web identities overlap')
    for channel in (app['channel'], p['web_channel']):
        require(isinstance(channel, str) and re.fullmatch(r'[A-Z][A-Z0-9_.]{0,19}', channel)
                and not channel.startswith(('SYSTEM.', 'AMQ.')), 'Invalid channel')
    require(app['channel'] != p['web_channel'], 'Web and App channels overlap')
    endpoints = p.get('client_endpoints') or {
        n: (nodes[n] or {}).get('mq_client_connection_host') for n in nodes}
    require(set(endpoints) == set(nodes) and all(isinstance(v, str) and v for v in endpoints.values()),
            'Set client DNS for every node in inventory or site policy')
    private_dir(a.public_certs)
    certificates = {n: a.public_certs / (n + '.pem') for n in nodes}
    report = json.loads(a.report.read_text())
    observed = report['queue_managers'][a.qm]
    require(observed['ha'] == 'healthy' and set(observed['web_registration']) == set(nodes)
            and set(observed['web_registration'].values()) == {'missing'}
            and set(observed['web_source_state'].values()) == {'read'},
            'Healthy HA and confirmed absent Web registrations required')
    obs = observed['active_observation'] or {}
    channels = obs.get('channels')
    require(isinstance(channels, list), 'Missing active channel readback')
    channel_map = {c.get('CHANNEL'): c for c in channels}
    channel = channel_map.get(app['channel'], {})
    require(channel.get('CHLTYPE') == 'SVRCONN' and (channel.get('SSLCIPH') or '').strip()
            and channel.get('SSLCAUTH') == ('REQUIRED' if app['authentication'] == 'mtls' else 'OPTIONAL')
            and p['web_channel'] not in channel_map, 'Application or Web channel readback differs')
    require(obs.get('qmgr', {}).get('CHLAUTH') == 'ENABLED' and
            (obs.get('auth') or {}).get('AUTHTYPE') == 'IDPWOS', 'Unsupported authentication policy')
    rules = obs.get('rules') or []
    maps = [r for r in rules if r.get('CHLAUTH') == app['channel'] and
            r.get('TYPE') == ('USERMAP' if app['authentication'] == 'os_password' else 'SSLPEERMAP')]
    require(len(maps) == len(app['users']), 'Application mapping count differs')
    for user in app['users']:
        require(sum(r.get('MCAUSER') == user and r.get('USERSRC') == 'MAP' and
                    (r.get('CLNTUSER') == user if app['authentication'] == 'os_password'
                     else r.get('SSLPEER') == 'CN=' + user) for r in maps) == 1,
                'Application identity mapping differs')
    ca_cfg = yaml.safe_load(a.ca_config.read_text())
    roles = ('replication', 'application_server', 'application_client', 'remote_admin')
    require(set(ca_cfg) == set(roles), 'Invalid CA contract')
    cas = {}
    for role in roles:
        path = Path(ca_cfg[role]['certificate'])
        require(path.is_absolute() and path.resolve() == path, 'Unsafe CA path')
        cert = read(public_file(path))
        check_ca(cert, datetime.now(timezone.utc))
        require(fingerprint(cert) == ca_cfg[role]['sha256'], 'CA fingerprint mismatch')
        cas[role] = cert
    cn = cas['remote_admin'].subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    require(len(cn) == len(cas['remote_admin'].subject) == 1, 'Simple remote CA CN required')
    pins = {}
    for node, path in certificates.items():
        require(path.is_absolute() and path.resolve() == path, 'Unsafe server certificate path')
        cert = read(public_file(path))
        cert.verify_directly_issued_by(cas['application_server'])
        now = datetime.now(timezone.utc)
        require(cert.not_valid_before_utc <= now < cert.not_valid_after_utc, 'Expired server certificate')
        pins[node] = fingerprint(cert)
    require(len(set(pins.values())) == 3, 'Distinct node server certificates required')
    target = a.output / a.qm
    target.mkdir(mode=0o700)  # Exclusive, never replace an earlier request.
    state = target / 'state'
    state.mkdir(mode=0o700)
    approved = a.approve_request
    draft = {'authorize_registration': approved, 'queue_manager': a.qm,
             'state_dir': str(state), 'ca_config': str(a.ca_config), 'schema': str(a.schema),
             'web': {'authorize_web': approved, 'authorize_security_refresh': approved,
                     'channel_name': p['web_channel'], 'issuer_cn': cn[0].value,
                     'remote_ca_sha256': ca_cfg['remote_admin']['sha256'],
                     'server_ca_sha256': ca_cfg['application_server']['sha256'],
                     'client_ca_sha256': ca_cfg['application_client']['sha256'],
                     'node_client_sha256': {}, 'node_server_sha256': pins,
                     'client_endpoints': endpoints, 'vault_file': str(a.vault)}}
    contract = {'authentication': app['authentication'], 'application_channel': app['channel'],
                'application_users': app['users']}
    write_exact(target / 'web-draft.yml', draft)
    write_exact(target / 'app-contract.yml', contract)
    print('REQUESTS PREPARED:', target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('inventory', 'policy', 'report', 'ca-config', 'schema', 'vault', 'output', 'public-certs'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--qm', required=True)
    parser.add_argument('--approve-request', action='store_true')
    parser.add_argument('--allow-legacy-identities', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    for name in ('inventory', 'policy', 'report', 'ca_config', 'schema', 'vault', 'output', 'public_certs'):
        path = getattr(args, name)
        require(path.is_absolute() and path.resolve() == path, 'Absolute canonical paths required')
    prepare(args)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('STOP: request preparation failed (' + type(exc).__name__ + ')', file=sys.stderr)
        sys.exit(1)

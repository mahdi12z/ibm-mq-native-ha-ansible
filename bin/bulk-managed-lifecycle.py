#!/usr/bin/env python3
"""Complete a new managed bulk batch through Web enrollment and observability."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from add_qm_plan import ROOT, load, require
from add_qm_app import object_name
from bulk_qm import (build_plan, private_dir, private_file, read_progress,
                     require_operation_lock, step_name, write_exact)


def prepare(inventory, manifest, policy):
    for path in (manifest, policy):
        private_file(path)
    cfg = load(policy)
    require(set(cfg) == {'authorize_tls_refresh', 'ca_config', 'vault', 'days',
                         'web_channels', 'work_dir', 'prometheus_config',
                         'roster_port', 'authorize_federation_http', 'client_csrs'} and
            cfg['authorize_tls_refresh'] is True and cfg['authorize_federation_http'] is True,
            'Explicit Web TLS and federation HTTP approvals required')
    require(type(cfg['days']) is int and 31 <= cfg['days'] <= 3650, 'Invalid leaf lifetime')
    require(type(cfg['roster_port']) is int and 1024 <= cfg['roster_port'] <= 65535,
            'Invalid roster port')
    ca, vault, prom = (Path(cfg[k]) for k in ('ca_config', 'vault', 'prometheus_config'))
    for path in (ca, vault, prom):
        private_file(path)
    with vault.open('rb') as stream:
        require(stream.readline().startswith(b'$ANSIBLE_VAULT;'), 'Encrypted original Vault required')
    work = Path(cfg['work_dir'])
    private_dir(work)
    bulk = load(manifest)
    plan = build_plan(load(inventory/'hosts.yml'), load(inventory/'group_vars/all/site.yml'), bulk)
    state = Path(plan['state_dir'])
    require(work != state and state not in work.parents and work not in state.parents,
            'Lifecycle work must be separate from the immutable bulk state')
    require(bulk['authorize_add'] is True and plan['final_monitoring_config'] is not None,
            'Approved new-QM and monitoring stages required')
    names = {step_name(s) for s in plan['steps']}
    require(isinstance(cfg['web_channels'], dict) and set(cfg['web_channels']) == names,
            'Explicit Web channel for every new QM required')
    ca_info = load(ca)
    mtls = {step_name(s) for s in plan['steps']
            if s.get('application_config', {}).get('authentication', 'mtls') == 'mtls'}
    require(isinstance(cfg['client_csrs'], dict) and set(cfg['client_csrs']) == mtls,
            'Explicit client CSR directory required for each mTLS App only')
    for directory in cfg['client_csrs'].values():
        private_dir(Path(directory))
    for step in plan['steps']:
        name = step_name(step)
        app = step.get('application_config', {})
        channel = cfg['web_channels'][name]
        require(app.get('authorize_application') is True and 'web_config' not in step,
                'Approved App required; do not mix legacy Web integration with managed lifecycle')
        require(object_name(channel, 20) and channel != app['channel_name'], 'Invalid separate Web channel')
        for key, role in (('server_ca_sha256', 'application_server'),
                          ('client_ca_sha256', 'application_client')):
            require(app[key] == ca_info[role]['sha256'], 'Application CA pin mismatch')
    require(bulk['replication_ca_sha256'] == ca_info['replication']['sha256'], 'Replication CA pin mismatch')
    prom_cfg = load(prom)
    monitor = plan['final_monitoring_config']
    require(prom_cfg['mq_prometheus_cluster'] == monitor['monitoring_cluster'],
            'Monitoring and Prometheus cluster label mismatch')
    occupied = set(plan['final_monitoring_ports'].values()) | {bulk['discovery_port'], 9100}
    for q in plan['final_site']['mq_queue_managers']:
        occupied.update(q[k] for k in ('listener_port', 'replication_port'))
    occupied.add(int(prom_cfg['mq_prometheus_listen'].rsplit(':', 1)[1]))
    require(cfg['roster_port'] in bulk['additional_reserved_ports'], 'Reserve the roster port in the bulk manifest')
    require(cfg['roster_port'] not in occupied, 'Roster port collision')
    return cfg, plan, ca_info


def execute(inventory, manifest, policy, flags):
    require_operation_lock(inventory)
    cfg, plan, ca = prepare(inventory, manifest, policy)
    work = Path(cfg['work_dir'])
    state = Path(plan['state_dir'])
    # Freeze the intent before any remote mutation; never place work inside new batch state.
    write_exact(work/'lifecycle.yml', {'policy': cfg, 'plan': plan})
    def run(argv, **kwargs):
        subprocess.run(argv, cwd=ROOT, check=True, pass_fds=(8,), **kwargs)
    run([sys.executable, str(ROOT/'bin/check-existing-ca.py'), '--config', cfg['ca_config']])
    signing = work/'application-signing'
    private_dir(signing, create=True)
    for step in plan['steps']:
        name = step_name(step)
        inputs = {'authorize_signing': True, 'days': cfg['days'],
                  'server-cert': ca['application_server']['certificate'],
                  'server-key': ca['application_server']['private_key'],
                  'client-cert': ca['application_client']['certificate']}
        if name in cfg['client_csrs']:
            inputs.update({'client-key': ca['application_client']['private_key'],
                           'client-csrs': cfg['client_csrs'][name]})
        write_exact(signing/(name+'.yml'), inputs)
    env = dict(os.environ, MQ_APPLICATION_SIGNING_DIR=str(signing), MQ_REPLICATION_CA_CERT=ca['replication']['certificate'],
               MQ_REPLICATION_CA_KEY=ca['replication']['private_key'])
    mode = 'resume' if (state/'plan.json').exists() else 'apply'
    run(['bash', str(ROOT/'bin/bulk-qm.sh'), mode, str(inventory), str(manifest), *flags], env=env)
    require(all(v == 'complete' for v in read_progress(plan).values()), 'Bulk not complete')
    current = state/'final-inventory'
    require(load(current/'hosts.yml') == plan['inventory'] and
            load(current/'group_vars/all/site.yml') == plan['final_site'], 'Final inventory drift')
    selected = {}
    for step in plan['steps']:
        name = step_name(step)
        per_qm = work/name
        private_dir(per_qm, create=True)
        selected[name] = {'batch': str(state), 'application': str(state/name/'application_config.yml'),
                          'work': str(per_qm), 'channel': cfg['web_channels'][name]}
    web = work/'web-batch.yml'
    write_exact(web, {'authorize': True, 'authorize_tls_refresh': True, 'ca_config': cfg['ca_config'],
                      'vault': cfg['vault'], 'days': cfg['days'], 'queue_managers': selected})
    # Refresh the expected roster only after all new QMs and monitoring are ready.
    roster = work/'roster.json'
    run([sys.executable, str(ROOT/'mq-observability/scripts/roster.py'), 'publish',
         '--inventory', str(current/'hosts.yml'), '--monitoring', str(state/'final-monitoring.yml'),
         '--output', str(roster), '--preserve-unchanged'])
    run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', str(current/'hosts.yml'),
         'federation/observability.yml', '-e', '@'+cfg['prometheus_config'],
         '-e', json.dumps({'mq_roster_json': str(roster), 'mq_roster_port': cfg['roster_port'],
                           'mq_federation_http_approved': True}), *flags])
    run(['bash', str(ROOT/'bin/enroll-existing-web-batch.sh'), str(current), str(web), *flags])
    print('LIFECYCLE REGISTERED: review final inventory, browser/App and failover acceptance separately')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('policy', type=Path)
    parser.add_argument('--plan', action='store_true', help='Validate and print selected QMs without remote changes')
    parser.add_argument('--ask-pass', action='store_true')
    parser.add_argument('--ask-become-pass', action='store_true')
    args = parser.parse_args()
    flags = [flag for flag, enabled in (('--ask-pass', args.ask_pass),
              ('--ask-become-pass', args.ask_become_pass)) if enabled]
    if args.plan:
        cfg, plan, _ = prepare(args.inventory, args.manifest, args.policy)
        subprocess.run([sys.executable, str(ROOT/'bin/check-existing-ca.py'), '--config',
                        cfg['ca_config']], cwd=ROOT, check=True)
        print('PLAN: ' + ', '.join(step_name(s) for s in plan['steps']))
        return
    execute(args.inventory, args.manifest, args.policy, flags)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        # Do not print a failed subprocess argv or private config.
        raise SystemExit('STOP: lifecycle stage failed (' + type(exc).__name__ + '); preserve state')

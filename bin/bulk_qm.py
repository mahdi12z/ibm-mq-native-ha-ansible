#!/usr/bin/env python3
"""Private, serial bulk orchestration of the existing isolated Native HA workflow."""
import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

import yaml

from add_qm_plan import ROOT, load, plan as single_plan, require
from check_contract import validate

PORTS = {
    'replication': 'replication_port',
    'listener': 'listener_port',
    'monitoring': 'monitoring_port',
}
LOG_FIELDS = {'log_file_pages', 'log_primary', 'log_secondary'}
MANIFEST_FIELDS = {'state_dir', 'authorize_add', 'replication_ca_sha256',
                   'monitoring_ports', 'discovery_port', 'additional_reserved_ports',
                   'port_pools', 'capacity', 'defaults', 'queue_managers'}
STAGES = {'pending', 'preparing', 'prepared', 'activating', 'isolated_ready',
          'monitoring', 'monitored', 'app_preparing', 'app_prepared', 'app_activating',
          'app_ready', 'web_securing', 'web_secured', 'web_applying', 'complete'}
FLAGS = {'--ask-pass', '--ask-become-pass'}


def private_location(value):
    require(isinstance(value, (str, Path)), 'Invalid private path')
    p = Path(value)
    require(p.is_absolute() and p.resolve() == p and p != ROOT and ROOT not in p.parents,
            'Private path must be absolute, canonical, and outside checkout')
    return p


def port_valid(value):
    return type(value) is int and 1 <= value <= 65535


def positive(value):
    return type(value) is int and value > 0


def log_mib(qm):
    return (qm['log_file_pages'] * 4096 * (qm['log_primary'] + qm['log_secondary']) + 1048575) // 1048576


def build_plan(inv, site, config):
    """Allocate all ports before any remote action; delegate every step to single-QM contract."""
    validate(inv, site)
    require(set(config) in (MANIFEST_FIELDS, MANIFEST_FIELDS | {'integrations'}),
            'Missing or unexpected bulk manifest fields')
    require(type(config['authorize_add']) is bool, 'authorize_add must be boolean')
    state = private_location(config['state_dir'])
    defaults = config['defaults']
    require(isinstance(defaults, dict) and set(defaults) == LOG_FIELDS
            and all(positive(v) for v in defaults.values()), 'Invalid shared log defaults')
    capacity = config['capacity']
    require(isinstance(capacity, dict) and set(capacity) == {
        'min_free_after_mib', 'per_qm_data_mib', 'max_queue_managers'}
        and all(positive(v) for v in capacity.values()), 'Require explicit positive capacity settings')
    existing = site['mq_queue_managers']
    existing_names = {q['name'] for q in existing}
    requested = config['queue_managers']
    require(isinstance(requested, list) and bool(requested), 'Nonempty queue_managers list required')
    require(len(existing) + len(requested) <= capacity['max_queue_managers'],
            'Batch exceeds operator-approved queue manager count')
    require(isinstance(config['monitoring_ports'], dict) and set(config['monitoring_ports']) == existing_names,
            'Explicit monitoring port for every existing QM is required')
    require(isinstance(config['additional_reserved_ports'], list), 'Reserved ports must be a list')
    reserved = [inv['all']['vars']['ansible_port'], site['mqweb_port'], site['nginx_https_port'],
                site.get('nginx_status_port', 18080), site.get('nginx_exporter_port', 9113),
                9100, config['discovery_port'], *config['additional_reserved_ports']]
    reserved += list(config['monitoring_ports'].values())
    reserved += [q[k] for q in existing for k in ('replication_port', 'listener_port')]
    require(all(port_valid(p) for p in reserved) and len(reserved) == len(set(reserved)),
            'Invalid or conflicting existing/reserved ports')
    used = set(reserved)
    pools = config['port_pools']
    require(isinstance(pools, dict) and set(pools) == set(PORTS), 'Require all three port pools')
    for pool in pools.values():
        require(isinstance(pool, list) and len(pool) == 2 and all(port_valid(p) for p in pool)
                and 1024 <= pool[0] <= pool[1], 'Invalid inclusive port pool')

    names = set(existing_names)
    values = []
    for q in requested:
        require(isinstance(q, dict) and 'name' in q and set(q) <= {'name', *LOG_FIELDS, *PORTS.values()},
                'Invalid or unexpected Queue Manager field')
        name = q['name']
        require(isinstance(name, str) and re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}', name)
                and name not in names, 'Invalid, existing or duplicate queue manager name')
        names.add(name)
        qm = dict(defaults, **q)
        require(all(positive(qm[k]) for k in LOG_FIELDS), 'Invalid QM log parameters')
        # Reserve ALL explicit assignments first, regardless of YAML list ordering or port type.
        for kind, field in PORTS.items():
            if field in qm:
                p = qm[field]
                require(port_valid(p) and pools[kind][0] <= p <= pools[kind][1] and p not in used,
                        'Explicit port outside pool or allocated already: ' + name + '/' + field)
                used.add(p)
        values.append(qm)

    # Deterministic regardless of YAML list order; preserve original base ordering.
    values.sort(key=lambda q: q['name'])
    for qm in values:
        for kind, field in PORTS.items():
            if field in qm:
                continue
            lo, hi = pools[kind]
            p = next((p for p in range(lo, hi + 1) if p not in used), None)
            require(p is not None, 'Port pool exhausted: ' + kind)
            qm[field] = p
            used.add(p)

    planned_log_mib = sum(log_mib(qm) for qm in values)
    remaining_mib = planned_log_mib + len(values) * capacity['per_qm_data_mib']
    future_site = copy.deepcopy(site)
    monitors = copy.deepcopy(config['monitoring_ports'])
    steps = []
    for qm in values:
        definition = {k: v for k, v in qm.items() if k != 'monitoring_port'}
        name = definition['name']
        root = state / name
        monitors[name] = qm['monitoring_port']
        request = {
            'queue_manager': definition,
            'state_dir': str(root / 'add'),
            'min_free_mib': remaining_mib + capacity['min_free_after_mib'],
            'monitoring_ports': copy.deepcopy(monitors),
            'discovery_port': config['discovery_port'],
            'additional_reserved_ports': copy.deepcopy(config['additional_reserved_ports']),
            'replication_ca_sha256': config['replication_ca_sha256'],
            'authorize_add': config['authorize_add'],
        }
        step_site = copy.deepcopy(future_site)
        proof = single_plan(inv, step_site, request)
        steps.append({'site': step_site, 'request': request,
                      'fingerprint': proof['fingerprint'],
                      'inventory_path': str(root / 'inventory'),
                      'request_path': str(root / 'request.yml')})
        future_site['mq_queue_managers'].append(definition)
        remaining_mib -= log_mib(qm) + capacity['per_qm_data_mib']
    validate(inv, future_site)
    final_monitor = configure_integrations(inv, steps, config)
    return {'version': 1, 'state_dir': str(state), 'inventory': copy.deepcopy(inv),
            'capacity': dict(capacity, planned_log_mib_per_node=planned_log_mib,
                             planned_data_mib_per_node=len(values) * capacity['per_qm_data_mib']),
            'steps': steps, 'final_site': future_site, 'final_monitoring_ports': monitors,
            'final_monitoring_config': final_monitor}



def integration_input(value):
    path = private_location(value)
    private_file(path)
    return load(path)


def configure_integrations(inv, steps, config):
    """Plan explicitly opted-in, independent monitoring/application/Web stages."""
    if 'integrations' not in config:
        return None
    from add_qm_enroll import enrollment
    from add_qm_app import application_plan, require_same_client_dns
    from add_qm_web import web_plan
    integrations = config['integrations']
    require(isinstance(integrations, dict) and set(integrations) <= {
        'monitoring_config', 'applications', 'web'}, 'Invalid integration fields')
    names = {step_name(step) for step in steps}
    apps = integrations.get('applications', {})
    web = integrations.get('web', {})
    require(isinstance(apps, dict) and set(apps) <= names and isinstance(web, dict)
            and set(web) <= set(apps), 'Web integration requires approved application config for same QM')
    monitoring = integration_input(integrations['monitoring_config']) if 'monitoring_config' in integrations else None
    identities = {}
    for step in steps:
        name = step_name(step)
        request = step['request']
        base = single_plan(inv, step['site'], request)
        if monitoring is not None:
            # Enrollment is a pure planner but expects an approved add. This only plans;
            # the real request and mutation gate still require explicit authorization.
            _, _, expanded = enrollment(inv, step['site'], dict(request, authorize_add=True), monitoring)
            step['monitoring_config'] = copy.deepcopy(monitoring)
            monitoring = expanded
        if name in apps:
            app = integration_input(apps[name])
            application_plan(base, app)
            require(not config['authorize_add'] or app['authorize_application'] is True,
                    'Application approval required for requested integration')
            users = {u['name'] for u in app['clients']}
            shared = (set(app.get('reuse_existing_users', []))
                      if app.get('authentication', 'mtls') == 'os_password' else set())
            for user in users:
                require(user not in identities or (identities[user] and user in shared),
                        'Application identity reused without explicit OS-password approval')
                identities[user] = user in shared
            step['application_config'] = app
        if name in web:
            cfg = integration_input(web[name])
            web_plan(base, cfg)
            app = step['application_config']
            require_same_client_dns(base, app, cfg)
            require(cfg['channel_name'] != app['channel_name'] and all(cfg[k] == app[k]
                    for k in ('server_ca_sha256','client_ca_sha256')),
                    'Web requires distinct channel and matching application CA pins')
            require(not config['authorize_add'] or cfg['authorize_web'] is True,
                    'Web approval required for requested integration')
            step['web_config'] = cfg
    return monitoring

def private_dir(path, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    private_location(path)
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and info.st_mode & 0o077 == 0,
            'Unsafe private directory: ' + path.name)


def private_file(path):
    private_location(path)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid() and info.st_mode & 0o077 == 0,
            'Unsafe private file: ' + path.name)


def present(path):
    return path.exists() or path.is_symlink()


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_exact(path, value, *, as_json=False):
    """Create immutable private inputs; if present require exactly matching data."""
    if present(path):
        private_file(path)
        current = json.loads(path.read_text()) if as_json else load(path)
        require(current == value, 'Saved private input differs: ' + path.name)
        return
    data = json.dumps(value, indent=2, sort_keys=True) if as_json else yaml.safe_dump(value, sort_keys=False)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(data + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(path.parent)


def write_progress(result, progress):
    state = Path(result['state_dir'])
    path = state / 'progress.json'
    if present(path):
        private_file(path)
    # Replace atomically to make interrupted controller updates safe to inspect/replay.
    fd, temporary = tempfile.mkstemp(prefix='.progress-', dir=state)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(progress, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        sync_directory(state)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def step_name(step):
    return step['request']['queue_manager']['name']


def read_progress(result):
    path = Path(result['state_dir']) / 'progress.json'
    private_file(path)
    progress = json.loads(path.read_text())
    names = [step_name(step) for step in result['steps']]
    require(isinstance(progress, dict) and set(progress) == set(names)
            and all(isinstance(s, str) and s in STAGES for s in progress.values()), 'Invalid progress file')
    incomplete_seen = False
    for name in names:
        stage = progress[name]
        if incomplete_seen:
            require(stage == 'pending', 'Progress is not a completed prefix with at most one in-flight QM')
        elif stage != 'complete':
            incomplete_seen = True
    return progress


def write_inventory(directory, inv, site):
    private_dir(directory, create=True)
    private_dir(directory / 'group_vars', create=True)
    private_dir(directory / 'group_vars/all', create=True)
    write_exact(directory / 'hosts.yml', inv)
    write_exact(directory / 'group_vars/all/site.yml', site)


def initialize(result, inv):
    state = Path(result['state_dir'])
    private_dir(state)
    require(inv == result['inventory'], 'Inventory differs from approved plan')
    approved = state / 'plan.json'
    journal = state / 'progress.json'
    if not present(approved):
        require(not any(state.iterdir()), 'New batch state directory must be empty')
        write_exact(approved, result, as_json=True)
        write_progress(result, {step_name(step): 'pending' for step in result['steps']})
    else:
        write_exact(approved, result, as_json=True)
        require(present(journal), 'Missing progress journal; inspect before recovery')
    read_progress(result)
    for step in result['steps']:
        qm_root = Path(step['request_path']).parent
        private_dir(qm_root, create=True)
        private_dir(Path(step['request']['state_dir']), create=True)
        write_inventory(Path(step['inventory_path']), inv, step['site'])
        write_exact(Path(step['request_path']), step['request'])
        for key in ('monitoring_config', 'application_config', 'web_config'):
            if key in step:
                write_exact(qm_root / (key + '.yml'), step[key])


def signed_ready(step):
    """Check structural readiness after the independent PKI signing gate."""
    state = Path(step['request']['state_dir'])
    directory = state / 'signed'

    if not present(directory):
        return False

    private_location(directory)
    info = directory.lstat()
    require(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o022,
        'Unsafe signed certificate directory'
    )

    csr_dir = state / 'csr'
    if not present(csr_dir):
        return False

    private_location(csr_dir)
    csr_info = csr_dir.lstat()
    require(
        stat.S_ISDIR(csr_info.st_mode)
        and csr_info.st_uid == os.getuid()
        and not csr_info.st_mode & 0o022,
        'Unsafe CSR directory'
    )

    inv = load(Path(step['inventory_path']) / 'hosts.yml')
    nodes = inv['all']['children']['mq_nodes']['hosts']

    paths = [
        directory / 'replication-ca.crt',
        directory / 'manifest.json',
        *(directory / (node + '.crt') for node in nodes),
        *(csr_dir / (node + '.csr') for node in nodes),
    ]

    for path in paths:
        if not present(path):
            return False

        info = path.lstat()
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and not info.st_mode & 0o022,
            'Unsafe signed certificate, manifest or CSR file'
        )

    return True


def application_signed_ready(step):
    state = Path(step['request']['state_dir']) / 'application' / 'signed'
    if not present(state):
        return False
    private_dir(state)
    inv = load(Path(step['inventory_path']) / 'hosts.yml')
    nodes = inv['all']['children']['mq_nodes']['hosts']
    app = step['application_config']
    clients = app['clients'] if app.get('authentication', 'mtls') == 'mtls' else []
    names = ['server-ca.crt', 'client-ca.crt', *(f'server-{n}.crt' for n in nodes),
             *(f"client-{u['name']}.crt" for u in clients)]
    for name in names:
        path = state / name
        if not present(path):
            return False
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022,
                'Unsafe application certificate file')
    return True


def run_phase(step, action, flags):
    # Reuse the supported single-QM entrypoints and their own target readback/PKI gates.
    require(set(flags) <= FLAGS, 'Unsafe CLI flags')
    common = [step['inventory_path'], step['request_path']]
    root = Path(step['request_path']).parent
    if action in {'health', 'app_health'}:
        argv = ['bash', str(ROOT / 'bin/add-qm-acceptance.sh'), 'health', *common]
        if action == 'app_health':
            argv += ['--application-config', str(root / 'application_config.yml')]
    elif action == 'sign':
        ca_cert = os.environ.get('MQ_REPLICATION_CA_CERT')
        ca_key = os.environ.get('MQ_REPLICATION_CA_KEY')

        require(bool(ca_cert) == bool(ca_key),
                'Both replication CA paths must be supplied together')

        signed_dir = Path(step['request']['state_dir']) / 'signed'
        signing_pending = (
            not ca_cert
            and not signed_dir.exists()
            and not signed_dir.is_symlink()
        )

        argv = [
            sys.executable, str(ROOT / 'bin/add_qm_sign_gate.py'),
            '--inventory', step['inventory_path'],
            '--request', step['request_path']
        ]

        if ca_cert and ca_key:
            argv += ['--ca-cert', ca_cert, '--ca-key', ca_key]
    elif action in {'prepare', 'activate'}:
        argv = ['bash', str(ROOT / 'bin/add-qm.sh'), action, *common]
    elif action == 'monitor':
        argv = ['bash', str(ROOT / 'bin/add-qm-enroll.sh'), *common, str(root / 'monitoring_config.yml')]
    elif action == 'monitor_verify':
        # Enrollment's expanded state is immutable; re-evaluate its expected data before
        # invoking the existing read-only monitoring verification playbook.
        from add_qm_enroll import enrollment
        inv = load(Path(step['inventory_path']) / 'hosts.yml')
        _, expected_site, expected_cfg = enrollment(inv, step['site'], step['request'], step['monitoring_config'])
        output = Path(step['request']['state_dir']) / 'enrollment'
        private_dir(output)
        for path, expected in ((output / 'inventory/hosts.yml', inv),
                               (output / 'inventory/group_vars/all/site.yml', expected_site),
                               (output / 'monitoring.yml', expected_cfg)):
            private_file(path)
            require(load(path) == expected, 'Monitoring enrollment input drift')
        argv = [str(Path(sys.executable).with_name('ansible-playbook')),'--forks','5','-i', str(output / 'inventory/hosts.yml'),
                str(ROOT / 'monitoring/verify.yml'), '-e', '@' + str(output / 'monitoring.yml')]
    elif action in {'app_prepare','app_activate'}:
        argv = ['bash', str(ROOT / 'bin/add-qm-app.sh'), action.split('_')[1], *common,
                str(root / 'application_config.yml')]
    elif action in {'web_secure','web_apply','web_verify'}:
        argv = ['bash', str(ROOT / 'bin/add-qm-web.sh'), action.split('_')[1], *common,
                step.get('late_web_config_path', str(root / 'web_config.yml'))]
        if action == 'web_secure':
            require(step['web_config'].get('authorize_security_refresh') is True,
                    'Explicit Web TLS refresh authorization required')
            argv += ['--authorize-tls-refresh']
    else:
        raise ValueError('Unsafe phase')
    if action != 'sign':
        argv += flags
    # The operation lock is held by the bulk shell wrapper across the entire batch.
    # Its verified inherited descriptor is also used by the nested wrappers.
    require_operation_lock(Path(step['inventory_path']))

    if action == 'sign' and signing_pending:
        print(
            'WAITING_FOR_PKI: CA not supplied; '
            'sign public CSRs before resume.',
            flush=True
        )
        return

    subprocess.run(argv, cwd=ROOT, check=True, pass_fds=(8,))


def sign_application_if_configured(step, flags):
    """Optional external signing inputs; never mutate the immutable batch plan."""
    directory = os.environ.get('MQ_APPLICATION_SIGNING_DIR')
    if not directory:
        return
    directory = private_location(directory)
    private_dir(directory)
    path = directory / (step_name(step) + '.yml')
    if not present(path):
        return
    private_file(path)
    cfg = load(path)
    fields = ('server-cert', 'server-key', 'client-cert')
    if step['application_config'].get('authentication', 'mtls') != 'os_password':
        fields += ('client-key', 'client-csrs')
    require(isinstance(cfg, dict) and set(cfg) == set(fields) | {'days', 'authorize_signing'},
            'Invalid application signing inputs')
    require(cfg['authorize_signing'] is True and type(cfg['days']) is int and 31 <= cfg['days'] <= 3650,
            'Explicit signing approval and valid days required')
    require(step['request']['authorize_add'] is True and step['application_config']['authorize_application'] is True,
            'Application and add approval required')
    argv = [sys.executable, str(ROOT / 'bin/sign_add_qm_application.py'),
            '--inventory', step['inventory_path'], '--add', step['request_path'],
            '--application', str(Path(step['request_path']).parent / 'application_config.yml')]
    for field in fields:
        value = private_location(cfg[field])
        if field == 'client-csrs':
            private_dir(value)
        else:
            private_file(value)
        argv += ['--' + field, str(value)]
    argv += ['--days', str(cfg['days'])]
    require_operation_lock(Path(step['inventory_path']))
    subprocess.run(argv, cwd=ROOT, check=True, pass_fds=(8,))


def advance(result, flags, *, validate_only):
    progress = read_progress(result)
    steps = result['steps']
    if validate_only:
        require(all(stage == 'complete' for stage in progress.values()), 'Batch is not fully complete')
    # Revalidate completed entries before skipping: remote ownership markers and all prior
    # group roles are re-read by the existing isolated health checker, not by the journal.
    for step in steps:
        if progress[step_name(step)] != 'complete':
            break
        run_phase(step, 'app_health' if 'application_config' in step else 'health', flags)
        if 'monitoring_config' in step:
            run_phase(step, 'monitor_verify', flags)
        if 'web_config' in step:
            run_phase(step, 'web_verify', flags)
    if not validate_only:
        for step in steps:
            name = step_name(step)
            if progress[name] == 'complete':
                continue
            # Re-read live state if resuming between mutation stages, especially before
            # completing a batch entry or performing optional integrations.
            if progress[name] in {'isolated_ready','monitoring','monitored','app_preparing','app_prepared'}:
                run_phase(step, 'health', flags)
            elif progress[name] in {'app_ready','web_securing','web_secured','web_applying'}:
                run_phase(step, 'app_health' if 'application_config' in step else 'health', flags)
            if progress[name] in {'pending', 'preparing'}:
                progress[name] = 'preparing'
                write_progress(result, progress)
                run_phase(step, 'prepare', flags)
                progress[name] = 'prepared'
                write_progress(result, progress)
            if progress[name] in {'prepared','activating'}:
                run_phase(step, 'sign', flags)
                if not signed_ready(step):
                    print(f'WAITING_FOR_PKI: {name}; sign the public replication CSRs before resume.', flush=True)
                    return 3
                # If activation was interrupted, preserve state and replay its verified checkpoint path.
                progress[name] = 'activating'
                write_progress(result, progress)
                run_phase(step, 'activate', flags)
                run_phase(step, 'health', flags)
                progress[name] = 'isolated_ready'
                write_progress(result, progress)
            if progress[name] in {'isolated_ready', 'monitoring'}:
                if 'monitoring_config' in step:
                    progress[name] = 'monitoring'
                    write_progress(result, progress)
                    run_phase(step, 'monitor', flags)
                progress[name] = 'monitored'
                write_progress(result, progress)
            if progress[name] in {'monitored', 'app_preparing'}:
                if 'application_config' in step:
                    progress[name] = 'app_preparing'
                    write_progress(result, progress)
                    run_phase(step, 'app_prepare', flags)
                    progress[name] = 'app_prepared'
                else:
                    progress[name] = 'app_ready'
                write_progress(result, progress)
            if progress[name] in {'app_prepared', 'app_activating'}:
                sign_application_if_configured(step, flags)
                if not application_signed_ready(step):
                    print(f'WAITING_FOR_PKI: {name}; sign application certificates before resume.', flush=True)
                    return 3
                progress[name] = 'app_activating'
                write_progress(result, progress)
                run_phase(step, 'app_activate', flags)
                run_phase(step, 'app_health', flags)
                progress[name] = 'app_ready'
                write_progress(result, progress)
            if progress[name] == 'web_securing':
                require(step.get('web_config', {}).get('authorize_security_refresh') is True,
                        'Web security checkpoint lacks approval')
            if progress[name] in {'app_ready','web_securing'} and 'web_config' in step:
                if step['web_config'].get('authorize_security_refresh') is True:
                    progress[name] = 'web_securing'
                    write_progress(result, progress)
                    run_phase(step, 'web_secure', flags)
                    progress[name] = 'web_secured'
                    write_progress(result, progress)
            if progress[name] in {'app_ready','web_secured','web_applying'}:
                if 'web_config' in step:
                    progress[name] = 'web_applying'
                    write_progress(result, progress)
                    run_phase(step, 'web_apply', flags)
                    run_phase(step, 'web_verify', flags)
                progress[name] = 'complete'
                write_progress(result, progress)
    # Publish only private candidate inventory; its promotion remains a separate change.
    state = Path(result['state_dir'])
    write_inventory(state / 'final-inventory', result['inventory'], result['final_site'])
    write_exact(state / 'final-monitoring-ports.yml', {'monitoring_ports': result['final_monitoring_ports']})
    if result['final_monitoring_config'] is not None:
        write_exact(state / 'final-monitoring.yml', result['final_monitoring_config'])
    print('BATCH_WORKFLOWS_COMPLETE: review final-inventory and approved enrollment evidence before promotion.', flush=True)
    return 0



def check_late_web_certificates(step, inv, cfg):
    """Verify controller-owned signed application certificates and original approval."""
    from add_qm_app import application_plan, validate_signed, verify_schema, require_same_client_dns
    base = single_plan(inv, step['site'], step['request'])
    app = application_plan(base, step['application_config'])
    require_same_client_dns(base, app['config'], cfg)
    app_state = Path(app['state_dir'])
    private_file(app_state / 'app-plan.json')
    require(json.loads((app_state / 'app-plan.json').read_text()) == app,
            'Preserved application plan does not match approved batch')
    validate_signed(app)
    verify_schema(app, write=False)
    expected = {node: pins['qm-application'] for node, pins in app['pins'].items()}
    require(cfg['node_server_sha256'] == expected, 'Web server pins do not match signed application leaves')
    vault = private_location(cfg['vault_file'])
    private_file(vault)
    with vault.open('rb') as stream:
        require(stream.readline().startswith(b'$ANSIBLE_VAULT;'), 'Use the original encrypted Vault')


def web_enroll(result, directory, flags):
    """Enroll only explicitly selected, completed application QMs using actual late PKI pins."""
    from add_qm_web import web_plan
    state = Path(result['state_dir'])
    private_dir(state)
    require(present(state / 'plan.json'), 'Missing immutable batch plan')
    write_exact(state / 'plan.json', result, as_json=True)
    require(all(stage == 'complete' for stage in read_progress(result).values()),
            'Finish and validate the approved bulk workflows before late Web enrollment')
    private_dir(directory)
    by_name = {step_name(step): step for step in result['steps']}
    inputs = sorted(directory.iterdir())
    require(bool(inputs), 'Select at least one approved per-QM Web manifest')
    selected = []
    for path in inputs:
        private_file(path)
        require(path.suffix == '.yml' and path.stem in by_name and path.name == path.stem + '.yml',
                'Unexpected Web manifest filename; use <QM>.yml for approved batch entries')
        step = copy.deepcopy(by_name[path.stem])
        require('application_config' in step and step['application_config']['authorize_application'] is True,
                'Selected QM must have completed its approved application workflow')
        cfg = load(path)
        base = single_plan(result['inventory'], step['site'], step['request'])
        web_plan(base, cfg)
        require(cfg['authorize_web'] is True and step['request']['authorize_add'] is True,
                'Explicit add and Web approvals required')
        app = step['application_config']
        require(cfg['channel_name'] != app['channel_name'] and all(cfg[k] == app[k]
                for k in ('server_ca_sha256','client_ca_sha256')),
                'Web requires distinct channel and matching application CA pins')
        require('web_config' not in step or cfg == step['web_config'],
                'Web config differs from originally enrolled definition')
        check_late_web_certificates(step, result['inventory'], cfg)
        selected.append((step, cfg))
    # Freeze separate per-QM late inputs; never modify the approved core plan or journal.
    output = state / 'web-enrollment-inputs'
    private_dir(output, create=True)
    for step, cfg in selected:
        target = output / (step_name(step) + '.yml')
        write_exact(target, cfg)
        step['late_web_config_path'] = str(target)
    # Inspect all selected application groups before mutating any remote definitions.
    for step, _ in selected:
        run_phase(step, 'app_health', flags)
    # The single-QM wrapper rejects conflicting registrations and leaves matching ones unchanged.
    for step, _ in selected:
        run_phase(step, 'web_apply', flags)
        run_phase(step, 'web_verify', flags)
    print('BATCH_WEB_REGISTRATION_READBACK_COMPLETE: browser connectivity requires separate acceptance.', flush=True)
    return 0

def require_operation_lock(inventory):
    from operation_lock import lock_path
    expected = lock_path(inventory).stat()
    inherited = os.fstat(8)
    require((inherited.st_dev, inherited.st_ino) == (expected.st_dev, expected.st_ino),
            'Expected the locked descriptor from the cluster operation wrapper')
    fcntl.flock(8, fcntl.LOCK_EX | fcntl.LOCK_NB)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['plan', 'apply', 'resume', 'validate', 'web-enroll'])
    parser.add_argument('inventory', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('web_manifests', type=Path, nargs='?')
    parser.add_argument('--ask-pass', action='store_true')
    parser.add_argument('--ask-become-pass', action='store_true')
    args = parser.parse_args()
    require((args.web_manifests is not None) == (args.mode == 'web-enroll'),
            'web-enroll requires a separate private per-QM manifest directory')
    flags = [flag for flag in FLAGS if getattr(args, flag[2:].replace('-', '_'))]
    inv = load(args.inventory / 'hosts.yml')
    site = load(args.inventory / 'group_vars/all/site.yml')
    manifest = load(args.manifest)
    result = build_plan(inv, site, manifest)
    if args.mode == 'plan':
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    private_location(args.inventory)
    private_file(args.manifest)
    require(manifest['authorize_add'] is True, 'Explicit add authorization required')
    # Refuse to execute when invoked directly without the outer operation-lock wrapper.
    require_operation_lock(args.inventory)
    if args.mode in {'validate','web-enroll'}:
        require(present(Path(result['state_dir']) / 'plan.json'), 'No existing approved batch to validate')
    initialize(result, inv)
    if args.mode == 'web-enroll':
        return web_enroll(result, args.web_manifests, sorted(flags))
    return advance(result, sorted(flags), validate_only=args.mode == 'validate')


if __name__ == '__main__':
    os.umask(0o077)
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        # Child wrappers show their own controlled diagnostics; do not dump host config or commands.
        sys.exit('STOP: ' + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__) + '; preserve state for review')


#!/usr/bin/env python3
"""Read-only, operator-measured Native HA resource envelope (not a load test)."""
import argparse
import copy
import json
import os
from pathlib import Path
import socket
import sys
import time

# sample mode runs with only the target's standard library.
MIB = 1024 * 1024
POLICY_KEYS = {
    'active_cpu_millicores', 'active_ram_mib', 'active_fds', 'active_threads',
    'data_mib_per_new_qm', 'inode_reserve_per_new_qm', 'host_cpu_reserve_millicores',
    'host_ram_reserve_mib', 'host_fd_reserve', 'host_threads_reserve',
    'disk_reserve_mib', 'max_age_seconds',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def positive_int(value):
    return type(value) is int and value > 0


def nonnegative_int(value):
    return type(value) is int and value >= 0


def sample_disk(path):
    stat = path.stat()
    info = os.statvfs(path)
    return dict(device=stat.st_dev, free_mib=info.f_bavail * info.f_frsize // MIB,
                free_inodes=info.f_favail)


def sample(root):
    root = Path(root)
    mem = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        fields = line.split()
        if fields[0] in ('MemTotal:', 'MemAvailable:'):
            mem[fields[0]] = int(fields[1]) // 1024
    allocated, _, maximum = map(int, Path('/proc/sys/fs/file-nr').read_text().split())
    return dict(
        hostname=socket.gethostname().split('.')[0], captured_at=int(time.time()),
        cpu_millicores=len(os.sched_getaffinity(0))*1000,
        ram_total_mib=mem['MemTotal:'], ram_available_mib=mem['MemAvailable:'],
        file_max=maximum, file_allocated=allocated,
        threads_max=int(Path('/proc/sys/kernel/threads-max').read_text()),
        threads_allocated=int(Path('/proc/loadavg').read_text().split()[3].split('/')[1]),
        data=sample_disk(root), log=sample_disk(root / 'log'))


def validate_sample(name, value, now, max_age):
    fields = {'hostname', 'captured_at', 'cpu_millicores', 'ram_total_mib',
              'ram_available_mib', 'file_max', 'file_allocated', 'threads_max',
              'threads_allocated', 'data', 'log'}
    require(isinstance(value, dict) and set(value) == fields and value['hostname'] == name,
            'Invalid sample or hostname mismatch: '+name)
    require(all(nonnegative_int(value[k]) for k in fields-{'hostname','data','log'}),
            'Invalid sample number: '+name)
    require(all(positive_int(value[k]) for k in ('cpu_millicores','ram_total_mib','file_max','threads_max')),
            'Zero host capacity: '+name)
    require(0 <= now-value['captured_at'] <= max_age, 'Stale or future sample: '+name)
    for free, total in (('ram_available_mib','ram_total_mib'),
                        ('file_allocated','file_max'),('threads_allocated','threads_max')):
        require(value[free] <= value[total], 'Impossible sample: '+name)
    for disk in ('data','log'):
        v = value[disk]
        require(isinstance(v,dict) and set(v)=={'device','free_mib','free_inodes'} and
                all(nonnegative_int(x) for x in v.values()), 'Invalid filesystem sample: '+name)


def evaluate(inv, site, new, policy, samples, *, now=None):
    """Use a conservative all-active envelope on every node, and incremental free space."""
    from check_contract import validate
    validate(inv, site)
    require(isinstance(new, list), 'New QM definitions must be a list')
    require(all(isinstance(q,dict) and set(q)=={'name','replication_port','listener_port',
            'log_file_pages','log_primary','log_secondary'} for q in new), 'Invalid QM definition')
    future = copy.deepcopy(site)
    future['mq_queue_managers'].extend(new)
    validate(inv, future)
    require(isinstance(policy, dict) and set(policy)==POLICY_KEYS
            and all(positive_int(v) for v in policy.values()),
            'Supply all positive integer operator-measured policy values')
    nodes = set(inv['all']['children']['mq_nodes']['hosts'])
    require(isinstance(samples, dict) and set(samples)==nodes, 'Need samples from exactly all three inventory nodes')
    n = len(future['mq_queue_managers'])
    new_n = len(new)
    now = int(time.time()) if now is None else now
    total_log = sum((q['log_file_pages']*4096*(q['log_primary']+q['log_secondary'])+MIB-1)//MIB
                    for q in new)
    total_data = new_n*policy['data_mib_per_new_qm']
    worst = dict(cpu_millicores=n*policy['active_cpu_millicores']+policy['host_cpu_reserve_millicores'],
                 ram_mib=n*policy['active_ram_mib']+policy['host_ram_reserve_mib'],
                 file_handles=n*policy['active_fds']+policy['host_fd_reserve'],
                 threads=n*policy['active_threads']+policy['host_threads_reserve'])
    # Unlike total active-case checks, these also enforce a conservative *current* headroom
    # estimate for adding instances without relying on currently inactive memory being reclaimed.
    incremental = dict(ram_mib=new_n*policy['active_ram_mib']+policy['host_ram_reserve_mib'],
                       file_handles=new_n*policy['active_fds']+policy['host_fd_reserve'],
                       threads=new_n*policy['active_threads']+policy['host_threads_reserve'])
    inode_need = new_n*policy['inode_reserve_per_new_qm']
    disk_reserve = policy['disk_reserve_mib']
    reports = {}
    for name in sorted(nodes):
        s = samples[name]
        validate_sample(name,s,now,policy['max_age_seconds'])
        failures = []
        checks = [
            ('cpu_envelope', s['cpu_millicores'], worst['cpu_millicores']),
            ('ram_envelope', s['ram_total_mib'], worst['ram_mib']),
            ('ram_headroom', s['ram_available_mib'], incremental['ram_mib']),
            ('file_envelope', s['file_max'], worst['file_handles']),
            ('file_headroom', s['file_max']-s['file_allocated'], incremental['file_handles']),
            ('thread_envelope', s['threads_max'], worst['threads']),
            ('thread_headroom', s['threads_max']-s['threads_allocated'], incremental['threads']),
        ]
        data, log = s['data'], s['log']
        if data['device'] == log['device']:
            checks += [('shared_disk', min(data['free_mib'],log['free_mib']), total_log+total_data+disk_reserve),
                       ('shared_inodes', min(data['free_inodes'],log['free_inodes']), inode_need)]
        else:
            checks += [('data_disk',data['free_mib'],total_data+disk_reserve),
                       ('log_disk',log['free_mib'],total_log+disk_reserve),
                       ('data_inodes',data['free_inodes'],inode_need),
                       ('log_inodes',log['free_inodes'],inode_need)]
        observations = {}
        for label, amount, minimum in checks:
            observations[label] = {'observed':amount,'required':minimum,'pass':amount>=minimum}
            if amount < minimum:
                failures.append(label)
        reports[name] = {'failed_checks': failures, 'checks': observations}
    failed = [name for name,report in reports.items() if report['failed_checks']]
    return {'pass': not failed, 'queue_managers':n, 'instances':n*3,
            'new_queue_managers':new_n, 'worst_node_required':worst,
            'incremental_headroom_required':incremental, 'new_log_mib_per_node':total_log,
            'new_data_mib_per_node':total_data,'failed_nodes':failed,'nodes':reports,
            'runtime_qualified':False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode',required=True)
    s = sub.add_parser('sample',help='collect read-only local Linux resource counters')
    s.add_argument('--data-root', default='/var/mqm')
    c = sub.add_parser('check',help='evaluate three fresh private sample files')
    c.add_argument('inventory',type=Path)
    c.add_argument('new_qms',type=Path,help='JSON list of complete QM definitions or bulk plan JSON')
    c.add_argument('policy',type=Path)
    c.add_argument('samples',type=Path,help='directory containing <inventory-alias>.json for every MQ node')
    a = parser.parse_args()
    if a.mode == 'sample':
        print(json.dumps(sample(a.data_root),sort_keys=True))
        return 0
    from add_qm_plan import load
    inv = load(a.inventory/'hosts.yml')
    site = load(a.inventory/'group_vars/all/site.yml')
    new = json.loads(a.new_qms.read_text())
    if isinstance(new, dict):
        new = [step['request']['queue_manager'] for step in new['steps']]
    policy = load(a.policy)
    samples = {alias:json.loads((a.samples/(alias+'.json')).read_text())
               for alias in inv['all']['children']['mq_nodes']['hosts']}
    report = evaluate(inv,site,new,policy,samples)
    print(json.dumps(report,indent=2,sort_keys=True))
    return 0 if report['pass'] else 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit('STOP: capacity input or evidence invalid: '+str(exc))

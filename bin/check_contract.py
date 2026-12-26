#!/usr/bin/env python3
import argparse
import ipaddress
import re
import sys
from pathlib import Path
import yaml
from remote_identity import configured

ROOT = Path(__file__).resolve().parents[1]

def require(condition, message):
    if not condition:
        raise ValueError(message)

def fqdn(value):
    return (isinstance(value, str) and len(value) <= 253 and
            '.' in value and not value.endswith('.') and
            re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+', value) is not None
            and not value.rsplit('.', 1)[1].isdigit())

def dns_hostname(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 253 or value.endswith('.'):
        return False
    return all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label, re.I) for label in value.split('.'))

def validate(inventory, site):
    allowed_site={'nginx_domain_only','nginx_verify_backend_tls','mq_replication_tls_required','mq_application_mtls_required','mq_first_start_requires_tls','mq_independent_private_keys','site_offline_required','nginx_allow_ip_frontend','site_deployment_ready','mq_storage_mode','mq_client_route','mqweb_backend_tls_name','nginx_public_fqdn','mqweb_port','nginx_https_port','mq_queue_managers','mq_install_path','mq_data_root','mq_installation','mq_license_profile','mq_version','mq_nofile','nginx_status_bind_address','nginx_status_port','nginx_status_path','nginx_status_allowed_cidrs','nginx_exporter_bind_address','nginx_exporter_port','remote_admin_identities'}
    require(set(site)<=allowed_site,'Unexpected site variable; do not override safety gates')
    a = inventory['all']; groups = a['children']
    require(set(inventory) == {'all'} and set(a) == {'vars','children'}, 'Unexpected inventory root')
    require(set(groups) == {'mq_nodes','nginx_nodes'}, 'Only two target groups are allowed')
    for g in groups.values():
        require(set(g) == {'hosts'}, 'Unexpected nested group')
    mq = groups['mq_nodes']['hosts']; proxy = groups['nginx_nodes']['hosts']
    require(len(mq) == 3 and len(proxy) == 1 and not set(mq) & set(proxy), 'Expected three MQ hosts and one distinct proxy')
    require(set(a['vars']) == {'ansible_user','ansible_port'}, 'Unexpected global connection variables')
    require(isinstance(a['vars']['ansible_user'],str) and re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',a['vars']['ansible_user']), 'SSH user missing or invalid')
    require(type(a['vars']['ansible_port']) is int and 1 <= a['vars']['ansible_port'] <= 65535, 'Invalid SSH port')
    configured(mq, site, occupied=[a['vars']['ansible_user']])
    require(len({x.lower() for x in mq | proxy}) == 4, 'Aliases must be case-insensitively distinct')
    addresses=[]; repl=[]; client=[]
    for name, host in (mq | proxy).items():
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,62}',name) is not None and name.lower() not in ('localhost','controller'), 'Invalid host alias')
        required={'ansible_host','replication_address'} if name in mq else {'ansible_host'}
        allowed=required | ({'mq_client_connection_host'} if name in mq else set())
        require(required <= set(host) <= allowed, 'Unexpected host variables')
        ip=ipaddress.IPv4Address(host['ansible_host']); require(not (ip.is_loopback or ip.is_unspecified or ip.is_multicast), 'Invalid target IP'); addresses.append(ip)
        if name in mq:
            r=host['replication_address']; require(dns_hostname(r) and not re.fullmatch(r'(?:[0-9]{1,3}\.){3}[0-9]{1,3}', r), 'ReplicationAddress must be a DNS hostname, not an IP literal'); repl.append(r.lower())
            if 'mq_client_connection_host' in host:
                h=host['mq_client_connection_host']; require(fqdn(h), 'Client endpoint must be a DNS FQDN'); client.append(h)
    require(len(set(addresses)) == 4 and len(set(repl)) == 3, 'Duplicate or conflicting addresses')
    require(len(client) in (0,3) and len(set(client)) == len(client), 'Configure unique client DNS for all three MQ nodes or retain legacy IP mode')
    for key in ('nginx_domain_only','nginx_verify_backend_tls','mq_replication_tls_required','mq_application_mtls_required','mq_first_start_requires_tls','mq_independent_private_keys','site_offline_required'):
        require(site[key] is True, f'{key} must remain true')
    for key in ('nginx_allow_ip_frontend','site_deployment_ready'):
        require(site[key] is False, f'{key} must remain false (legacy safety contract)')
    require(site['mq_storage_mode']=='independent_local' and site['mq_client_route']=='direct_ccdt','Invalid architecture')
    require(fqdn(site['mqweb_backend_tls_name']), 'Invalid backend TLS identity')
    name=site['nginx_public_fqdn']
    if name is not None:
        require(fqdn(name) and name != site['mqweb_backend_tls_name'], 'Frontend must be a distinct FQDN, not an IP')
    used=[site['mqweb_port'],site['nginx_https_port'],a['vars']['ansible_port']]; names=set()
    require(bool(site['mq_queue_managers']), 'At least one queue manager required')
    for qm in site['mq_queue_managers']:
        require(re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}',qm['name']) is not None and qm['name'] not in names,'Invalid or duplicate QM name'); names.add(qm['name'])
        used += [qm['replication_port'],qm['listener_port']]
        require(all(type(qm[k]) is int and qm[k]>=1024 for k in ('replication_port','listener_port')), 'MQ ports must be >=1024')
        require(all(type(qm[k]) is int and qm[k]>0 for k in ('log_file_pages','log_primary','log_secondary')), 'Invalid log parameters')
    require(all(type(p) is int and 1<=p<=65535 for p in used) and len(used)==len(set(used)), 'Invalid or duplicate ports (conservative global allocation)')
    mq_install_path = site.get('mq_install_path')
    mq_data_root = site.get('mq_data_root')
    for key, value in (('mq_install_path', mq_install_path), ('mq_data_root', mq_data_root)):
        require(isinstance(value, str) and re.fullmatch(r'/[A-Za-z0-9_./+~-]+', value) is not None
                and value != '/' and all(part not in ('', '.', '..') for part in value.split('/')[1:]),
                'Expected a canonical absolute non-root path for ' + key)
    install_parts = mq_install_path.split('/')[1:]
    data_parts = mq_data_root.split('/')[1:]
    require(install_parts[:len(data_parts)] != data_parts and data_parts[:len(install_parts)] != install_parts,
            'MQ installation and data roots must be distinct and non-overlapping')
    installation = site.get('mq_installation')
    require(isinstance(installation, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', installation) is not None
            and installation not in ('.', '..'), 'Invalid registered MQ installation name')
    require(type(site.get('mq_nofile',10240)) is int and site.get('mq_nofile',10240)>=10240,'mq_nofile must be integer >=10240')
    require(site['nginx_https_port']!=80, 'NGINX HTTPS must not use HTTP port 80')
    status_port=site.get('nginx_status_port',18080)
    exporter_port=site.get('nginx_exporter_port',9113)
    for key,value in (('nginx_status_port',status_port),('nginx_exporter_port',exporter_port)):
        require(type(value) is int and 1024 <= value <= 65535, 'Invalid NGINX monitoring port: '+key)
        used.append(value)
    require(len(used)==len(set(used)), 'Monitoring ports collide with another configured port')
    for key,value in (('nginx_status_bind_address',site.get('nginx_status_bind_address','0.0.0.0')),('nginx_exporter_bind_address',site.get('nginx_exporter_bind_address','0.0.0.0'))):
        require(value in ('127.0.0.1','0.0.0.0'), 'Unsupported NGINX monitoring bind address: '+key)
    status_path=site.get('nginx_status_path','/stub_status')
    require(isinstance(status_path,str) and re.fullmatch(r'/[A-Za-z0-9/_-]+',status_path), 'Invalid NGINX status path')
    status_cidrs=site.get('nginx_status_allowed_cidrs',['127.0.0.1/32','::1/128'])
    require(isinstance(status_cidrs,list) and all(isinstance(x,str) for x in status_cidrs), 'Invalid NGINX status allowlist')
    try:
        status_networks=[ipaddress.ip_network(x,strict=False) for x in status_cidrs]
    except ValueError as exc:
        raise ValueError('Invalid NGINX status CIDR') from exc
    require(any(ipaddress.ip_address('127.0.0.1') in network for network in status_networks), 'NGINX exporter must be allowed to read stub_status over loopback')
    return name

if __name__ == '__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('inventory',type=Path); args=parser.parse_args()
    try:
        inventory=yaml.safe_load((args.inventory/'hosts.yml').read_text())
        site=yaml.safe_load((args.inventory/'group_vars/all/site.yml').read_text())
        name=validate(inventory,site)
    except (ValueError, KeyError, TypeError, yaml.YAMLError) as e:
        sys.exit(f'STOP: {e}')
    print('TOPOLOGY / SECURITY CONTRACT: PASS')
    print('NGINX FRONTEND:', name or 'PENDING (FQDN not supplied)')
    print('Read-only contract check; not deployment approval')

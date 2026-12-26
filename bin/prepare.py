#!/usr/bin/env python3
import argparse, json, os, re, hashlib, subprocess, runpy, ipaddress
from pathlib import Path
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization as s
from cryptography.hazmat.primitives.asymmetric import rsa
from pki import pem, name, write
from check_contract import validate
from remote_identity import RESERVED, configured, resolve
from csr_policy import check_csr, check_issued

def require(ok,msg):
    if not ok: raise ValueError(msg)
def readyaml(p): return yaml.safe_load(Path(p).read_text())
def plan(inv,site,security):
    domain=validate(inv,site); require(domain,'Frontend FQDN required')
    require(security['firewall_mode']=='unmanaged' and all(security[k]==[] for k in ('management_cidrs','application_cidrs','ssh_cidrs')),'Firewall must be unmanaged')
    nodes=inv['all']['children']['mq_nodes']['hosts']; nginx=inv['all']['children']['nginx_nodes']['hosts']; e={}
    identities = configured(nodes, site, occupied=[inv['all']['vars']['ansible_user']])
    reserved = RESERVED | set(identities.values()) | {inv['all']['vars']['ansible_user']}
    def add(id,host,cn,dns,ips,eku,trust,repo):
        require(len(cn)<=64 and len(trust)<=57,'Certificate name too long'); e[id]=dict(host=host,cn=cn,dns=dns,ips=ips,eku=eku,trust_domain=trust,repository=repo)
    add('frontend',next(iter(nginx)),domain,[domain],[],['serverAuth'],'web-frontend','PEM')
    for node,v in nodes.items():
        svc=identities[node]
        add('web-'+node,node,node,[node.lower(),site['mqweb_backend_tls_name']],[v['ansible_host']],['serverAuth'],'web-backend','JKS')
        for q in site['mq_queue_managers']:
            n=q['name']; require(re.fullmatch('[A-Z][A-Z0-9_]{0,47}',n),'Unsupported QM name')
            add(f'repl-{n}-{node}',node,f'{n}-rep-{node}',[v['replication_address']],[],['serverAuth','clientAuth'],f'replication-{n}','CMS/KDB')
            add(f'app-{n}-{node}',node,f'{n}-app-{node}',sorted(set([node.lower()] + ([v['mq_client_connection_host']] if 'mq_client_connection_host' in v else []))),[v['ansible_host']],['serverAuth'],f'application-server-{n}','CMS/KDB')
            add(f'remote-{n}-{node}',node,svc,[],[],['clientAuth'],f'remote-admin-{n}','JKS')
    names=set(q['name'] for q in site['mq_queue_managers']); used=set()
    for a in security['client_identities']:
        u=a['name']; q=a['queue_manager']; require(re.fullmatch('[a-z][a-z0-9_-]{0,11}',u) and u not in reserved and q in names and a['certificate_dn']=='CN='+u and u not in used,'Expected distinct client and exact CN=name'); used.add(u)
        add(f'client-{q}-{u}','controller',u,[],[],['clientAuth'],f'application-client-{q}','PEM')
    require(all(any(a['queue_manager']==q for a in security['client_identities']) for q in names),'Each QM needs approved client identity')
    web=set()
    for a in security['web_accounts']:
        u=a['name']; require(re.fullmatch('[a-z][a-z0-9_-]{0,11}',u) and u not in reserved and u not in web|used and a['role'] in ('MQWebAdmin','MQWebAdminRO','MQWebUser'),'Invalid Web identity'); web.add(u)
    require(any(a['role']=='MQWebAdmin' for a in security['web_accounts']),'Web admin required')
    return {'frontend':domain,'endpoints':e}
def resolve_plan_identities(p):
    identities = {}
    for endpoint in p['endpoints'].values():
        if endpoint['trust_domain'].startswith('remote-admin-'):
            node, cn = endpoint['host'], endpoint['cn']
            require(node not in identities or identities[node] == cn,
                    'Remote identity differs across queue managers')
            identities[node] = cn
    return resolve(identities, identities)

def validate_debs(d):
    d=Path(d); require(d.is_dir() and not d.is_symlink(),'Missing approved DEB directory'); entries={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        digest,filename=line.split(maxsplit=1); filename=filename.removeprefix('*').removeprefix('./'); require(re.fullmatch('[a-f0-9]{64}',digest) and re.fullmatch('[A-Za-z0-9_.+~%-]+\\.deb',filename) and filename not in entries,'Invalid manifest'); entries[filename]=digest
    require(entries and set(entries)=={p.name for p in d.iterdir() if p.name!='SHA256SUMS'},'Manifest must cover every DEB and nothing else')
    for filename,digest in entries.items():
        f=d/filename; require(f.is_file() and not f.is_symlink() and hashlib.file_digest(f.open('rb'),'sha256').hexdigest()==digest,'DEB integrity failure: '+filename)
        arch=subprocess.check_output(['dpkg-deb','-f',str(f),'Architecture'],text=True).strip(); require(arch in ('all','amd64'),'Unexpected DEB architecture')
        package=subprocess.check_output(['dpkg-deb','-f',str(f),'Package'],text=True).strip(); require(not package.lower().startswith(('ibmmq-','mqseries')),'IBM MQ media must not be in Ubuntu dependency bundle')
def prepare(invdir,cfg):
    allowed={'release_authorize_clean_install','mq_license_accept','mq_environment','mq_media_path','mq_media_sha256','ubuntu_mq_deb_dir','ubuntu_nginx_deb_dir','release_state_dir','release_security_inputs','release_vault_file','release_lab_ca','release_lab_queue','release_app_oam_approved','release_remote_console_oam_approved'}
    require(set(cfg)==allowed,'Deployment configuration has missing or unexpected keys')
    for k in ('mq_media_path','ubuntu_mq_deb_dir','ubuntu_nginx_deb_dir','release_state_dir','release_security_inputs','release_vault_file'):
        require(isinstance(cfg[k],str) and re.fullmatch(r'/[A-Za-z0-9_./+~-]+',cfg[k]) and '..' not in Path(cfg[k]).parts, 'Expected absolute safe path for '+k)
    inv=readyaml(invdir/'hosts.yml'); site=readyaml(invdir/'group_vars/all/site.yml'); sec=readyaml(cfg['release_security_inputs']); p=plan(inv,site,sec)
    require(re.fullmatch(r'10\.0\.\d+\.\d+',site['mq_version']) is not None,'Only IBM MQ 10.0 version family supported; certify exact fix pack')
    require(all(not site[k].endswith(('.invalid','.example')) for k in ('nginx_public_fqdn','mqweb_backend_tls_name')), 'Replace example DNS before deployment')
    documentation_nets=[ipaddress.ip_network(x) for x in ('192.0.2.0/24','198.51.100.0/24','203.0.113.0/24')]
    for group in inv['all']['children'].values():
        for host in group['hosts'].values():
            require(not any(ipaddress.ip_address(host['ansible_host']) in n for n in documentation_nets),'Replace documentation-only management addresses before deployment')
    for node in inv['all']['children']['mq_nodes']['hosts'].values():
        require(not node['replication_address'].endswith(('.invalid','.example')),'Replace documentation-only replication DNS before deployment')
    require(site['mq_install_path']=='/opt/mqm' and site['mq_data_root']=='/var/mqm' and site['mq_installation']=='Installation1','Default MQ layout required')
    require(cfg['release_authorize_clean_install'] is True and cfg['mq_license_accept'] is True and cfg['release_lab_ca'] is True and cfg['release_app_oam_approved'] is True and cfg['release_remote_console_oam_approved'] is True,'Explicit clean install, license, lab CA and OAM approvals required')
    require(cfg['mq_environment']=='lab' and site['mq_license_profile']=='developer_lab','This candidate supports developer lab only')
    require(re.fullmatch('[A-Z][A-Z0-9.]{0,47}',cfg['release_lab_queue']) and not cfg['release_lab_queue'].startswith('SYSTEM.'),'Invalid lab queue')
    media=Path(cfg['mq_media_path']); require(media.is_file() and not media.is_symlink(),'MQ media missing'); require(hashlib.file_digest(media.open('rb'),'sha256').hexdigest()==cfg['mq_media_sha256'],'MQ media checksum mismatch')
    runpy.run_path(str(Path(__file__).resolve().parents[1]/'roles/mq_install/files/check-media.py'))['check'](media)
    for k in ('ubuntu_mq_deb_dir','ubuntu_nginx_deb_dir'): validate_debs(cfg[k])
    v=Path(cfg['release_vault_file']); require(v.is_file() and not v.is_symlink() and v.stat().st_mode & 0o077==0 and v.open('rb').read(15)==b'$ANSIBLE_VAULT;','Vault not protected/encrypted')
    return p
def verify_pre_jks_checkpoint(state, expected_plan):
    require(state.is_dir() and not state.is_symlink() and state.stat().st_mode & 0o077 == 0,
            'A private existing deployment state directory is required')
    require({path.name for path in state.iterdir()} == {'plan.json', 'csr', 'client-private'},
            'Unexpected controller state; resume-tls requires the unsigned pre-JKS checkpoint')
    require(json.loads((state / 'plan.json').read_text()) == expected_plan,
            'Existing certificate plan differs from the current deployment inputs')
    endpoints = expected_plan['endpoints']
    required = {key: policy for key, policy in endpoints.items()
                if policy['repository'] == 'CMS/KDB' or policy['host'] == 'controller'}
    directory = state / 'csr'
    require(directory.is_dir() and not directory.is_symlink(), 'Invalid CSR directory')
    require({path.name for path in directory.iterdir()} == {key + '.csr' for key in required},
            'Expected the original CMS and controller CSRs only')
    fingerprints = set()
    for key, policy in required.items():
        path = directory / (key + '.csr')
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 65536,
                'Invalid checkpoint CSR: ' + key)
        csr = x509.load_pem_x509_csr(path.read_bytes())
        fingerprint = check_csr(csr, policy)
        require(fingerprint not in fingerprints, 'Duplicate checkpoint CSR public key')
        fingerprints.add(fingerprint)
        if policy['host'] == 'controller':
            key_path = state / 'client-private' / (key + '.key')
            require(key_path.is_file() and not key_path.is_symlink()
                    and key_path.stat().st_mode & 0o077 == 0,
                    'Missing or unprotected client private key')
            private_key = s.load_pem_private_key(key_path.read_bytes(), password=None)
            require(isinstance(private_key, rsa.RSAPrivateKey)
                    and private_key.public_key().public_numbers() == csr.public_key().public_numbers(),
                    'Client private key disagrees with its CSR')

def verify_signed_state(state, p, *, before_mqweb=False):
    require(state.is_dir() and not state.is_symlink() and state.stat().st_mode & 0o077 == 0,
            'A private existing deployment state directory is required')
    if before_mqweb:
        require({path.name for path in state.iterdir()} ==
                {'plan.json', 'csr', 'client-private', 'bundle', 'ca-private', 'ca-pins.json'},
                'Expected the signed, pre-start deployment checkpoint')
    require(json.loads((state / 'plan.json').read_text()) == p,
            'Existing certificate plan differs from the current deployment inputs')
    check_issued(p, state / 'csr', state / 'bundle',
                 json.loads((state / 'ca-pins.json').read_text()))


def verify_controller_keys(state, plan):
    domains = {endpoint['trust_domain'] for endpoint in plan['endpoints'].values()}
    client_ids = {name for name, endpoint in plan['endpoints'].items()
                  if endpoint['host'] == 'controller'}
    groups = (
        ('ca-private', state / 'bundle' / 'ca', domains),
        ('client-private', state / 'bundle' / 'issued', client_ids),
    )
    for private_dir, certificates, names in groups:
        directory = state / private_dir
        require(directory.is_dir() and not directory.is_symlink()
                and directory.stat().st_mode & 0o077 == 0,
                'Missing or unprotected directory: ' + private_dir)
        for label in sorted(names):
            path = directory / (label + '.key')
            require(path.is_file() and not path.is_symlink() and path.stat().st_mode & 0o077 == 0,
                    'Missing or unprotected key: ' + label)
            key = s.load_pem_private_key(path.read_bytes(), password=None)
            cert = x509.load_pem_x509_certificate((certificates / (label + '.crt')).read_bytes())
            require(isinstance(key, rsa.RSAPrivateKey)
                    and key.public_key().public_numbers() == cert.public_key().public_numbers(),
                    'Private key does not match certificate: ' + label)


def verify_initial_checkpoint(state, expected_plan):
    require(state.is_dir() and not state.is_symlink() and state.stat().st_mode & 0o077 == 0,
            'Private existing deployment state required')
    require({x.name for x in state.iterdir()} == {'plan.json','csr','client-private'},
            'Unexpected unsigned checkpoint artifacts')
    require(json.loads((state/'plan.json').read_text()) == expected_plan,
            'Existing certificate plan differs from current inputs')
    endpoints = {k:v for k,v in expected_plan['endpoints'].items() if v['host']=='controller'}
    for d, suffix in (('csr','.csr'),('client-private','.key')):
        folder=state/d
        require(folder.is_dir() and not folder.is_symlink() and folder.stat().st_mode & 0o077 == 0,
                'Invalid checkpoint directory: '+d)
        require({x.name for x in folder.iterdir()} == {k+suffix for k in endpoints},
                'Unexpected initial checkpoint files: '+d)
    fingerprints=set()
    for k, policy in endpoints.items():
        csrpath=state/'csr'/(k+'.csr')
        keypath=state/'client-private'/(k+'.key')
        require(all(p.is_file() and not p.is_symlink() and p.stat().st_mode & 0o077 == 0
                    for p in (csrpath,keypath)), 'Missing or unprotected client identity')
        csr=x509.load_pem_x509_csr(csrpath.read_bytes())
        fingerprint=check_csr(csr,policy)
        require(fingerprint not in fingerprints,'Duplicate client public key')
        fingerprints.add(fingerprint)
        key=s.load_pem_private_key(keypath.read_bytes(),password=None)
        require(isinstance(key,rsa.RSAPrivateKey) and key.public_key().public_numbers()==csr.public_key().public_numbers(),
                'Client private key disagrees with CSR')

def recover_mode(state, expected_plan):
    if not state.exists() and not state.is_symlink():
        return 'fresh'
    require(state.is_dir() and not state.is_symlink() and state.stat().st_mode & 0o077 == 0,
            'Private existing deployment state required; do not remove it')
    if (state/'ca-pins.json').is_file():
        verify_signed_state(state,expected_plan)
        verify_controller_keys(state,expected_plan)
        # Schema fetch follows all-node HA, OAM and monitor-enable gates.
        if any(state.glob('ccdt-schema-*.json')):
            return 'late'
        verify_signed_state(state,expected_plan,before_mqweb=True)
        return 'signed'
    try:
        verify_initial_checkpoint(state,expected_plan)
        return 'initial'
    except ValueError:
        verify_pre_jks_checkpoint(state,expected_plan)
        return 'pre-jks'

if __name__=='__main__':
    os.umask(0o077); a=argparse.ArgumentParser(); a.add_argument('mode',choices=['check','init','resume-initial','recover-mode','resume-tls','resume-web','resume-nginx','controller-check']); a.add_argument('inventory',type=Path); a.add_argument('config',type=Path); a.add_argument('--identity-output',action='store_true'); x=a.parse_args(); cfg=readyaml(x.config); p=prepare(x.inventory,cfg); state=Path(cfg['release_state_dir'])
    if x.mode == 'recover-mode':
        print(recover_mode(state,p)); raise SystemExit(0)
    if x.mode == 'resume-initial':
        verify_initial_checkpoint(state,p)
    elif x.mode == 'resume-tls':
        verify_pre_jks_checkpoint(state, p)
    elif x.mode in ('resume-web', 'resume-nginx', 'controller-check'):
        verify_signed_state(state, p, before_mqweb=x.mode == 'resume-web')
        if x.mode == 'controller-check':
            verify_controller_keys(state, p)
    else:
        require(state.is_absolute() and not state.exists(), 'Fresh unique state directory required')
    if x.mode=='init':
        state.mkdir(mode=0o700,parents=True); (state/'csr').mkdir(); (state/'client-private').mkdir(); write(state/'plan.json',json.dumps(p,indent=2).encode())
        for id,pol in p['endpoints'].items():
            if pol['host']!='controller': continue
            k=rsa.generate_private_key(public_exponent=65537,key_size=3072); c=x509.CertificateSigningRequestBuilder().subject_name(name(pol['cn'])).sign(k,hashes.SHA256()); write(state/'csr'/f'{id}.csr',c.public_bytes(s.Encoding.PEM)); write(state/'client-private'/f'{id}.key',pem(k))
    if x.identity_output:
        print(json.dumps(resolve_plan_identities(p), sort_keys=True))
    else:
        print('CONTROLLER INPUTS VERIFIED')

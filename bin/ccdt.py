import json,sys,yaml,os,hashlib
import jsonschema
from pathlib import Path
os.umask(0o077)
i=Path(sys.argv[1]); s=Path(sys.argv[2]); inv=yaml.safe_load((i/'hosts.yml').read_text()); site=yaml.safe_load((i/'group_vars/all/site.yml').read_text()); hosts=inv['all']['children']['mq_nodes']['hosts']

def valid_dns(value):
    label = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
    return (isinstance(value, str) and len(value) <= 253 and
            re.fullmatch(label + r'(?:\.' + label + r')+', value, re.IGNORECASE) is not None and
            not value.rsplit('.', 1)[1].isdigit())

for node, host in hosts.items():
    if not valid_dns(host.get('mq_client_connection_host')):
        raise SystemExit(f'STOP: {node} must define mq_client_connection_host as a DNS FQDN')

schema=None
if len(sys.argv)>3:
    paths=[s/('ccdt-schema-'+n+'.json') for n in hosts]
    if len({hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})!=1: raise SystemExit('STOP: IBM CCDT schema differs across MQ nodes')
    schema=json.loads(paths[0].read_text())
for qm in site['mq_queue_managers']:
    for suffix,channel in (('.ccdt.json','FOURVM.APP.SVRCONN'),('.web.ccdt.json','FOURVM.WEB.SVRCONN')):
        c={'channel':[{'name':channel,'type':'clientConnection','clientConnection':{'queueManager':qm['name'],'connection':[{'host':v['mq_client_connection_host'],'port':qm['listener_port']} for v in hosts.values()]},'transmissionSecurity':{'cipherSpecification':'ANY_TLS12'}}]}
        if schema is not None: jsonschema.validate(c,schema)
        path=s/(qm['name']+suffix)
        if path.exists() or path.is_symlink():
            if path.is_symlink() or not path.is_file() or json.loads(path.read_text())!=c:
                raise SystemExit('STOP: existing CCDT differs from approved definition: '+path.name)
        else:
            with path.open('x') as f: json.dump(c,f,indent=2)
print('Separate CCDT files generated; shipped schema validated' if schema is not None else 'Fixture CCDT generated; actual IBM schema not checked')

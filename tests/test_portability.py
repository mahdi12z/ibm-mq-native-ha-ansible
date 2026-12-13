import copy,json,sys,tempfile,unittest,subprocess,re,ipaddress
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
import yaml
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
from prepare import plan
from register_remote import verify_definition,verify_existing
from check_contract import validate
class Portability(unittest.TestCase):
    def setUp(self):
        base=ROOT/'inventories/example'; self.inv=yaml.safe_load((base/'hosts.yml').read_text());self.site=yaml.safe_load((base/'group_vars/all/site.yml').read_text());self.sec=yaml.safe_load((ROOT/'security.example.yml').read_text())
    def test_inventory_variant(self):
        mq=self.inv['all']['children']['mq_nodes']; mq['hosts']={f'node-{i}':{'ansible_host':f'198.51.100.{i}','replication_address':f'repl-node-{i}.example.net'} for i in range(1,4)}
        self.inv['all']['children']['nginx_nodes']['hosts']={'edge-01':{'ansible_host':'198.51.100.10'}}
        self.site.update(nginx_public_fqdn='queue.example.net',mqweb_backend_tls_name='back.example.net',nginx_https_port=8443,mqweb_port=19443)
        q=self.site['mq_queue_managers'][0];q.update(name='ORDERQM',replication_port=19501,listener_port=15151);self.sec['client_identities'][0]['queue_manager']='ORDERQM'
        self.site['mq_queue_managers'].append(dict(q,name='BILLQM',replication_port=19502,listener_port=15152));self.sec['client_identities'].append(dict(name='billing',queue_manager='BILLQM',certificate_dn='CN=billing'))
        p=plan(self.inv,self.site,self.sec);self.assertEqual(p['frontend'],'queue.example.net');self.assertEqual(p['endpoints']['repl-ORDERQM-node-1']['dns'],['repl-node-1.example.net']);self.assertEqual(p['endpoints']['repl-ORDERQM-node-1']['ips'],[]);self.assertIn('remote-BILLQM-node-3',p['endpoints']);self.assertEqual(len(p['endpoints']),24)
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);(d/'inventory/group_vars/all').mkdir(parents=True);(d/'state').mkdir();(d/'inventory/hosts.yml').write_text(yaml.safe_dump(self.inv));(d/'inventory/group_vars/all/site.yml').write_text(yaml.safe_dump(self.site));subprocess.run([sys.executable,str(ROOT/'bin/ccdt.py'),str(d/'inventory'),str(d/'state')],check=True,capture_output=True)
            c=json.loads((d/'state/ORDERQM.ccdt.json').read_text());self.assertEqual(c['channel'][0]['clientConnection']['connection'][0],{'host':'198.51.100.1','port':15151});self.assertTrue((d/'state/BILLQM.web.ccdt.json').is_file())
    def test_client_dns_and_underscore(self):
        for i,v in enumerate(self.inv['all']['children']['mq_nodes']['hosts'].values(),1):
            v['mq_client_connection_host']=f'client-{i}.example.net'
        self.site['mq_queue_managers'][0]['name']='ORDER_QM'
        self.sec['client_identities'][0]['queue_manager']='ORDER_QM'
        result=plan(self.inv,self.site,self.sec)
        self.assertIn('client-1.example.net', result['endpoints']['app-ORDER_QM-ibmmq1']['dns'])
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); (d/'inventory/group_vars/all').mkdir(parents=True); (d/'state').mkdir()
            (d/'inventory/hosts.yml').write_text(yaml.safe_dump(self.inv))
            (d/'inventory/group_vars/all/site.yml').write_text(yaml.safe_dump(self.site))
            subprocess.run([sys.executable,str(ROOT/'bin/ccdt.py'),str(d/'inventory'),str(d/'state')],check=True,capture_output=True)
            data=json.loads((d/'state/ORDER_QM.ccdt.json').read_text())
            self.assertEqual(data['channel'][0]['clientConnection']['connection'][0]['host'],'client-1.example.net')
        self.inv['all']['children']['mq_nodes']['hosts']['ibmmq1']['mq_client_connection_host']='192.0.2.1'
        with self.assertRaises(ValueError):validate(self.inv,self.site)
    def test_collision(self):
        self.inv['all']['children']['mq_nodes']['hosts']['ibmmq1']['replication_address']='ibmmq2.example.invalid'
        with self.assertRaises(ValueError):validate(self.inv,self.site)
    def test_readback(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);a=SimpleNamespace(name='ORDERQM-remote',qm='ORDERQM',remote_dir=d,bin_dir=d,config=d/'remoteqmgrs.json')
            e={'uniqueName':a.name,'qmgrName':a.qm,'ccdtURL':str(d/'ccdt.json'),'keyStorePath':str(d/'client.jks'),'trustStorePath':str(d/'trust.jks'),'visibility':['console'],'enableMutualTLS':True,'keyStorePassword':'fixture','trustStorePassword':'fixture'}
            self.assertEqual(verify_definition(e,a),[])
            for field,value in [('visibility',['console','messaging']),('enableMutualTLS',False),('ccdtURL','/wrong'),('qmgrName','OTHERQM')]:
                b=dict(e);b[field]=value;self.assertIn(field,verify_definition(b,a))
            a.config.write_text(json.dumps({'connections':[e]}));ok=subprocess.CompletedProcess([],0,b'ORDERQM-remote',b'')
            with patch('register_remote.inspect',return_value=ok):self.assertEqual(verify_existing(a),0)
            with patch('register_remote.inspect',return_value=subprocess.CompletedProcess([],0,b'OTHERORDERQM-remote',b'')):self.assertEqual(verify_existing(a),5)
    def test_no_lab_literals(self):
        documentation = tuple(ipaddress.ip_network(n) for n in ('192.0.2.0/24','198.51.100.0/24','203.0.113.0/24'))
        for folder in ('bin','roles','tasks','templates','acceptance'):
            for p in (ROOT/folder).rglob('*'):
                if p.is_file() and '__pycache__' not in p.parts:
                    source=p.read_text()
                    self.assertNotRegex(source,r'\b[\w.-]+\.(?:local|lan|corp)\b|/home/[A-Za-z0-9_-]+(?:/|\b)',str(p))
                    for literal in re.findall(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])',source):
                        # Exact vendor release version in the archive validator is not an endpoint.
                        if p.name=='check-media.py' and literal=='10.0.0.5':
                            continue
                        address=ipaddress.ip_address(literal)
                        self.assertTrue(address.is_loopback or address.is_unspecified or any(address in net for net in documentation),str(p))
if __name__=='__main__':unittest.main(verbosity=2)

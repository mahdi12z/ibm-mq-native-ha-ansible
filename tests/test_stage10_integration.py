"""Cross-layer identity, persisted-plan, and explicit monitoring-allocation regression."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
from add_qm_plan import load, plan
from add_qm_app import application_plan, remote_users
from add_qm_web import web_plan, web_identities
from remote_identity import configured, runtime
from add_qm_enroll import enrollment
import add_qm_app_objects as objects
import add_qm_web_verify as web_verify
import test_add_qm_web

SPEC = importlib.util.spec_from_file_location('monitoring_port_plan', ROOT / 'monitoring/plan.py')
monitor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(monitor)


class IdentityIntegration(unittest.TestCase):
    def setUp(self):
        f = test_add_qm_web.WebPlan()
        f.setUp()
        self.inv, self.site, self.cfg = f.inv, f.site, f.config
        self.nodes = self.inv['all']['children']['mq_nodes']['hosts']
        self.req = load(ROOT / 'add-qm.example.yml')
        self.req.update(replication_ca_sha256='d' * 64, authorize_add=True)
        self.mapping = dict(zip(sorted(self.nodes), ['bridge_w', 'bridge_c', 'bridge_e']))
        self.app = load(ROOT / 'add-qm-application.example.yml')
        self.app.update(server_ca_sha256='b' * 64, client_ca_sha256='c' * 64)

    def test_explicit_map_is_frozen_and_legacy_base_is_unchanged(self):
        legacy = plan(self.inv, self.site, self.req)
        self.assertNotIn('remote_admin_identities', legacy)
        body = dict(legacy); fingerprint = body.pop('fingerprint')
        self.assertEqual(fingerprint, hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest())
        site = dict(self.site, remote_admin_identities=self.mapping)
        p = plan(self.inv, site, self.req)
        self.assertEqual(p['remote_admin_identities'], self.mapping)
        self.assertNotEqual(p['fingerprint'], legacy['fingerprint'])
        reversed_inv = copy.deepcopy(self.inv)
        reversed_inv['all']['children']['mq_nodes']['hosts'] = dict(reversed(list(self.nodes.items())))
        self.assertEqual(p, plan(reversed_inv, site, self.req))
        changed = dict(self.mapping); changed[next(iter(changed))] = 'bridge_new'
        self.assertNotEqual(p['fingerprint'], plan(self.inv, dict(site, remote_admin_identities=changed), self.req)['fingerprint'])
        for value in (None, {}, dict.fromkeys(self.nodes, 'same'),
                      dict(zip(sorted(self.nodes), ['root','bridge_c','bridge_e'])),
                      dict(zip(sorted(self.nodes), [self.inv['all']['vars']['ansible_user'],'bridge_c','bridge_e']))):
            with self.subTest(value=value), self.assertRaises(ValueError):
                plan(self.inv, dict(self.site, remote_admin_identities=value), self.req)

    def test_application_pki_web_runtime_share_exact_map(self):
        base = plan(self.inv, dict(self.site, remote_admin_identities=self.mapping), self.req)
        app = application_plan(base, self.app)
        self.assertEqual(remote_users(base), self.mapping)
        app['remote_admin_identities'] = self.mapping
        app['client_issuer'] = 'CN=approved client CA'
        self.assertTrue(objects.commands(app, '/tmp'))
        bad_app = copy.deepcopy(self.app); bad_app['clients'][0]['name'] = next(iter(self.mapping.values()))
        with self.assertRaises(ValueError): application_plan(base, bad_app)
        wp = web_plan(base, self.cfg)
        self.assertEqual(web_identities(wp), self.mapping)
        wp['remote_admin_identities'] = self.mapping
        self.assertEqual(web_verify.bridge_users(wp), self.mapping)
        result = subprocess.run([sys.executable, str(ROOT / 'bin/remote_pki_validate.py'),
                                 '--identities-only', '--plan-json', json.dumps(wp)], check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(result.stdout), self.mapping)
        bad = dict(self.mapping); bad[next(iter(bad))] = 'different'
        for consumer, p in ((web_verify.bridge_users, wp), (web_identities, wp), (lambda p: objects.commands(p, '/tmp'), app)):
            with self.subTest(consumer=consumer.__name__), self.assertRaises(ValueError):
                consumer(dict(p, remote_admin_identities=bad))
        with self.assertRaises(ValueError): web_plan(base, dict(self.cfg, identities=self.mapping))

    def test_existing_web_policy_survives_without_new_runtime_field(self):
        base = plan(self.inv, self.site, self.req)
        p = web_plan(base, self.cfg)
        legacy = configured(base['nodes'], base)
        self.assertEqual(web_verify.bridge_users(p), legacy)
        with self.assertRaises(ValueError):
            web_verify.bridge_users(dict(p, remote_admin_identities=self.mapping))
        # An explicit-map policy cannot silently fall back to legacy identities.
        new = web_plan(plan(self.inv, dict(self.site, remote_admin_identities=self.mapping), self.req), self.cfg)
        with self.assertRaises(ValueError): web_verify.bridge_users(new)

    def test_chlauth_and_oam_readback_uses_custom_names_only(self):
        base = plan(self.inv, dict(self.site, remote_admin_identities=self.mapping), self.req)
        p = web_plan(base, self.cfg)
        p['remote_admin_identities'] = self.mapping
        cfg = dict(p['config'], bridge_users=web_verify.bridge_users(p))
        channel = cfg['channel_name']; issuer = cfg['issuer_cn']
        lines = [f'CHLAUTH({channel}) TYPE(ADDRESSMAP) ADDRESS(*) USERSRC(NOACCESS)']
        lines += [f'CHLAUTH({channel}) TYPE(SSLPEERMAP) SSLPEER(CN={u}) SSLCERTI(CN={issuer}) USERSRC(MAP) MCAUSER({u}) CHCKCLNT(ASQMGR)' for u in self.mapping.values()]
        text = '\n'.join(lines)
        web_verify.verify_chlauth(text, cfg)
        with self.assertRaises(ValueError):
            web_verify.verify_chlauth(text.replace(next(iter(self.mapping.values())), 'wrong'), cfg)
        node = next(iter(self.nodes)); qm = base['qm']['name']
        paths = []
        def run(argv, data=None, extra_env=None):
            cmd = Path(argv[0]).name
            if cmd == 'dspmq':
                return (f'QMNAME({qm}) INSTANCE({node}) ROLE(Active) QUORUM(3/3) INSYNC(yes)\n'
                        + ''.join(f'INSTANCE({n}) ROLE({"Active" if n==node else "Replica"}) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)\n' for n in self.nodes)).encode()
            if cmd == 'runmqsc':
                statement = data.decode()
                if statement.startswith('DISPLAY QMGR'):
                    reply = f'CHLAUTH(ENABLED) CERTLABL(qm-application) SSLKEYR(/var/mqm/qmgrs/{qm}/ssl/application/keystore) CONNAUTH(AUTH.TEST)'
                elif statement.startswith('DISPLAY AUTHINFO'):
                    reply = 'AUTHTYPE(IDPWOS) CHCKCLNT(OPTIONAL)'
                elif statement.startswith('DISPLAY CHANNEL'):
                    reply = f'CHANNEL({channel}) CHLTYPE(SVRCONN) TRPTYPE(TCP) SSLCIPH(ANY_TLS12) SSLCAUTH(REQUIRED) MCAUSER(nobody)'
                elif "CHLAUTH('*')" in statement:
                    reply = 'CHLAUTH(*) TYPE(BLOCKUSER) USERLIST(*MQADMIN)'
                elif 'DISPLAY CHLAUTH(*)' in statement:
                    reply = text + '\nCHLAUTH(*) TYPE(ADDRESSMAP) ADDRESS(*) USERSRC(NOACCESS)\nCHLAUTH(*) TYPE(BLOCKUSER) USERLIST(*MQADMIN)'
                else:
                    reply = text
                return (reply + '\nAll valid MQSC commands were processed.').encode()
            if cmd == 'dspmqaut':
                paths.append(argv)
                typ = argv[argv.index('-t') + 1]
                name = argv[argv.index('-n') + 1] if '-n' in argv else None
                permissions = {
                    ('qmgr', None): 'inq setall dsp connect altusr',
                    ('topic', 'SYSTEM.ADMIN.TOPIC'): 'sub dsp',
                    ('queue', 'SYSTEM.REST.REPLY.QUEUE'): 'put get browse inq',
                    ('queue', 'SYSTEM.ADMIN.COMMAND.QUEUE'): 'put setall',
                    ('queue', 'SYSTEM.REST.REPLY.QUEUE.TZ'): 'crt inq dlt',
                }
                return ('\n'.join('  '+x for x in permissions[(typ,name)].split())).encode()
            raise AssertionError(argv)
        with patch.object(web_verify, 'MQ', Path('/opt/mqm/bin')), patch.object(web_verify, 'run', side_effect=run):
            web_verify.verify_active(p, cfg, node, Path('/var/mqm'))
        self.assertEqual(len(paths), 15)
        self.assertEqual({a[a.index('-p')+1] for a in paths}, set(self.mapping.values()))

    def test_offline_target_resolver_composition(self):
        base = plan(self.inv, dict(self.site, remote_admin_identities=self.mapping), self.req)
        for helper in ('add_qm_app_objects', 'add_qm_web_verify'):
            scope = {'__name__': 'offline_test'}
            code = (ROOT / 'bin/remote_identity.py').read_text() + '\n' + (ROOT / f'bin/{helper}.py').read_text()
            exec(compile(code, helper, 'exec'), scope)
            self.assertEqual(scope['runtime']({'base': base, 'remote_admin_identities': self.mapping}), self.mapping)

    def test_no_identity_literal_outside_compatibility_resolver(self):
        for name in ('bin/prepare.py','bin/add_qm_app.py','bin/add_qm_app_objects.py',
                     'bin/add_qm_web.py','bin/remote_pki_validate.py','bin/sign_add_qm_remote.py',
                     'bin/add_qm_web_verify.py','site.yml','audit.yml','tasks/remote-oam.yml',
                     'templates/application.mqsc.j2','add-qm-web-pki.yml','add-qm-web.yml'):
            self.assertNotIn('mqrweb', (ROOT / name).read_text(), name)


class ExplicitMonitoringPorts(unittest.TestCase):
    def test_single_and_multiple_qm_ports_are_explicit(self):
        qms = [{'name':'FUTURE_42','listener_port':15123,'replication_port':19500}]
        for ports in ({}, None, {'WRONG_QM':18157}, {'FUTURE_42':15123}):
            with self.assertRaises(ValueError): monitor.plan(qms, ports)
        self.assertEqual(monitor.plan(qms, {'FUTURE_42':18157}), [{'name':'FUTURE_42','port':18157}])
        qms.append({'name':'OTHER_QM','listener_port':15124,'replication_port':19501})
        ports = {'FUTURE_42':18157,'OTHER_QM':18158}
        self.assertEqual({q['name']:q['port'] for q in monitor.plan(qms,ports)},ports)
        with self.assertRaises(ValueError): monitor.plan(qms,dict(ports,OTHER_QM=18157))

    def test_enrollment_preserves_arbitrary_existing_port(self):
        inv = ROOT/'inventories/example'
        hosts, site = load(inv/'hosts.yml'), load(inv/'group_vars/all/site.yml')
        request = load(ROOT/'add-qm.example.yml')
        request.update(authorize_add=True,replication_ca_sha256='a'*64)
        existing=site['mq_queue_managers'][0]['name']
        request['monitoring_ports'][existing] = 18157
        config=load(ROOT/'monitoring.example.yml')
        config['monitoring_ports']={existing:18157}
        before=copy.deepcopy(config)
        _, _, expanded=enrollment(hosts,site,request,config)
        self.assertEqual(config,before)
        self.assertEqual(expanded['monitoring_ports'],request['monitoring_ports'])
        with self.assertRaises(ValueError): enrollment(hosts,site,request,dict(config,monitoring_ports={}))
        with self.assertRaises(ValueError): enrollment(hosts,site,request,dict(config,monitoring_ports={existing:18159}))

    def test_monitoring_rejects_bridge_user_and_group_collision(self):
        inv = ROOT/'inventories/example'
        hosts, site = load(inv/'hosts.yml'), load(inv/'group_vars/all/site.yml')
        request = load(ROOT/'add-qm.example.yml')
        request.update(authorize_add=True,replication_ca_sha256='a'*64)
        nodes = hosts['all']['children']['mq_nodes']['hosts']
        mapping = dict(zip(sorted(nodes), ['bridge_e','bridge_w','bridge_c']))
        site['remote_admin_identities'] = mapping
        cfg = load(ROOT/'monitoring.example.yml')
        for field in ('monitoring_user','monitoring_group'):
            with self.assertRaises(ValueError):
                enrollment(hosts,site,request,dict(cfg,**{field:'bridge_e'}))
        # Verify the same gate in the standalone controller planner invoked by
        # both deployment and verification playbooks.
        payload = {'qms':site['mq_queue_managers'],'ports':cfg['monitoring_ports'],
                   'nodes':[n['ansible_host'] for n in nodes.values()], 'cluster':'lab',
                   'identity_context':{'nodes':list(nodes),'source':site,
                                       'user':'bridge_e','group':'mqmetrics'}}
        command = [sys.executable,str(ROOT/'monitoring/plan.py')]
        rejected = subprocess.run(command+[json.dumps(payload)],capture_output=True)
        self.assertNotEqual(rejected.returncode,0)
        payload['identity_context']['user']='mqmetrics'
        accepted = subprocess.run(command+[json.dumps(payload)],capture_output=True,check=True)
        self.assertIn('qms',json.loads(accepted.stdout))

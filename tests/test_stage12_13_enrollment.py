import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import subprocess
import yaml

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
import add_qm_web_verify as web
import late_remote_run as runner
import late_remote_batch as batch
import test_late_remote_run
import test_late_remote_batch


class Security(unittest.TestCase):
    def setUp(self):
        self.p={'base':{'qm':{'name':'FUTURE_42'}},'application_channel':'CUSTOM.APP',
                'application_issuer':'CN=App Root','application_users':['appuser']}
        self.cfg={'channel_name':'CUSTOM.WEB','issuer_cn':'Approved Root',
                  'bridge_users':{'host-x':'bridge42','host-y':'bridge43','host-z':'bridge44'}}
        self.active=Mock()
        self.mqsc=Mock()
        self.root=Path('/var/mqm')
        self.pki=Path('/private/cms')
        self.listing=b'Certificates found\n* default, - personal, ! trusted, # secret key\n! site-ca\n! client-ca\n- qm-application\n'

    def test_strict_cms_list(self):
        with patch.object(web,'MQ',Path('/opt/mqm/bin')),patch.object(web,'private_file'),patch.object(web,'run',return_value=self.listing) as run:
            self.assertNotIn('remote-ca',web.cms_entries(self.pki))
            run.return_value=self.listing+b'! remote-ca\n'
            self.assertIn('remote-ca',web.cms_entries(self.pki))
            run.return_value=self.listing+b'! unknown\n'
            with self.assertRaises(ValueError): web.cms_entries(self.pki)
            run.return_value=self.listing+b'- remote-ca\n'
            with self.assertRaises(ValueError): web.cms_entries(self.pki)

    def test_existing_pinned_ca_is_not_rewritten(self):
        with patch.object(web,'inspect_cms',return_value=True),patch.object(web,'run') as run:
            web.enroll_cms(self.pki, self.pki, 'unused', self.cfg,'host-x')
            run.assert_not_called()

    def test_ca_pin_mismatch_prevents_write(self):
        with patch.object(web,'inspect_cms',return_value=False),patch.object(web,'MQ',Path('/opt/mqm/bin')),patch.object(web,'private_file'),patch.object(web,'run',return_value=b'wrong') as run:
            with self.assertRaises(ValueError):
                web.enroll_cms(self.pki,self.pki,'unused',dict(self.cfg,remote_ca_sha256='0'*64),'host-x')
            self.assertEqual(run.call_count,1)
            self.assertIn('-exportcert',run.call_args.args[0])

    def test_rules_and_grants_precede_channel_and_refresh(self):
        with patch.object(web,'fresh_security',return_value=(self.active,self.mqsc)),patch.object(web,'verify_chlauth'),patch.object(web,'MQ',Path('/opt/mqm/bin')),patch.object(web,'read_authority') as auth,patch.object(web,'run') as run,patch.object(web,'verify_active') as verify:
            auth.side_effect=[value for rights in [g[2] for g in web.grants()]*3 for value in (set(),rights,rights)]
            web.enroll_active(self.p,self.cfg,'host-x',self.root)
            statements=[c.args[0] for c in self.mqsc.call_args_list]
            self.assertIn("USERSRC(NOACCESS) ACTION(ADD)",statements[0])
            self.assertEqual(sum("TYPE(SSLPEERMAP)" in x for x in statements),3)
            self.assertIn("SSLCAUTH(REQUIRED)",statements[-2])
            self.assertEqual(statements[-1],"REFRESH SECURITY TYPE(SSL)")
            self.assertTrue(all('REPLACE' not in x and 'ALTER QMGR' not in x for x in statements))
            self.assertEqual(run.call_count,15)
            self.assertEqual(verify.call_count,2)

    def test_existing_channel_refuses_before_mutation(self):
        self.mqsc.return_value="CHANNEL(CUSTOM.WEB) CHLTYPE(SVRCONN)"
        with patch.object(web,'active_context',return_value=(self.active,self.mqsc)),patch.object(web,'run') as run:
            with self.assertRaises(ValueError): web.enroll_active(self.p,self.cfg,'host-x',self.root)
            run.assert_not_called()

    def baseline_rules(self):
        names=("*","SYSTEM.*","SYSTEM.ADMIN.SVRCONN","SYSTEM.DEF.SVRCONN","CUSTOM.APP")
        rows=[f"CHLAUTH({n}) TYPE(ADDRESSMAP) ADDRESS(*) USERSRC(NOACCESS)" for n in names]
        rows+=["CHLAUTH(*) TYPE(BLOCKUSER) USERLIST(*MQADMIN)",
               "CHLAUTH(CUSTOM.APP) TYPE(SSLPEERMAP) SSLPEER(CN=appuser) SSLCERTI(CN=App Root) USERSRC(MAP) MCAUSER(appuser) CHCKCLNT(ASQMGR)"]
        return "\n".join(rows)

    def test_fresh_scope_approved(self):
        self.mqsc.side_effect=["CHANNEL(SYSTEM.DEFAULT) CHLTYPE(SVRCONN) CHANNEL(CUSTOM.APP) CHLTYPE(SVRCONN)",self.baseline_rules()]
        with patch.object(web,'active_context',return_value=(self.active,self.mqsc)),patch.object(web,'read_authority',return_value=set()) as auth:
            self.assertEqual(web.fresh_security(self.p,self.cfg,'host-x',self.root),(self.active,self.mqsc))
            self.assertEqual(auth.call_count,30)

    def test_wildcard_allow_refuses(self):
        self.mqsc.side_effect=["CHANNEL(SYSTEM.DEFAULT) CHLTYPE(SVRCONN) CHANNEL(CUSTOM.APP) CHLTYPE(SVRCONN)",
            self.baseline_rules()+"\nCHLAUTH(CUSTOM.*) TYPE(ADDRESSMAP) ADDRESS(*) USERSRC(MAP)"]
        with patch.object(web,'active_context',return_value=(self.active,self.mqsc)),patch.object(web,'run') as run:
            with self.assertRaisesRegex(ValueError,"Unexpected allow rule"): web.enroll_active(self.p,self.cfg,'host-x',self.root)
            run.assert_not_called()

    def test_extra_channel_refuses_trust_enrollment(self):
        self.mqsc.return_value="CHANNEL(CUSTOM.APP) CHLTYPE(SVRCONN) CHANNEL(OTHER) CHLTYPE(SVRCONN)"
        with patch.object(web,'active_context',return_value=(self.active,self.mqsc)):
            with self.assertRaisesRegex(ValueError,"Unexpected existing non-system channel"):
                web.fresh_security(self.p,self.cfg,'host-x',self.root)

    def test_cms_role_drift_stops(self):
        nodes = ['host-x','host-y','host-z']
        raw=( "QMNAME(FUTURE_42) INSTANCE(host-x) ROLE(Active) QUORUM(3/3) INSYNC(yes)\n"
              + ''.join(f'INSTANCE({n}) ROLE({"Active" if n=="host-x" else "Replica"}) INSYNC(yes) BACKLOG(0) HASTATUS(Normal)\n' for n in nodes)).encode()
        with patch.object(web,'MQ',Path('/opt/mqm/bin')),patch.object(web,'run',return_value=raw):
            web.check_local_role("FUTURE_42","host-x","Active",nodes)
            with self.assertRaises(ValueError): web.check_local_role("FUTURE_42","host-x","Replica",nodes)

    def test_same_issuer_refused(self):
        self.p['application_issuer']='CN=Approved Root'
        self.mqsc.side_effect=["CHANNEL(CUSTOM.APP) CHLTYPE(SVRCONN)",self.baseline_rules()]
        with patch.object(web,'active_context',return_value=(self.active,self.mqsc)):
            with self.assertRaisesRegex(ValueError,"issuer overlaps"):
                web.fresh_security(self.p,self.cfg,'host-x',self.root)

    def test_playbook_gates_and_order(self):
        play=yaml.safe_load((ROOT/'add-qm-web.yml').read_text())[1]
        tasks=play['tasks']
        names=[t.get('name','') for t in tasks]
        idx=names.index('Enroll dedicated security only after all read-only gates')
        self.assertLess(names.index('Stop on conflict, missing registered CCDT or missing verification target'),idx)
        self.assertLess(names.index('Require autodiscovery active on all three nodes before any Web registration mutation'),idx)
        self.assertGreater(names.index('End security-only phase without Web registration'),idx)
        self.assertTrue(play['any_errors_fatal'])
        steps=yaml.safe_load((ROOT/'tasks/remote-security-enrollment.yml').read_text())
        self.assertIn('--security-preflight',str(steps[0]))
        self.assertIn('--cms-enroll',str(steps[1]))
        self.assertIn('--authorize-active',str(steps[2]))
        self.assertEqual(steps[2]['when'],'inventory_hostname == web_active_node')


class FullRunner(test_late_remote_run.RemoteRunner):
    # The inherited stage-11 tests run as regressions too.
    def enable(self):
        self.a.enroll=True
        self.a.authorize_tls_refresh=True

    def test_full_and_resume(self):
        self.enable()
        runner.run(self.a)
        self.assertEqual(self.phases()[-3:],[('add-qm-web.sh','secure'),('add-qm-web.sh','apply'),('add-qm-web.sh','verify')])
        self.assertIn('--authorize-tls-refresh',self.remote.call_args_list[-3].args[0])
        self.remote.reset_mock(); runner.run(self.a)
        self.assertEqual(self.phases()[-1],('add-qm-web.sh','verify'))
        self.assertNotIn(('add-qm-web.sh','secure'),self.phases())
        self.assertNotIn(('add-qm-web.sh','apply'),self.phases())

    def test_interrupted_security_no_replay(self):
        self.enable()
        self.remote.side_effect=[None]*4+[subprocess.CalledProcessError(1,'secure')]
        with self.assertRaises(subprocess.CalledProcessError): runner.run(self.a)
        self.remote.reset_mock(); self.remote.side_effect=None
        with self.assertRaises(ValueError): runner.run(self.a)
        self.assertNotIn(('add-qm-web.sh','secure'),self.phases())
        self.assertNotIn(('add-qm-web.sh','apply'),self.phases())

    def test_enrollment_needs_refresh_approval(self):
        self.a.enroll=True
        with self.assertRaises(ValueError): runner.run(self.a)
        self.remote.assert_not_called()

    def test_registration_failure_resumes_without_refresh(self):
        self.enable()
        self.remote.side_effect=[None]*5+[subprocess.CalledProcessError(1,'apply')]
        with self.assertRaises(subprocess.CalledProcessError): runner.run(self.a)
        self.remote.reset_mock(); self.remote.side_effect=None
        runner.run(self.a)
        self.assertEqual(self.phases()[-2:],[('add-qm-web.sh','apply'),('add-qm-web.sh','verify')])
        self.assertNotIn(('add-qm-web.sh','secure'),self.phases())


class FullBatch(test_late_remote_batch.Batch):
    def test_flags_pass_through_to_every_selected_qm(self):
        self.a.enroll=True; self.a.authorize_tls_refresh=True
        self.manifest(self.cfg)
        result=batch.selection(self.a)
        self.assertTrue(all(x.enroll and x.authorize_tls_refresh for x in result))

    def test_select_27_qms_without_fixed_names(self):
        from bulk_qm import write_inventory,write_exact
        from types import SimpleNamespace
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); plan={'state_dir':str(root),'inventory':{'hosts':'fixture'},'steps':[]}
            choices={}
            for i in range(27):
                qm=f'GROUP_{i:02d}'
                q=root/qm; q.mkdir(mode=0o700)
                inv=q/'inventory'; site={'index':i}; req=q/'request.yml'
                request={'queue_manager':{'name':qm}}
                write_inventory(inv,plan['inventory'],site); write_exact(req,request)
                plan['steps'].append({'inventory_path':str(inv),'request_path':str(req),
                                     'site':site,'request':request,'fingerprint':str(i)})
                write_exact(q/'cert', {'fixture':qm})
                choices[qm]={'application':str(q/'app'),'web':str(q/'web'),'ca_cert':str(q/'cert'),'ca_key':str(q/'key'),'days':90}
            write_exact(root/'plan.json',plan)
            write_exact(root/'progress.json',{q:'complete' for q in choices},as_json=True)
            write_exact(root/'manifest.yml',{'authorize_remote_batch':True,'queue_managers':dict(reversed(list(choices.items())))})
            args=SimpleNamespace(batch=root,manifest=root/'manifest.yml',enroll=True,authorize_tls_refresh=True,
                                 ask_pass=True,ask_become_pass=True)
            self.inputs.side_effect=lambda a: ({'fingerprint':str(list(choices).index(a.add.parent.name)),
                                                 'qm':{'name':a.add.parent.name}},{'remote_ca_sha256':a.add.parent.name},{})
            actual=batch.selection(args)
            self.assertEqual([x.add.parent.name for x in actual],list(choices))
            self.assertTrue(all(x.enroll and x.authorize_tls_refresh for x in actual))

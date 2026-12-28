import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    'external_security', Path(__file__).resolve().parents[1] / 'bin/plan-existing-web-security.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.plan = {'config': {'channel_name': 'WEB.SVRCONN'},
                     'remote_admin_identities': {'a': 'webuser'}}
        self.contract = {'authentication': 'os_password', 'application_channel': 'APP.SVRCONN',
                         'application_users': ['appuser']}

    def test_password_contract_preserved(self):
        result = module.attach_app_contract(self.plan, self.contract)
        self.assertEqual(result['application_authentication'], 'os_password')
        self.assertNotIn('application_channel', self.plan)

    def test_mtls_contract_preserved(self):
        result = module.attach_app_contract(self.plan, dict(self.contract, authentication='mtls'))
        self.assertEqual(result['application_authentication'], 'mtls')

    def test_reject_shared_channel_identity_or_unknown_authentication(self):
        for change in ({'application_channel': 'WEB.SVRCONN'},
                       {'application_users': ['webuser']}, {'authentication': 'unknown'}):
            with self.assertRaises(ValueError):
                module.attach_app_contract(self.plan, dict(self.contract, **change))

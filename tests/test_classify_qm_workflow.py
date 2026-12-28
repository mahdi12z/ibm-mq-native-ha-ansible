import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('classifier', Path(__file__).resolve().parents[1] / 'bin/classify-qm-workflow.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ClassifierTests(unittest.TestCase):
    def report(self):
        return {'read_only': True, 'registries_complete': True, 'queue_managers': {
            'EXAMPLE': {'ha': 'healthy', 'application_policy': {'APP': 'os_password_rule_observed'},
                        'web_registration': dict.fromkeys('abc', 'missing'),
                        'web_channels': {'WEB': 'missing'}, 'monitoring': {'a': {'state': 'unknown'}}}}}

    def test_preserve_and_never_authorize(self):
        q = module.classify(self.report(), ['EXAMPLE'])['queue_managers']['EXAMPLE']
        self.assertEqual(q['application'], 'preserve')
        self.assertEqual(q['web_review'], 'review_web_only_enrollment')
        self.assertFalse(q['deployment_authorized'])

    def test_unhealthy_and_partial(self):
        r = self.report()
        r['queue_managers']['EXAMPLE']['ha'] = 'degraded'
        self.assertEqual(module.classify(r, ['EXAMPLE'])['queue_managers']['EXAMPLE']['web_review'], 'review_ha_or_application')
        r['queue_managers']['EXAMPLE']['ha'] = 'healthy'
        r['queue_managers']['EXAMPLE']['web_registration']['a'] = 'present'
        self.assertEqual(module.classify(r, ['EXAMPLE'])['queue_managers']['EXAMPLE']['web_review'], 'review_partial_web')

    def test_incomplete_and_unknown_selection(self):
        r = self.report()
        with self.assertRaises(ValueError):
            module.classify(r, ['OTHER'])
        r['registries_complete'] = False
        with self.assertRaises(ValueError):
            module.classify(r, ['EXAMPLE'])

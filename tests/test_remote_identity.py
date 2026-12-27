import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
from remote_identity import resolve

class IdentityTests(unittest.TestCase):
    nodes = ['west-9', 'east-2', 'central-7']
    mapping = {'west-9': 'bridge_w', 'east-2': 'bridge_e', 'central-7': 'bridge_c'}

    def test_explicit_and_order_independent(self):
        self.assertEqual(resolve(self.nodes, self.mapping), self.mapping)
        self.assertEqual(resolve(reversed(self.nodes), self.mapping), self.mapping)

    def test_legacy_opt_in(self):
        self.assertEqual(resolve(self.nodes, legacy=True), dict(zip(sorted(self.nodes), ['mqrweb1','mqrweb2','mqrweb3'])))
        with self.assertRaises(ValueError): resolve(self.nodes)

    def test_invalid_maps(self):
        for mapping in ({}, dict(self.mapping, extra='extra'), dict(self.mapping, **{'west-9':'bridge_e'}), dict(self.mapping, **{'west-9':'root'}), dict(self.mapping, **{'west-9':'bad/name'})):
            with self.subTest(mapping=mapping), self.assertRaises(ValueError): resolve(self.nodes, mapping)

    def test_collision(self):
        with self.assertRaises(ValueError): resolve(self.nodes, self.mapping, occupied=['bridge_w'])

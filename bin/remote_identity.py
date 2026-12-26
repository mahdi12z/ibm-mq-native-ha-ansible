"""Shared remote identity contract; legacy mapping is explicit opt-in."""
import re
from collections.abc import Mapping

RESERVED = frozenset({'root', 'mqm', 'sudo', 'nobody', 'mqmetrics'})


def resolve(nodes, identities=None, *, legacy=False, occupied=()):
    names = set(nodes)
    if len(names) != 3 or any(not isinstance(n, str) or not n for n in names):
        raise ValueError('Exactly three named MQ nodes required')
    if identities is None and legacy:
        identities = {n: f'mqrweb{i}' for i, n in enumerate(sorted(names), 1)}
    if not isinstance(identities, Mapping) or set(identities) != names:
        raise ValueError('Exact remote identity mapping required')
    blocked = RESERVED | set(occupied)
    values = list(identities.values())
    if any(not isinstance(v, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,11}', v) or v in blocked for v in values):
        raise ValueError('Invalid or reserved remote identity')
    if len(set(values)) != len(values):
        raise ValueError('Duplicate remote identity')
    return {n: identities[n] for n in sorted(names)}


def configured(nodes, source, *, occupied=()):
    """Use one explicit inventory/base map, or the unchanged legacy contract."""
    if 'remote_admin_identities' in source:
        mapping = source['remote_admin_identities']
        if mapping is None:
            raise ValueError('Explicit remote identity mapping cannot be null')
        return resolve(nodes, mapping, occupied=occupied)
    return resolve(nodes, legacy=True, occupied=occupied)


def runtime(plan, *, allow_legacy_missing=False):
    """Reject runtime map drift; support policies written before the map existed."""
    base = plan['base']
    expected = configured(base['nodes'], base)
    key = 'remote_admin_identities'
    if allow_legacy_missing and key not in plan and key not in base:
        return expected
    if plan.get(key) != expected:
        raise ValueError('Runtime remote identity map differs from immutable plan')
    return expected

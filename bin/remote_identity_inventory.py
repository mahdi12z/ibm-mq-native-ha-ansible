#!/usr/bin/env python3
"""Read-only candidate identity contract; does not authorize deployment."""
import argparse
import json
from pathlib import Path
import yaml
from check_contract import validate
from remote_identity import resolve


def candidate(inventory, site, *, legacy=False, occupied=()):
    site = dict(site)
    present = 'remote_admin_identities' in site
    mapping = site.pop('remote_admin_identities', None)
    validate(inventory, site)
    if present and mapping is None:
        raise ValueError('Explicit identity map cannot be null')
    nodes = inventory['all']['children']['mq_nodes']['hosts']
    return resolve(nodes, mapping, legacy=legacy and not present, occupied=[*occupied, inventory["all"]["vars"]["ansible_user"]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', required=True, type=Path)
    parser.add_argument('--site-candidate', required=True, type=Path)
    parser.add_argument('--legacy', action='store_true')
    parser.add_argument('--occupied', action='append', default=[])
    args = parser.parse_args()
    try:
        result = candidate(yaml.safe_load((args.inventory / 'hosts.yml').read_text()),
                           yaml.safe_load(args.site_candidate.read_text()),
                           legacy=args.legacy, occupied=args.occupied)
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError) as exc:
        parser.exit(1, f'STOP: {exc}\n')
    print(json.dumps({'remote_admin_identities': result, 'deployment_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()

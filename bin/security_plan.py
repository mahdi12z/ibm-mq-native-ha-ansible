#!/usr/bin/env python3
"""Print public inventory-derived PKI plan; no credentials loaded."""
import argparse,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def plan(inventory,security=None):
    from prepare import plan as make_plan,readyaml
    inventory=Path(inventory)
    if security is None:
        raise ValueError('Explicit security input file required')
    return make_plan(readyaml(inventory/'hosts.yml'),readyaml(inventory/'group_vars/all/site.yml'),readyaml(security))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('inventory',type=Path);p.add_argument('security',type=Path);a=p.parse_args()
    print(json.dumps(plan(a.inventory,a.security),indent=2))

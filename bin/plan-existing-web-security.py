#!/usr/bin/env python3
"""Build a constrained external password-App Web security plan. No MQ writes."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import yaml



def attach_app_contract(plan, contract):
    if set(contract) != {'application_channel', 'application_users', 'authentication'}:
        raise ValueError('Invalid application contract')
    channel = contract['application_channel']
    users = contract['application_users']
    if (contract['authentication'] != 'os_password' or
        not isinstance(channel, str) or not re.fullmatch(r'[A-Z][A-Z0-9_.]{0,19}', channel) or
        channel == plan['config']['channel_name'] or
        not isinstance(users, list) or not users or len(set(users)) != len(users) or
        any(not isinstance(u, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,11}', u)
            or u in {'root', 'mqm'} for u in users)):
        raise ValueError('Unsupported or unsafe application contract')
    if set(users) & set(plan['remote_admin_identities'].values()):
        raise ValueError('Application and Web identities must be separate')
    return dict(plan, application_channel=channel, application_users=users,
                application_authentication='os_password')


def main():
    from existing_qm_web import prepare
    from bulk_qm import private_file
    from pki_policy import read
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', type=Path, required=True)
    parser.add_argument('--request', type=Path, required=True)
    parser.add_argument('--app-contract', type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    private_file(args.app_contract)
    request = yaml.safe_load(args.request.read_text())
    if (request.get('authorize_registration') is not True or
        request.get('web', {}).get('authorize_security_refresh') is not True):
        raise ValueError('Explicit registration and security approval required')
    result = prepare(args.inventory, args.request, 'plan')
    plan = result['existing_web_plan']
    contract = yaml.safe_load(args.app_contract.read_text())
    plan = attach_app_contract(plan, contract)
    # Password mapping does not use the client issuer, but the trust domains
    # must still be distinct. The CA config was validated by prepare().
    cfg = yaml.safe_load(Path(yaml.safe_load(args.request.read_text())['ca_config']).read_text())
    ca = read(Path(cfg['application_client']['certificate']))
    from cryptography.x509.oid import NameOID
    cn = ca.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    if len(cn) != 1:
        raise ValueError('Expected application client CA CN')
    plan['application_issuer'] = 'CN=' + cn[0].value
    print(json.dumps({'external_web_plan': plan, 'external_web_qms': result['existing_web_qms']}))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('STOP: external Web plan rejected (' + type(exc).__name__ + ')', file=sys.stderr)
        sys.exit(1)

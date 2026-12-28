#!/usr/bin/env python3
"""Derive the existing-CA Web request from an approved completed application plan."""
import argparse
import hashlib
import os
from pathlib import Path
from cryptography.x509.oid import NameOID
from add_qm_plan import load, require
from add_qm_app import validate_signed, client_dns
from add_qm_web import web_plan
from pki_policy import read, fingerprint
from bulk_qm import private_file, write_exact


def build(app_state, ca_config, vault, channel):
    p=load(app_state/'app-plan.json')
    validate_signed(p)
    ca=load(ca_config)
    remote=read(Path(ca['remote_admin']['certificate']))
    pin=fingerprint(remote)
    require(pin==ca['remote_admin']['sha256'],'Remote CA pin mismatch')
    require(p['base']['ca_sha256']==ca['replication']['sha256']
            and p['config']['server_ca_sha256']==ca['application_server']['sha256']
            and p['config']['client_ca_sha256']==ca['application_client']['sha256'],'Original CA drift')
    cn=remote.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    require(len(cn)==len(remote.subject)==1,'Expected simple remote issuer')
    require(channel!=p['config']['channel_name'],'Separate Web channel required')
    cfg={'authorize_web':True,'authorize_security_refresh':True,'channel_name':channel,
         'issuer_cn':cn[0].value,'remote_ca_sha256':pin,
         'server_ca_sha256':p['config']['server_ca_sha256'],'client_ca_sha256':p['config']['client_ca_sha256'],
         'node_server_sha256':{n:v['qm-application'] for n,v in p['pins'].items()},
         'node_client_sha256':{n:hashlib.sha256(('pending-csr:'+n).encode()).hexdigest() for n in p['base']['nodes']},
         'client_endpoints':client_dns(p['base'],p['config']),'vault_file':str(vault)}
    web_plan(p['base'],cfg)
    return cfg


def main():
    a=argparse.ArgumentParser(description=__doc__)
    for arg in ('app-state','ca-config','vault','output'):
        a.add_argument('--'+arg,type=Path,required=True)
    a.add_argument('--channel',required=True)
    a.add_argument('--approve',action='store_true')
    args=a.parse_args()
    os.umask(0o077)
    require(args.approve,'Explicit Web preparation approval required')
    for path in (args.app_state/'app-plan.json',args.ca_config,args.vault):
        private_file(path)
    cfg=build(args.app_state,args.ca_config,args.vault,args.channel)
    write_exact(args.output,cfg)


if __name__=='__main__':
    try: main()
    except Exception as exc: raise SystemExit('STOP: managed Web request rejected ('+type(exc).__name__+')')

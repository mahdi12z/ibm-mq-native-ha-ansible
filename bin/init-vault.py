#!/usr/bin/env python3
"""Generate a fresh environment's credentials directly into encrypted Ansible Vault."""
import argparse,getpass,os,secrets
from pathlib import Path
import yaml
from ansible.parsing.vault import VaultLib,VaultSecret
from prepare import plan,readyaml

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser();p.add_argument('inventory',type=Path);p.add_argument('security',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    i=readyaml(a.inventory/'hosts.yml');s=readyaml(a.inventory/'group_vars/all/site.yml');sec=readyaml(a.security);plan(i,s,sec)
    if a.output.exists() or a.output.is_symlink() or not a.output.is_absolute() or not a.output.parent.is_dir() or a.output.parent.stat().st_mode & 0o077:
        raise SystemExit('STOP: use a new absolute file in a private (0700) environment directory')
    pw=getpass.getpass('New Vault passphrase (20+ characters): ')
    if len(pw)<20 or pw!=getpass.getpass('Confirm Vault passphrase: '): raise SystemExit('STOP: passphrase mismatch or too short')
    nodes=i['all']['children']['mq_nodes']['hosts']
    values={'mqweb_account_passwords':{u['name']:secrets.token_urlsafe(32) for u in sec['web_accounts']},'mqweb_keystore_passwords':{n:secrets.token_urlsafe(36) for n in nodes},'mqweb_aes_keys':{n:secrets.token_hex(32) for n in nodes}}
    vault=VaultLib([('default',VaultSecret(pw.encode()))]);encrypted=vault.encrypt(yaml.safe_dump(values).encode())
    with a.output.open('xb') as f: f.write(encrypted)
    print('Encrypted Vault created (0600); no credentials displayed')
if __name__=='__main__': main()

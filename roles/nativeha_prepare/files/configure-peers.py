#!/usr/bin/env python3
"""Append exactly three NativeHAInstance stanzas, preserving generated local stanza.
Never overwrite an unexpected peer set. Stage 05 supplies the local TLS settings.
"""
import json, os, re, sys, tempfile
from pathlib import Path

def expected_peers(peers, local):
    if len(peers)!=3 or local not in peers:
        raise ValueError('Exactly three peers including local instance are required')
    for name,address in peers.items():
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,62}', name):
            raise ValueError('Invalid instance name')
        match=re.fullmatch(r'([A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?)\(([0-9]+)\)',address)
        if not match or not 1024<=int(match[2])<=65535:
            raise ValueError('Invalid DNS replication address or port')
        host=match[1]
        if len(host)>253 or any(not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?',label) for label in host.split('.')):
            raise ValueError('ReplicationAddress must be a valid DNS hostname')
        try:
            import ipaddress
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError('ReplicationAddress must use DNS, not an IP literal')
    if len(set(peers.values()))!=3:
        raise ValueError('Duplicate replication address')

def stanzas(text):
    parts=[]; current=None
    for line in text.splitlines():
        m=re.fullmatch(r'\s*([A-Za-z][A-Za-z0-9]*)\s*:\s*',line)
        if m:
            current=(m[1],{}); parts.append(current)
            continue
        if current and current[0] in ('NativeHAInstance','NativeHALocalInstance'):
            m=re.fullmatch(r'\s*([A-Za-z][A-Za-z0-9]*)\s*=\s*(.*?)\s*',line)
            if m:
                if m[1] in current[1]: raise ValueError('Duplicate Native HA attribute')
                current[1][m[1]]=m[2]
    return parts

def configure(path,local,peers):
    expected_peers(peers,local)
    path=Path(path)
    if path.is_symlink() or not path.is_file(): raise ValueError('Invalid qm.ini path')
    text=path.read_text(); parts=stanzas(text)
    locals_=[data for tag,data in parts if tag=='NativeHALocalInstance']
    if len(locals_)!=1 or locals_[0].get('Name')!=local:
        raise ValueError('Missing, duplicate or wrong local Native HA instance')
    existing=[data for tag,data in parts if tag=='NativeHAInstance']
    if existing:
        if len(existing)!=3 or any(set(d)!={'Name','ReplicationAddress'} for d in existing) or {d['Name']:d['ReplicationAddress'] for d in existing}!=peers:
            raise ValueError('Existing peers differ; no change made')
        return False
    backup=path.with_name(path.name+'.pre-fourvm-peers')
    if backup.exists(): raise ValueError('Backup already exists; review interrupted operation')
    # The role runs as mqm; restrict the backup and replacement to the original mode or stricter.
    fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as out: out.write(path.read_bytes())
    new=text.rstrip()+'\n\n'+''.join(f'NativeHAInstance:\n   Name={name}\n   ReplicationAddress={address}\n\n' for name,address in sorted(peers.items()))
    fd,tmp=tempfile.mkstemp(prefix='.qm.ini.',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as stream:
            stream.write(new); stream.flush(); os.fsync(stream.fileno())
        os.chmod(tmp,path.stat().st_mode & 0o660)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return True

if __name__=='__main__':
    try:
        changed=configure(sys.argv[1],sys.argv[2],json.loads(Path(sys.argv[3]).read_text()))
    except (ValueError,OSError) as exc:
        sys.exit('STOP: '+str(exc))
    print('PEERS ADDED' if changed else 'PEERS ALREADY MATCH')

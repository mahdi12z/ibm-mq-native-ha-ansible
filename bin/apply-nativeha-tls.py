#!/usr/bin/env python3
"""Pure qm.ini transformation for Stage 05B integration; does not touch files or start MQ."""
import re
from pathlib import PurePosixPath

def render(text,local,repo,label='qm-replication',cipher='ANY_TLS12'):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,62}',local): raise ValueError('Invalid local name')
    p=PurePosixPath(repo)
    if not p.is_absolute() or '..' in p.parts or not re.fullmatch(r'/[A-Za-z0-9_./-]+/keystore',repo): raise ValueError('Expected absolute extensionless CMS repository path')
    if not re.fullmatch(r'[a-z0-9-]{1,63}',label) or cipher!='ANY_TLS12': raise ValueError('Invalid label or cipher')
    lines=text.splitlines(keepends=True)
    heads=[(i,m.group(1)) for i,line in enumerate(lines) if (m:=re.fullmatch(r'\s*([A-Za-z][A-Za-z0-9]*)\s*:\s*',line))]
    local_heads=[i for i,t in heads if t=='NativeHALocalInstance']
    if len(local_heads)!=1: raise ValueError('Expected exactly one local Native HA stanza')
    start=local_heads[0]; end=next((i for i,t in heads if i>start),len(lines)); attrs={}
    for line in lines[start+1:end]:
        if m:=re.fullmatch(r'\s*([A-Za-z][A-Za-z0-9]*)\s*=\s*(.*?)\s*',line):
            key=m.group(1).lower()
            if key in attrs: raise ValueError('Duplicate local attribute')
            attrs[key]=m.group(2)
    if attrs.get('name')!=local: raise ValueError('Native HA local name mismatch')
    if any(k.startswith('group') for k in attrs): raise ValueError('CRR attributes outside scope')
    desired={'CipherSpec':cipher,'CertificateLabel':label,'KeyRepository':repo}
    if 'keyrepositorypassword' in attrs: raise ValueError('Unexpected explicit repository password; stash policy required')
    existing={k:attrs[k.lower()] for k in desired if k.lower() in attrs}
    if existing==desired: return text
    if existing: raise ValueError('Partial or conflicting TLS config; operator review required')
    nl='\r\n' if lines[start].endswith('\r\n') else '\n'
    insert=start+1
    if not lines[start].endswith(('\r','\n')): raise ValueError('Malformed local stanza')
    lines[insert:insert]=[f'   {k}={v}{nl}' for k,v in desired.items()]
    return ''.join(lines)
import sys, os, tempfile, shutil
from pathlib import Path
p=Path(sys.argv[1]); old=p.read_text(); new=render(old,sys.argv[2],sys.argv[3]);
if old!=new:
    backup=p.with_name('qm.ini.pre-fourvm-tls'); assert not backup.exists(); shutil.copy2(p,backup)
    fd,tmp=tempfile.mkstemp(dir=p.parent); os.close(fd); shutil.copy2(p,tmp); Path(tmp).write_text(new); os.replace(tmp,p)
print('TLS CONFIG VERIFIED')

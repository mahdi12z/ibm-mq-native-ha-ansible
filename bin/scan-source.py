#!/usr/bin/env python3
"""Conservative source-only scan; not a substitute for dedicated secret scanning."""
import re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
# Marker text alone is permitted, actual payloads are not.
patterns={
 'private-key':rb'-----BEGIN [A-Z ]*PRIVATE KEY-----\s+(?:[A-Za-z0-9+/=]{32,}|Proc-Type:)',
 'vault-payload':rb'\$ANSIBLE_VAULT;[^\r\n]*[\r\n]+\s*[0-9a-fA-F]{32,}',
 'github-token':rb'\b(?:ghp_|gho_|ghu_|ghs_|ghr_)[A-Za-z0-9]{30,}',
 'github-pat':rb'\bgithub_pat_[A-Za-z0-9_]{40,}',
 'aws-key':rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',
}
blocked={'.key','.pem','.crt','.csr','.p12','.pfx','.jks','.kdb','.sth','.rdb','.deb','.zip','.whl','.tgz','.tar','.gz'}
prohibited_dirs={'runtime','state','ca-private','client-private','bundle','packages','wheelhouse','secrets'}
bad=[]; count=0
for p in ROOT.rglob('*'):
    rel=p.relative_to(ROOT)
    if set(rel.parts)&{'.git','__pycache__','.venv','venv'}:continue
    if p.is_symlink(): bad.append((str(rel),'symlink'));continue
    if p.is_dir():continue
    if set(rel.parts)&prohibited_dirs or p.suffix.lower() in blocked or '.vault.' in p.name:bad.append((str(rel),'prohibited file'));continue
    count+=1
    data=p.read_bytes().replace(b'\\n',b'\n')
    for label,pat in patterns.items():
        if re.search(pat,data):bad.append((str(rel),label))
for path,label in bad:print('STOP:',label,path)
print(f'BASIC SOURCE SCAN: {"FAIL" if bad else "PASS"} ({count} files; manual review still required)')
sys.exit(bool(bad))

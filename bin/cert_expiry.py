#!/usr/bin/env python3
"""Read-only certificate notBefore/notAfter inventory. Never handles private keys."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import stat
import sys

from cryptography import x509


def inspect_certificates(paths, warn_days, *, now=None):
    if not (isinstance(paths,dict) and paths and type(warn_days) is int and 1 <= warn_days <= 3650):
        raise ValueError('Require public certificate inventory and positive warning window')
    now=datetime.now(timezone.utc) if now is None else now
    items={}
    for label,filename in sorted(paths.items()):
        if not (isinstance(label,str) and re.fullmatch(r'[A-Za-z0-9._-]{1,128}',label)
                and isinstance(filename,str)):
            raise ValueError('Invalid certificate label or file')
        path=Path(filename)
        if not path.is_absolute() or path.resolve()!=path:
            raise ValueError('Require canonical absolute public certificate path')
        st=path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o022 or not 1<=st.st_size<=1024*1024:
            raise ValueError('Require regular, protected public certificate bundle')
        data=path.read_bytes()
        # Reject any PEM object besides certificates; never print file contents.
        if not re.fullmatch(rb'(?:\s*-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----\s*)+',data):
            raise ValueError('Public PEM certificates only')
        certs=x509.load_pem_x509_certificates(data)
        earliest=min(c.not_valid_after_utc for c in certs)
        days=(earliest-now).days
        valid=all(c.not_valid_before_utc<=now<c.not_valid_after_utc for c in certs)
        status='invalid' if not valid else ('warning' if days<=warn_days else 'ok')
        items[label]={'status':status,'minimum_days_remaining':days,
                      'earliest_expiration_utc':earliest.isoformat(),'certificate_count':len(certs)}
    statuses={item['status'] for item in items.values()}
    status='invalid' if 'invalid' in statuses else ('warning' if 'warning' in statuses else 'ok')
    return {'status':status,'checked_at_utc':now.isoformat(),'items':items,'rotation_performed':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path,help='private YAML mapping of safe labels to absolute public PEM file paths')
    parser.add_argument('--warn-days',type=int,required=True)
    a=parser.parse_args()
    from add_qm_plan import load
    report=inspect_certificates(load(a.manifest),a.warn_days)
    print(json.dumps(report,indent=2,sort_keys=True))
    return {'ok':0,'warning':1,'invalid':2}[report['status']]


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError,OSError,TypeError):
        sys.exit('STOP: invalid public certificate inventory or unreadable certificate')

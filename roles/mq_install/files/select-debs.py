#!/usr/bin/env python3
"""Select only the reviewed MQ packages; validate their package metadata."""
import json, sys, subprocess
from pathlib import Path
REQUIRED=('ibmmq-runtime','ibmmq-server','ibmmq-java','ibmmq-jre','ibmmq-gskit','ibmmq-web','ibmmq-sdk','ibmmq-client','ibmmq-samples')

def select(folder, version):
    selected={}
    for path in sorted(Path(folder).glob('*.deb')):
        if not path.is_file() or path.is_symlink():
            raise ValueError('Unexpected DEB path')
        def field(name):
            return subprocess.check_output(['dpkg-deb','-f',str(path),name],text=True).strip()
        name=field('Package')
        if name not in REQUIRED:
            continue
        ver=field('Version')
        if name in selected or not (ver==version or ver.startswith(version+'-')) or field('Architecture') not in ('amd64','all'):
            raise ValueError('Duplicate or mismatched package: '+name)
        selected[name]=str(path.resolve())
    missing=set(REQUIRED)-set(selected)
    if missing:
        raise ValueError('Missing package(s): '+', '.join(sorted(missing)))
    return [selected[name] for name in REQUIRED]

if __name__=='__main__':
    try:
        print(json.dumps(select(sys.argv[1],sys.argv[2])))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit('STOP: '+str(exc))

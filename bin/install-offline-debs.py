#!/usr/bin/env python3
"""Install package roots from a verified private local APT index. No network sources."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

def run(args, *, check=True):
    return subprocess.run(args, check=check, text=True, capture_output=True,
                          env={**os.environ,'LC_ALL':'C','DEBIAN_FRONTEND':'noninteractive'})

def installed(name):
    result = run(['dpkg-query','-W','-f=\x24{db:Status-Status}',name],check=False)
    return result.returncode == 0 and result.stdout == 'installed'

def index_bundle(root):
    records=[]
    for archive in sorted(root.glob('*.deb')):
        if archive.is_symlink() or not archive.is_file() or not re.fullmatch(r'[A-Za-z0-9_.+~%-]+\.deb',archive.name):
            raise ValueError('Unsafe archive name')
        fields=run(['dpkg-deb','-f',str(archive)]).stdout.rstrip()
        with archive.open('rb') as f:
            digest=hashlib.file_digest(f,'sha256').hexdigest()
        records.append(f'{fields}\nFilename: ./{archive.name}\nSize: {archive.stat().st_size}\nSHA256: {digest}\n')
    if not records:
        raise ValueError('Empty offline repository')
    (root/'Packages').write_text('\n'.join(records)+'\n')

def validate_plan(output):
    for line in output.splitlines():
        if line.startswith(('Remv ','Purg ')) or 'DOWNGRADED' in line:
            raise ValueError('APT plan contains a removal or downgrade')
        match=re.match(r'^Inst \S+ \[([^\]]+)\] \((\S+)',line)
        if match and run(['dpkg','--compare-versions',match[2],'lt',match[1]],check=False).returncode == 0:
            raise ValueError('APT plan contains a downgrade')
    return any(line.startswith(('Inst ','Conf ')) for line in output.splitlines())

def main(root, requested):
    if not root.is_absolute() or not root.is_dir() or root.is_symlink() or not requested:
        raise ValueError('Expected private staging directory and package roots')
    if run(['dpkg','--audit']).stdout.strip():
        raise ValueError('Unfinished dpkg transaction: repair explicitly before retry')
    roots=[]
    for item in requested:
        if item.startswith('/'):
            p=Path(item)
            if not p.is_file() or p.is_symlink() or p.suffix != '.deb':
                raise ValueError('Invalid approved local media package')
            roots.append(item)
        elif re.fullmatch(r'[a-z0-9][a-z0-9+.-]*',item):
            if not installed(item): roots.append(item)
        else:
            raise ValueError('Invalid package root')
    if not roots:
        run(['apt-get','-s','--no-remove','check'])
        print('OFFLINE_APT_UNCHANGED')
        return
    index_bundle(root)
    (root/'lists'/'partial').mkdir(parents=True)
    (root/'archives'/'partial').mkdir(parents=True)
    (root/'empty').mkdir()
    # trusted=yes applies only to this private, digest-verified local index.
    (root/'offline.list').write_text(f'deb [trusted=yes] file:{root} ./\n')
    apt=['apt-get','-o',f'Dir::Etc::sourcelist={root}/offline.list','-o',f'Dir::Etc::sourceparts={root}/empty',
         '-o',f'Dir::State::lists={root}/lists','-o',f'Dir::Cache::archives={root}/archives',
         '-o','Dir::Cache::pkgcache=','-o','Dir::Cache::srcpkgcache=',
         '-o','APT::Sandbox::User=root','-o','Acquire::Retries=0','-o','APT::Get::List-Cleanup=0']
    run(apt+['-o','APT::Update::Error-Mode=any','update'])
    flags=['--no-remove','--no-install-recommends','install',*roots]
    sim=run(apt+['-s']+flags)
    if validate_plan(sim.stdout):
        run(apt+['-y']+flags)
        print('OFFLINE_APT_CHANGED')
    else:
        print('OFFLINE_APT_UNCHANGED')
    run(apt+['-s','--no-remove','check'])

if __name__=='__main__':
    try: main(Path(sys.argv[1]),sys.argv[2:])
    except subprocess.CalledProcessError as e:
        print(e.stdout or '',file=sys.stderr)
        print(e.stderr or '',file=sys.stderr)
        sys.exit('STOP: offline APT command failed')
    except (OSError,ValueError,IndexError) as e:
        sys.exit('STOP: '+str(e))

#!/usr/bin/env python3
"""Read-only admission of dedicated NGINX; refuse unrelated configuration."""
import hashlib
from pathlib import Path
import subprocess
import sys

def require(ok,msg):
    if not ok: raise ValueError(msg)
def run(*args,check=True):
    return subprocess.run(args,capture_output=True,text=True,check=check,timeout=60)
def main(port):
    require(port.isdigit() and 1<=int(port)<=65535,'Invalid frontend port')
    require(not run('dpkg','--audit').stdout.strip(),'Unfinished dpkg transaction')
    policy=Path('/usr/sbin/policy-rc.d')
    require(not policy.exists() and not policy.is_symlink(),'Existing service-start policy: operator review required')
    nginx=Path('/usr/sbin/nginx')
    installed=nginx.is_file()
    base=Path('/etc/nginx')
    require(not base.is_symlink(),'Unexpected NGINX config symlink')
    if base.exists():
        require(installed,'NGINX config exists without an installed binary')
        main=base/'nginx.conf'
        require(main.is_file() and not main.is_symlink(),'Missing package nginx.conf')
        conffiles=run('dpkg-query','-W','-f=\x24{Conffiles}','nginx-common').stdout
        known=[line.split()[1] for line in conffiles.splitlines()
               if len(line.split())>=2 and line.split()[0]==str(main)]
        require(len(known)==1 and hashlib.md5(main.read_bytes()).hexdigest()==known[0],
                'Global NGINX config differs from the package: review manually')
        for directory in (base/'conf.d',base/'sites-enabled'):
            if directory.exists():
                require(directory.is_dir() and not directory.is_symlink(),'Unexpected NGINX directory')
                for item in directory.iterdir():
                    if directory.name=='sites-enabled':
                        require(item.name=='default' and item.is_symlink() and item.resolve()==base/'sites-available/default',
                                'Foreign enabled NGINX site')
                    else:
                        require(item.name=='fourvm-mqweb.conf' and item.is_file() and not item.is_symlink()
                                and item.read_text().startswith('# Dedicated mqweb HTTPS proxy.'),
                                'Foreign NGINX virtual host')
    for line in run('ss','-H','-lntp').stdout.splitlines():
        p=line.split()[3].rsplit(':',1)[-1]
        if p in {'80',port}:
            require(installed and '"nginx"' in line and ('users:' in line),'Conflicting reserved TCP port')
    print('DEDICATED NGINX RECOVERY CHECK: PASS')
if __name__=='__main__':
    try: main(sys.argv[1])
    except (ValueError,OSError,subprocess.SubprocessError,IndexError) as e:
        sys.exit('STOP: '+str(e))

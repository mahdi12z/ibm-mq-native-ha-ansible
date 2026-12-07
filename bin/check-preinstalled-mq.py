#!/usr/bin/env python3
"""Read-only admission of exact package-only MQ; never adopt an existing QM."""
import argparse
import grp
import pathlib
import pwd
import re
import subprocess
import sys

REQUIRED = {'ibmmq-' + n for n in ('runtime','server','java','jre','gskit','web','sdk','client','samples')}
BASE = {'acl','openssl','python3','python3-apt','ca-certificates'}
MQ = '/opt/mqm/bin/'

def require(ok, message):
    if not ok:
        raise ValueError(message)

def run(*args):
    result = subprocess.run(args, text=True, capture_output=True, timeout=60)
    require(result.returncode == 0, 'Command failed: ' + args[0])
    return result.stdout.strip()

def field(text, label):
    return re.findall(r'^[ \t]*' + re.escape(label) + r':[ \t]*([^\r\n]+)', text, re.M)

def check(version, ports):
    require(re.fullmatch(r'10\.0\.\d+\.\d+', version), 'Unsupported version')
    require(all(p.isdigit() and 1 <= int(p) <= 65535 for p in ports), 'Invalid ports')
    require(not run('dpkg','--audit'), 'dpkg reports unfinished package transactions')
    run('apt-get','-s','--no-remove','check')
    installed = {}
    for line in run('dpkg-query','-W','-f=\x24{Package}\t\x24{db:Status-Status}\t\x24{Version}\t\x24{Architecture}\n','ibmmq-*').splitlines():
        n, status, ver, arch = line.split('\t')
        require(n not in installed and status == 'installed', 'Unexpected or unfinished MQ package: '+n)
        require((ver == version or ver.startswith(version+'-')) and arch in ('amd64','all'), 'MQ package version/architecture mismatch: '+n)
        installed[n] = ver
    require(set(installed) == REQUIRED, 'MQ package set differs from approved set')
    user = pwd.getpwnam('mqm')
    require(user.pw_gid == grp.getgrnam('mqm').gr_gid, 'Unexpected mqm primary group')
    for path in ('/opt/mqm','/var/mqm','/etc/opt/mqm'):
        p = pathlib.Path(path)
        require(p.is_dir() and not p.is_symlink(), 'Unexpected installation directory: '+path)
    info = run(MQ+'dspmqinst')
    require(field(info,'InstName') == ['Installation1'] and field(info,'InstPath') == ['/opt/mqm'], 'Multiple or unexpected MQ installations')
    details = run(MQ+'dspmqver')
    require(field(details,'Version') == [version] and field(details,'LicenseType') == ['Developer'], 'MQ version or license mismatch')
    require(field(details,'Primary') in (['No'],['Yes']), 'Unrecognized primary installation')
    require(not run('runuser','-u','mqm','--',MQ+'dspmq','-o','status'), 'A queue manager is already registered')
    run('runuser','-u','mqm','--',MQ+'runmqktool','-help')
    for name in ('qmgrs','log'):
        p = pathlib.Path('/var/mqm') / name
        if p.exists() or p.is_symlink():
            require(p.is_dir() and not p.is_symlink(), 'Unexpected MQ data path: '+name)
            require(all(x.name == '@SYSTEM' and x.is_dir() and not x.is_symlink() for x in p.iterdir()), 'Existing queue-manager data in '+name)
    ini = pathlib.Path('/var/mqm/mqs.ini')
    if ini.exists() or ini.is_symlink():
        require(ini.is_file() and not ini.is_symlink(), 'Unexpected mqs.ini')
        require(not re.search(r'^\s*QueueManager\s*:',ini.read_text(),re.M|re.I), 'Queue manager stanza already exists')
    for name in ('/etc/systemd/system/mqmonitor@.service','/etc/systemd/system/mqweb.service','/var/tmp/fourvm-ubuntu-debs','/var/mqm/web/installations/Installation1/servers/mqweb/fourvm-security','/var/mqm/web/installations/Installation1/servers/mqweb/workarea','/var/mqm/web/installations/Installation1/remoteqmgrs.json'):
        p = pathlib.Path(name)
        require(not p.exists() and not p.is_symlink(), 'Prior deployment/runtime artifact: '+name)
    ps = subprocess.run(['pgrep','-u','mqm'],capture_output=True,timeout=30)
    require(ps.returncode == 1, 'MQ user has running processes or process inspection failed')
    for line in run('ss','-H','-lnt').splitlines():
        require(line.split()[3].rsplit(':',1)[-1] not in ports, 'Reserved TCP port is in use')
    print('PREINSTALLED MQ PACKAGE-ONLY CHECK: PASS')

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('version')
    p.add_argument('ports')
    a = p.parse_args()
    try:
        check(a.version,set(a.ports.split(',')))
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as e:
        sys.exit('STOP: preinstalled MQ cannot be adopted: '+str(e))

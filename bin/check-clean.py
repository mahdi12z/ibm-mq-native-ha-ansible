#!/usr/bin/env python3
import argparse, pathlib, subprocess, re, json, sys
p=argparse.ArgumentParser(); p.add_argument('kind',choices=['mq','nginx']); p.add_argument('ports'); p.add_argument('--require-clean',action='store_true'); p.add_argument('--frontend-staged',action='store_true'); a=p.parse_args()
paths=['/opt/mqm','/var/mqm','/etc/opt/mqm','/etc/systemd/system/mqmonitor@.service','/etc/systemd/system/mqweb.service'] if a.kind=='mq' else ['/etc/nginx','/etc/systemd/system/nginx.service']
paths += ['/var/tmp/fourvm-ubuntu-debs']
if a.kind=='nginx':
    paths += ['/usr/sbin/policy-rc.d']
    if not a.frontend_staged: paths += ['/etc/fourvm-nginx-tls']
issues=[x for x in paths if pathlib.Path(x).exists() or pathlib.Path(x).is_symlink()]
q=subprocess.run(['dpkg-query','-W','-f=${Package}\t${db:Status-Status}\n','ibmmq-*' if a.kind=='mq' else 'nginx*'],capture_output=True,text=True)
issues += [l for l in q.stdout.splitlines() if '\tinstalled' in l]
ports=set(a.ports.split(',')); lines=subprocess.check_output(['ss','-H','-lnt'],text=True).splitlines(); issues += ['LISTENER '+l.split()[3] for l in lines if l.split()[3].rsplit(':',1)[-1] in ports]
print(json.dumps({'clean':not issues,'existing':issues})); sys.exit(1 if issues and a.require_clean else 0)

#!/usr/bin/env python3
"""Controller HTTPS and DNS acceptance; separate frontend and backend roots."""
import argparse, socket, subprocess, sys
from pathlib import Path
import yaml
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bin'))
from check_contract import validate
GOOD={'200','301','302','303','307','308','401'}
def run(c):
    try: return subprocess.run(c,capture_output=True,text=True,timeout=25)
    except subprocess.TimeoutExpired: return subprocess.CompletedProcess(c,124,'','')
def probe(name,ip,port,ca,extra=(),direct=False):
    return run(['curl','--noproxy','*','--cacert',str(ca),'--connect-timeout','5','--max-time','20','-sS','-o','/dev/null','-w','%{http_code}',*(['--resolve',f'{name}:{port}:{ip}'] if not direct else []),*extra,f'https://{name}:{port}/ibmmq/console/'])
def main():
    p=argparse.ArgumentParser();p.add_argument('inventory',type=Path);p.add_argument('state',type=Path);p.add_argument('--frontend-only',action='store_true');p.add_argument('--require-dns',action='store_true');a=p.parse_args()
    inv=yaml.safe_load((a.inventory/'hosts.yml').read_text());s=yaml.safe_load((a.inventory/'group_vars/all/site.yml').read_text());validate(inv,s)
    groups=inv['all']['children']; ip=next(iter(groups['nginx_nodes']['hosts'].values()))['ansible_host'];name=s['nginx_public_fqdn'];port=s['nginx_https_port'];ca=a.state/'bundle/ca/web-frontend.crt';back=a.state/'bundle/ca/web-backend.crt'
    results=[]
    def report(label,ok):
        results.append(ok);print(f'{label}: {"PASS" if ok else "FAIL"}',flush=True)
    if not ca.is_file(): raise SystemExit('STOP: frontend public root missing')
    r=probe(name,ip,port,ca);report('FRONTEND_VERIFIED_HTTPS',r.returncode==0 and r.stdout in GOOD)
    if r.returncode or r.stdout not in GOOD:
        print('FRONTEND_DIAGNOSTIC: curl_rc='+str(r.returncode)+' HTTP='+r.stdout.strip())
        if r.stderr: print(r.stderr.strip())
    if a.frontend_only:return 0 if all(results) else 1
    r=probe(name,ip,port,ca,['-H','Host: invalid.example.invalid']);report('WRONG_HOST_REJECTED',r.returncode==0 and r.stdout=='421')
    # Negative only: no CA verification to isolate handshake/Host enforcement.
    r=probe(ip,ip,port,ca,['--insecure'],direct=True);report('IP_REJECTED',r.stdout=='421' or (r.returncode in (35,56) and r.stdout=='000'))
    wrong='invalid.example.invalid';r=probe(wrong,ip,port,ca,['--insecure']);report('WRONG_SNI_REJECTED',r.stdout=='421' or (r.returncode in (35,56) and r.stdout=='000'))
    try: ips={x[4][0] for x in socket.getaddrinfo(name,port,socket.AF_INET)}
    except socket.gaierror: ips=set()
    print('DNS_IPV4:', 'PASS' if ips=={ip} else 'FAIL')
    if ips!={ip}: print('DNS_EXPECTED='+ip+' DNS_OBSERVED='+(','.join(sorted(ips)) or 'unresolved'))
    if a.require_dns:
        report('DNS_MATCH',ips=={ip});r=probe(name,ip,port,ca,direct=True);report('DNS_HTTPS',r.returncode==0 and r.stdout in GOOD)
        if r.returncode or r.stdout not in GOOD:
            print('DNS_HTTPS_DIAGNOSTIC: curl_rc='+str(r.returncode)+' HTTP='+r.stdout.strip())
            if r.stderr: print(r.stderr.strip())
    print('Backend checks run from NGINX via acceptance/web.yml (not controller network).')
    return 0 if all(results) else 1
if __name__=='__main__':raise SystemExit(main())

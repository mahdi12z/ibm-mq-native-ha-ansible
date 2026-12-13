#!/usr/bin/env python3
"""Isolated lab client only. No queue messages written or consumed. Temporary client-only CMS."""
import argparse, json, os, pwd, re, subprocess, tempfile, pathlib, shutil, sys
P=U=BIN=SAMPLE=QM=QUEUE=None
ENV={k:v for k,v in os.environ.items() if not k.startswith('MQ') and k not in ('LD_PRELOAD','LD_LIBRARY_PATH')}
def run(args,env=None,data=None):
    return subprocess.run(['runuser','-u',U,'--','/bin/bash','-c','umask 077; source "$1" -s >/dev/null && shift && exec "$@"','mq',BIN+'setmqenv',*map(str,args)],env=env or ENV,input=data,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90)
def require(cond,msg):
    if not cond: raise ValueError(msg)
def cms(*args):
    r=run([BIN+'runmqakm',*args]); require(r.returncode==0,'Temporary CMS operation failed; vendor output suppressed')
def classify(s):
    match=re.search(r'(MQCONNX?|MQOPEN)\s+ended\s+with\s+reason\s+code\s+(\d+)',s,re.I)
    if match: return match[1].upper(),int(match[2])
    if 'sample amqsput0 end' in s.lower() and 'reason code' not in s.lower(): return 'OPEN_OK',0
    return 'UNKNOWN',-1
def probe(name,ccdt,key,label,queue,expected):
    env=ENV.copy();env.update(MQCCDTURL='file://'+str(ccdt),MQSSLKEYR=str(key))
    if label: env['MQCERTLABL']=label
    r=run([SAMPLE,queue,QM],env,'\n')
    stage,code=classify(r.stdout+'\n'+r.stderr)
    status='PASS' if (stage,code) in expected else 'FAIL_OR_INCONCLUSIVE'
    print(f'{name}: {status}; STAGE={stage} MQRC={code} PROCESS_RC={r.returncode}',flush=True)
    return status=='PASS'
def main():
    global P,U,BIN,SAMPLE,QM,QUEUE
    parser=argparse.ArgumentParser();parser.add_argument('--repo',type=pathlib.Path,required=True);parser.add_argument('--user',required=True);parser.add_argument('--certificate-label', help='Local MQ key repository label, defaults to --user');parser.add_argument('--qm',required=True);parser.add_argument('--queue',required=True);parser.add_argument('--mq-install-path',type=pathlib.Path,default=pathlib.Path('/opt/mqm'));parser.add_argument('--isolated-lab',action='store_true',required=True);args=parser.parse_args()
    P,U,QM,QUEUE=args.repo,args.user,args.qm,args.queue;BIN=str(args.mq_install_path/'bin')+'/';SAMPLE=str(args.mq_install_path/'samp/bin/amqsputc')
    require(os.geteuid()==0 and P.is_absolute() and args.mq_install_path.is_absolute(),'Run on approved client as root with absolute paths')
    require(re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',U) and U not in ('root','mqm') and re.fullmatch(r'[A-Z][A-Z0-9_]{0,47}',QM) and re.fullmatch(r'[A-Z][A-Z0-9.]{0,47}',QUEUE) and not QUEUE.startswith('SYSTEM.'),'Invalid input')
    certificate_label = args.certificate_label if args.certificate_label is not None else U
    require(re.fullmatch(r'[A-Za-z0-9._-]{1,64}', certificate_label), 'Invalid certificate label')
    require(P.is_dir() and not P.is_symlink(),'Missing client repo')
    require(all((P/f).is_file() for f in ('ccdt.json','keystore.kdb','keystore.sth','server-ca.crt')),'Missing client files')
    user=pwd.getpwnam(U)
    groups = set(subprocess.check_output(['id', '-nG', U], text=True).split())
    require(user.pw_uid != 0 and not groups.intersection({'mqm', 'root', 'sudo'}), 'Client must not be privileged')
    original=json.loads((P/'ccdt.json').read_text()); ch=original['channel']; require(len(ch)==1 and ch[0]['name']=='FOURVM.APP.SVRCONN','Unexpected CCDT')
    results=[]
    with tempfile.TemporaryDirectory(prefix='fourvm-security-',dir='/var/tmp') as name:
        t=pathlib.Path(name);os.chown(t,user.pw_uid,user.pw_gid);t.chmod(0o700)
        cross=json.loads(json.dumps(original));cross['channel'][0]['name']='FOURVM.WEB.SVRCONN';(t/'cross.json').write_text(json.dumps(cross));os.chown(t/'cross.json',user.pw_uid,user.pw_gid);(t/'cross.json').chmod(0o600)
        base=(P/'ccdt.json',P/'keystore',certificate_label)
        require(probe('BASELINE_OPEN',*base,QUEUE,{('OPEN_OK',0)}),'Positive control failed; no negative claims')
        # A nonprivileged client must be refused at MQOPEN on the administrative command queue.
        results.append(probe('OAM_ADMIN_QUEUE_DENIED',*base,'SYSTEM.ADMIN.COMMAND.QUEUE',{('MQOPEN',2035)}))
        denials={('MQCONN',2035),('MQCONNX',2035)}
        results.append(probe('APP_CERT_ON_WEB_CHANNEL',t/'cross.json',P/'keystore',certificate_label,QUEUE,denials))
        for n in ('trustonly','untrusted'):
            db=t/(n+'.kdb');cms('-keydb','-create','-db',db,'-type','cms','-genpw','-stash');cms('-cert','-add','-db',db,'-stashed','-label','server-ca','-file',P/'server-ca.crt','-format','ascii')
            if n=='untrusted': cms('-cert','-create','-db',db,'-stashed','-label',U,'-dn','CN='+U,'-size','2048','-sig_alg','SHA256WithRSA')
            # 2059/2397 alone cannot prove the server rejected the cert. Report denial, require server log corroboration.
            tlsdenials={(x,y) for x in ('MQCONN','MQCONNX') for y in (2035,2059,2397)}
            results.append(probe(n.upper()+'_CONNECTION_DENIED',P/'ccdt.json',t/n,U if n=='untrusted' else None,QUEUE,tlsdenials))
        results.append(probe('POST_TEST_BASELINE_OPEN',*base,QUEUE,{('OPEN_OK',0)}))
    print('CLIENT_NEGATIVE_RESULTS:', 'EXPECTED_DENIALS; CORRELATE SERVER TLS LOGS' if all(results) else 'REVIEW_REQUIRED')
    return 0 if all(results) else 2
if __name__=='__main__':
    try: sys.exit(main())
    except (ValueError,OSError,subprocess.SubprocessError) as e: sys.exit('STOP: '+str(e))

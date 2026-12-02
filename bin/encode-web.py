import base64, hashlib, json, os, re, subprocess, sys
from pathlib import Path
os.umask(0o077)
d=Path(sys.argv[1]); mq=Path(sys.argv[2]); key=base64.b64encode(hashlib.sha256(os.environ.pop('FOURVM_AES').encode()).digest()).decode(); values=json.loads(os.environ.pop('FOURVM_WEB_SECRETS'))
with (d/'mqweb-aes.xml').open('x') as f: f.write(f'<server><variable name="wlp.aes.encryption.key" value="{key}"/></server>\n')
encoded={}; env=dict(os.environ,JAVA_HOME=str(mq/'java/jre64'))
for name,pw in values.items():
    p=subprocess.run([str(mq/'web/bin/securityUtility'),'encode','--encoding=aes',f'--aesConfigFile={d}/mqweb-aes.xml'],input=pw+'\n'+pw+'\n',text=True,capture_output=True,env=env,timeout=60)
    lines=re.findall(r'\{aes\}[A-Za-z0-9+/=]+',p.stdout)
    if p.returncode or len(set(lines))!=1: sys.exit('STOP: Liberty stdin AES encode failed; no credential output')
    encoded[name]=lines[0]
print(json.dumps(encoded))

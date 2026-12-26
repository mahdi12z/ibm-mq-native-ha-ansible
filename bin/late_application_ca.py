#!/usr/bin/env python3
"""Provision lab application CA and freeze an unapproved late enrollment."""
import argparse
import json
import os
import tempfile
from pathlib import Path
from add_qm_plan import load, require
from add_qm_app import application_plan
from bulk_qm import private_file
from late_application_plan import candidate, freeze
from provision_add_qm_application_ca import provision
from sign_add_qm import publish_noreplace, secure_file, fsync_directory


def prepare(batch, qm, template, ca_dir, output, days):
    private_file(template)
    cfg = load(template)
    require(isinstance(cfg, dict) and cfg.get('authorize_application') is False, 'Unapproved template required')
    require(not {'server_ca_sha256','client_ca_sha256'} & cfg.keys(), 'Template must omit CA pins')
    # Validate all application fields and immutable batch evidence before generating keys.
    provisional = dict(cfg, server_ca_sha256='0'*64, client_ca_sha256='1'*64)
    p = candidate(batch, qm, provisional)
    site = load(batch/qm/'inventory/group_vars/all/site.yml')
    require(site.get('mq_license_profile') == 'developer_lab', 'Lab CA only')
    require(output.is_absolute() and output.resolve() == output, 'Absolute safe output required')
    from add_qm_app import private_dir
    private_dir(output.parent)
    require(output != template and output != ca_dir and ca_dir not in output.parents, 'Unsafe output')
    pins = provision(p['base'], ca_dir, days)
    final = dict(cfg, **pins)
    frozen = freeze(batch, qm, final)
    if output.exists() or output.is_symlink():
        require(load(secure_file(output)) == final, 'Candidate output drift')
    else:
        fd, tmp = tempfile.mkstemp(prefix=".application-", dir=output.parent)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(final, f, sort_keys=True, indent=2); f.flush(); os.fsync(f.fileno())
            publish_noreplace(Path(tmp), output)
            fsync_directory(output.parent)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
    return {'fingerprint': frozen['fingerprint'], **pins, 'authorize_application': False}


def main():
    a = argparse.ArgumentParser(description=__doc__)
    for n in ('batch','template','ca-dir','output'): a.add_argument('--'+n,type=Path,required=True)
    a.add_argument('--qm',required=True)
    a.add_argument('--days',type=int,required=True)
    a.add_argument('--authorize-lab-ca',action='store_true',required=True)
    x=a.parse_args()
    print(json.dumps(prepare(x.batch,x.qm,x.template,x.ca_dir,x.output,x.days),indent=2,sort_keys=True))

if __name__=='__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: '+str(exc))

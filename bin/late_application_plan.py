#!/usr/bin/env python3
"""Freeze a late application enrollment candidate without changing the bulk journal."""
import argparse
import json
import os
from pathlib import Path
from add_qm_plan import load, plan, require, verify_certificates
from add_qm_app import application_plan
from bulk_qm import private_dir, private_file, read_progress, step_name
from sign_add_qm import secure_file, write_new, fsync_directory, publish_noreplace
import tempfile


def candidate(batch, name, config):
    private_dir(batch)
    result = load(secure_file(batch/'plan.json'))
    require(result['state_dir'] == str(batch), 'Batch path mismatch')
    require(all(v == 'complete' for v in read_progress(result).values()), 'Batch not complete')
    matches = [s for s in result['steps'] if step_name(s) == name]
    require(len(matches) == 1, 'Unknown or duplicate QM')
    step = matches[0]
    require('application_config' not in step, 'Application already defined in original plan')
    inv = Path(step['inventory_path']); req = Path(step['request_path'])
    require(inv == batch/name/'inventory' and req == batch/name/'request.yml', 'Unexpected snapshot path')
    for path in (inv/'hosts.yml', inv/'group_vars/all/site.yml', req): private_file(path)
    require(load(inv/'hosts.yml') == result['inventory'] and load(inv/'group_vars/all/site.yml') == step['site'] and load(req) == step['request'], 'Snapshot drift')
    base = plan(result['inventory'], step['site'], step['request'])
    require(step['fingerprint'] == base['fingerprint'] and step['request']['authorize_add'] is True, 'Add approval mismatch')
    require(load(secure_file(Path(base['state_dir'])/'add-plan.json')) == base, 'Add checkpoint mismatch')
    verify_certificates(base)
    require(config.get('authorize_application') is False, 'Candidate must not authorize activation')
    return application_plan(base, config)


def freeze(batch, name, config):
    p = candidate(batch, name, config)
    out = batch/'late-application-plans'
    private_dir(out, create=True)
    target = out/(name+'.json')
    if target.exists() or target.is_symlink():
        require(load(secure_file(target)) == p, 'Existing enrollment differs')
        return p
    fd, tmp = tempfile.mkstemp(prefix='.candidate-', dir=out)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(p, f, sort_keys=True, indent=2); f.flush(); os.fsync(f.fileno())
        publish_noreplace(Path(tmp), target)
        fsync_directory(out)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', type=Path, required=True)
    parser.add_argument('--qm', required=True)
    parser.add_argument('--application', type=Path, required=True)
    a = parser.parse_args()
    private_file(a.application)
    print(json.dumps(freeze(a.batch, a.qm, load(a.application)), indent=2, sort_keys=True))

if __name__ == '__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: '+str(exc))

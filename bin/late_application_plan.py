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


def revision_directory(batch, name, fingerprint):
    import re
    require(isinstance(name, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", name),
            "Invalid QM revision name")
    require(isinstance(fingerprint, str) and re.fullmatch(r"[a-f0-9]{64}", fingerprint),
            "Invalid revision fingerprint")
    return batch / 'late-application-revisions' / name / fingerprint


def freeze_revision(batch, name, config):
    """Publish a new candidate without replacing any frozen plan or checkpoint."""
    p = candidate(batch, name, config)
    original = load(secure_file(batch/'late-application-plans'/(name+'.json')))
    require(original['base'] == p['base'], 'Original base differs')
    original_config = dict(original['config'], authorize_application=False)
    require(application_plan(p['base'], original_config) == original,
            'Original application plan invalid')
    require({k:v for k,v in original['config'].items()
             if k not in {'authentication','reuse_existing_users'}} ==
            {k:v for k,v in p['config'].items()
             if k not in {'authentication','reuse_existing_users'}},
            'Revision may change only authentication and explicit identity reuse')
    require(p['config'].get('authentication') == 'os_password' and
            p['fingerprint'] != original['fingerprint'], 'Expected a new password-mode revision')
    require(not Path(p['state_dir']).exists() and not Path(p['state_dir']).is_symlink(),
            'Application state already exists; separate migration required')
    old_checkpoints = batch/'late-application-plans'/name
    require(not old_checkpoints.exists() and not old_checkpoints.is_symlink(),
            'Original enrollment has checkpoints; separate migration required')
    directory = revision_directory(batch, name, p['fingerprint'])
    for parent in (directory.parent.parent, directory.parent, directory):
        private_dir(parent, create=True)
    target = directory/'plan.json'
    if target.exists() or target.is_symlink():
        require(load(secure_file(target)) == p, 'Existing revision differs')
        return p
    fd, tmp = tempfile.mkstemp(prefix='.revision-', dir=directory)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(p, f, sort_keys=True, indent=2); f.flush(); os.fsync(f.fileno())
        publish_noreplace(Path(tmp), target)
        fsync_directory(directory)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', type=Path, required=True)
    parser.add_argument('--qm', required=True)
    parser.add_argument('--application', type=Path, required=True)
    parser.add_argument('--create-revision', action='store_true')
    a = parser.parse_args()
    private_file(a.application)
    operation = freeze_revision if a.create_revision else freeze
    print(json.dumps(operation(a.batch, a.qm, load(a.application)), indent=2, sort_keys=True))

if __name__ == '__main__':
    os.umask(0o077)
    try: main()
    except Exception as exc: raise SystemExit('STOP: '+str(exc))


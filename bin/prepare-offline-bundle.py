#!/usr/bin/env python3
"""Prepare pinned offline artifacts on a trusted Ubuntu 24.04 amd64 reference."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


class HTTPSOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(urllib.parse.urlsplit(newurl).scheme == 'https', 'Non-HTTPS redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def artifact(spec, destination):
    require(isinstance(spec, dict) and set(spec) == {'source', 'sha256'}, 'Invalid artifact specification')
    require(re.fullmatch(r'[0-9a-f]{64}', spec['sha256']) is not None, 'Approved SHA256 required')
    source = spec['source']
    if source.startswith('/'):
        path = Path(source)
        require(path.is_file(), 'Local artifact missing')
        stream = path.open('rb')
    else:
        url = urllib.parse.urlsplit(source)
        require(url.scheme == 'https' and url.hostname and not url.username and not url.password,
                'Use an HTTPS URL or absolute local file')
        stream = urllib.request.build_opener(HTTPSOnly()).open(source, timeout=120)
    with stream, destination.open('xb') as out:
        shutil.copyfileobj(stream, out, 1024 * 1024)
    require(digest(destination) == spec['sha256'], 'Artifact checksum mismatch')


def run(args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    require(os.geteuid() != 0, 'Run as a normal user with sudo access')
    out = args.output
    require(out.is_absolute() and out.parent.is_dir() and not out.exists() and not out.is_symlink(),
            'Output must be a new absolute directory')
    config = json.loads(args.config.read_text())
    require(set(config) == {'mq_version', 'prometheus_version', 'grafana_version', 'artifacts', 'status_files'},
            'Unexpected configuration fields')
    for key in ('mq_version', 'prometheus_version', 'grafana_version'):
        require(re.fullmatch(r'[0-9][0-9A-Za-z.+:~_-]*', config[key]), 'Invalid version')
    kinds = ('mq', 'nginx', 'node', 'prometheus', 'grafana')
    require(set(config['status_files']) == set(kinds), 'Provide a target dpkg status file for each bundle')
    for path in config['status_files'].values():
        require(Path(path).is_absolute() and Path(path).is_file() and Path(path).stat().st_size, 'Invalid target status file')
    require(set(config['artifacts']) == {'mq_media', 'go_toolchain', 'mq_exporter'}, 'Missing artifact')
    osinfo = Path('/etc/os-release').read_text()
    require('ID=ubuntu\n' in osinfo and 'VERSION_ID="24.04"' in osinfo and
            subprocess.check_output(['dpkg', '--print-architecture'], text=True).strip() == 'amd64',
            'Ubuntu 24.04 amd64 reference required')
    stage = Path(tempfile.mkdtemp(prefix=out.name + '.incomplete-', dir=out.parent))
    print('Staging:', stage, flush=True)
    files = stage / 'artifacts'
    files.mkdir()
    for key, filename in (('mq_media', 'ibm-mq.tar.gz'), ('go_toolchain', 'go.tar.gz'),
                          ('mq_exporter', 'mq_prometheus')):
        artifact(config['artifacts'][key], files / filename)
    (files / 'mq_prometheus').chmod(0o755)
    run([sys.executable, ROOT / 'monitoring/verify-bundle.py', files, config['mq_version']])
    run([sys.executable, ROOT / 'roles/mq_install/files/check-media.py', files / 'ibm-mq.tar.gz'])
    with tempfile.TemporaryDirectory(prefix='mq-media-') as tmp:
        unpack = Path(tmp) / 'unpacked'
        run([sys.executable, ROOT / 'roles/mq_install/files/check-media.py', files / 'ibm-mq.tar.gz', '--extract', unpack])
        selected = json.loads(subprocess.check_output([
            sys.executable, str(ROOT / 'roles/mq_install/files/select-debs.py'),
            str(unpack / 'MQServer'), config['mq_version']], text=True))
        require(len(selected) == 9, 'Expected nine IBM packages')
        for kind in kinds:
            dest = stage / (kind + '-debs')
            cmd = ['sudo', str(ROOT / 'bin/collect-ubuntu-debs'), kind, str(dest),
                   '--status-file', config['status_files'][kind]]
            if kind == 'mq':
                cmd.extend(selected)
            elif kind in ('prometheus', 'grafana'):
                cmd.append(config[kind + '_version'])
            run(cmd)
            # Collector creates root-owned directories. Change ownership only for this new bundle.
            run(['sudo', 'chown', '-R', f'{os.getuid()}:{os.getgid()}', dest])
    wheels = stage / 'wheelhouse'
    wheels.mkdir()
    run([sys.executable, '-m', 'pip', 'download', '--only-binary=:all:',
         '-r', ROOT / 'requirements.txt', '-d', wheels])
    write_manifest(wheels)
    write_manifest(stage)
    require(not out.exists(), 'Output appeared during preparation')
    stage.rename(out)
    print('Bundle ready:', out)


def write_manifest(root):
    paths = sorted(p for p in root.rglob('*') if p.is_file())
    require(all(not p.is_symlink() for p in paths), 'Symlink in output')
    (root / 'SHA256SUMS').write_text(''.join(
        f'{digest(p)}  {p.relative_to(root).as_posix()}\n' for p in paths))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print('STOP: bundle preparation failed; inspect the private staging directory and prerequisites.', file=sys.stderr)
        sys.exit(1)

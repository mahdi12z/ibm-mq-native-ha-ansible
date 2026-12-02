#!/usr/bin/env python3
"""Validate IBM MQ media and optionally extract to a new private directory.
Only internal links to archive members are accepted; no link traversal in
member parents or intermediate link target components is permitted.
"""
import argparse
import copy
import os
import re
import sys
import tarfile
from collections import Counter
from pathlib import Path, PurePosixPath

ROOT = 'MQServer'
MAX_MEMBERS = 100_000
MAX_BYTES = 16 * 1024**3


def clean_text(value):
    if not value or '\\' in value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Unsafe archive path or link text')
    return value


def member_name(raw):
    p = PurePosixPath(clean_text(raw))
    if p.is_absolute() or '..' in p.parts or not p.parts or p.parts[0] != ROOT:
        raise ValueError('Unexpected archive path: ' + raw)
    return str(p)


def inventory(archive):
    members = {}
    implicit_dirs = {ROOT}
    total = 0
    for entry in archive:
        if str(PurePosixPath(entry.name)) == '.' and entry.isdir():
            continue
        name = member_name(entry.name)
        if name in members:
            raise ValueError('Duplicate archive entry: ' + name)
        if entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE, tarfile.SYMTYPE, tarfile.LNKTYPE) or entry.sparse is not None:
            raise ValueError('Unsupported archive entry: ' + name)
        if entry.size < 0 or (not entry.isfile() and entry.size != 0):
            raise ValueError('Unexpected member size: ' + name)
        total += entry.size
        if len(members) >= MAX_MEMBERS or total > MAX_BYTES:
            raise ValueError('Archive size/member safety limit exceeded')
        item = copy.copy(entry)
        item.name = name
        members[name] = item
        implicit_dirs.update(str(p) for p in PurePosixPath(name).parents if str(p) != '.')
    for name in implicit_dirs:
        if name in members and not members[name].isdir():
            raise ValueError('Non-directory ancestor: ' + name)
    license_file = members.get(ROOT + '/mqlicense.sh')
    if license_file is None or not license_file.isfile():
        raise ValueError('Missing regular license script')

    repaired = set()

    def target(item):
        raw = clean_text(item.linkname)
        if raw.startswith('/'):
            raise ValueError('Absolute link: ' + item.name)
        if item.islnk():
            dst = member_name(raw)
            if dst not in members or not members[dst].isfile():
                raise ValueError('Hard link must target a regular archive member: ' + item.name)
            return dst
        # Observed in the IBM 10.0.0.5 bundled JRE legal tree:
        # MQServer./java.base/ADDITIONAL_LICENSE_INFO instead of
        # ../java.base/ADDITIONAL_LICENSE_INFO. Only repair an otherwise
        # missing target, with an identical filename in a sibling module,
        # and only if that exact sibling is a real regular archive member.
        source = PurePosixPath(item.name)
        components = source.parts
        broken = raw.split('/')
        if (len(components) == 7 and components[:3] == (ROOT, 'lap', 'jre')
                and components[3].startswith('jdk-') and components[4] == 'legal'
                and len(broken) == 3 and broken[0] == 'MQServer.'
                and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', broken[1])
                and broken[1] != components[5] and broken[2] == source.name
                and str(source.parent / raw) not in members
                and str(source.parent / raw) not in implicit_dirs):
            candidate = str(source.parent.parent / broken[1] / source.name)
            if candidate not in members or not members[candidate].isfile():
                raise ValueError('Unresolved JRE legal link: ' + item.name + ' -> ' + candidate)
            raw = '../' + broken[1] + '/' + source.name
            item.linkname = raw
            repaired.add(item.name)
        parts = list(source.parent.parts)
        tokens = [p for p in raw.split('/') if p not in ('', '.')]
        if not tokens:
            raise ValueError('Empty symbolic link target: ' + item.name)
        for i, part in enumerate(tokens):
            if part == '..':
                if len(parts) <= 1:
                    raise ValueError('Link escapes MQServer: ' + item.name)
                parts.pop()
            else:
                parts.append(part)
            dst = '/'.join(parts)
            if i < len(tokens) - 1 and dst not in implicit_dirs and not (dst in members and members[dst].isdir()):
                raise ValueError('Link traverses non-directory or missing component: ' + item.name)
        dst = '/'.join(parts)
        if dst not in members and dst not in implicit_dirs:
            raise ValueError('Missing link target: ' + item.name + ' -> ' + dst)
        return dst

    links = {name: target(item) for name, item in members.items() if item.issym() or item.islnk()}
    for name, dst in links.items():
        chain = {name}
        while dst in links:
            if dst in chain:
                raise ValueError('Cyclic archive link: ' + name)
            chain.add(dst)
            dst = links[dst]
        # License links and other ordinary file aliases are supported. Directory
        # aliases are deliberately not accepted; review actual media if needed.
        if dst not in members or not members[dst].isfile():
            raise ValueError('Link must resolve to a regular archive file: ' + name)
        item = members[name]
        # Canonicalize hard links; symbolic links preserve the original target
        # after validating every component, including those preceding '..'.
        if item.islnk():
            item.linkname = links[name]
    return members, repaired


def check(path, destination=None):
    with tarfile.open(path, 'r:gz') as archive:
        members, repaired = inventory(archive)
        stats = Counter('symlinks' if m.issym() else 'hardlinks' if m.islnk() else 'directories' if m.isdir() else 'files' for m in members.values())
        stats['normalized_jre_links'] = len(repaired)
        if destination is not None:
            if not hasattr(tarfile, 'data_filter'):
                raise ValueError('Python tarfile.data_filter required; update Python security packages')
            dest = Path(destination)
            if not dest.is_absolute() or dest.exists() or dest.is_symlink():
                raise ValueError('Extraction destination must be a new absolute directory')
            parent = dest.parent
            st = parent.stat()
            if parent.resolve() != parent or st.st_uid != os.geteuid() or st.st_mode & 0o022:
                raise ValueError('Extraction parent must be owned by current user, not a symlink, and not group/world writable')
            dest.mkdir(mode=0o700)
            # Extract all real directories and files first; then hard links,
            # then symlinks. No writes may traverse a link in this layout.
            ordered = sorted(members.values(), key=lambda m: 0 if m.isdir() else 1 if m.isfile() else 2 if m.islnk() else 3)
            archive.errorlevel = 2
            archive.extractall(path=dest, members=ordered, filter='data')
            for m in ordered:
                if m.issym() or m.islnk():
                    p = dest / m.name
                    if not p.resolve(strict=True).is_relative_to(dest / ROOT) or not p.is_file():
                        raise ValueError('Extracted link validation failed: ' + m.name)
    return stats


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive')
    parser.add_argument('--extract', metavar='NEW_ABSOLUTE_DIRECTORY')
    args = parser.parse_args()
    try:
        stats = check(args.archive, args.extract)
    except (ValueError, tarfile.TarError, OSError, RuntimeError) as exc:
        sys.exit('STOP: ' + str(exc))
    print('MEDIA MEMBER SAFETY: PASS')
    print(' '.join(f'{key}={stats[key]}' for key in ('files','directories','symlinks','hardlinks','normalized_jre_links')))
    if args.extract:
        print('SAFE MEDIA EXTRACTION: PASS')

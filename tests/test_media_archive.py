#!/usr/bin/env python3
import io
import pathlib
import runpy
import tarfile
import tempfile
import unittest

CHECK = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] / 'roles/mq_install/files/check-media.py'))['check']


def make(path, entries):
    with tarfile.open(path, 'w:gz') as tar:
        for name, kind, value in [('MQServer/mqlicense.sh','file','#!/bin/sh\n')] + entries:
            info = tarfile.TarInfo(name)
            if kind == 'file':
                data = value.encode(); info.size = len(data); info.mode = 0o755
                tar.addfile(info, io.BytesIO(data))
            else:
                info.type = {'sym':tarfile.SYMTYPE, 'hard':tarfile.LNKTYPE, 'dir':tarfile.DIRTYPE, 'fifo':tarfile.FIFOTYPE}[kind]
                info.linkname = value
                tar.addfile(info)


class ArchiveTest(unittest.TestCase):
    def test_internal_links_and_extraction(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td); src = root/'media.tar.gz'; dst = root/'out'
            make(src, [('MQServer/jre/legal/vector/LICENSE','sym','../base/LICENSE'),
                       ('MQServer/jre/legal/base/LICENSE','file','license'),
                       ('MQServer/hard','hard','./MQServer/jre/legal/base/LICENSE'),
                       ('MQServer/link-chain','sym','hard'),
                       ('MQServer/extra','dir','')])
            stats = CHECK(src, dst)
            self.assertEqual(stats['symlinks'], 2); self.assertEqual(stats['hardlinks'],1)
            self.assertEqual((dst/'MQServer/jre/legal/vector/LICENSE').read_text(),'license')
            self.assertEqual((dst/'MQServer/link-chain').read_text(),'license')
            self.assertEqual((dst/'MQServer/hard').stat().st_ino,(dst/'MQServer/jre/legal/base/LICENSE').stat().st_ino)
            self.assertTrue((dst/'MQServer/mqlicense.sh').stat().st_mode & 0o100)
            with self.assertRaises(ValueError): CHECK(src,dst)
    def test_ibm_jre_legal_alias(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td); src = root/'media.tar.gz'; dst = root/'out'
            prefix = 'MQServer/lap/jre/jdk-25.0.3+9-jre/legal/'
            alias = prefix + 'jdk.incubator.vector/ADDITIONAL_LICENSE_INFO'
            target = prefix + 'java.base/ADDITIONAL_LICENSE_INFO'
            raw = 'MQServer./java.base/ADDITIONAL_LICENSE_INFO'
            make(src, [(alias,'sym',raw),(target,'file','license')])
            stats = CHECK(src,dst)
            self.assertEqual(stats['normalized_jre_links'],1)
            self.assertEqual((dst/alias).readlink(),pathlib.Path('../java.base/ADDITIONAL_LICENSE_INFO'))
            self.assertEqual((dst/alias).read_text(),'license')
            with tarfile.open(src,'r:gz') as archive:
                self.assertEqual(archive.getmember(alias).linkname,raw)

    def test_ibm_alias_rejects_unknown_targets_and_locations(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            prefix = 'MQServer/lap/jre/jdk-25.0.3+9-jre/legal/'
            alias = prefix + 'jdk.incubator.vector/LICENSE'
            target = prefix + 'java.base/LICENSE'
            cases = [
                [(alias,'sym','MQServer./java.base/LICENSE')],
                [(alias,'sym','MQServer./java.base/OTHER'),(target,'file','x')],
                [('MQServer/elsewhere/LICENSE','sym','MQServer./java.base/LICENSE'),(target,'file','x')],
                [(alias,'sym','MQServer./../LICENSE'),(target,'file','x')],
                [(alias,'sym','MQServer./java.base/LICENSE'),(target,'sym','../other/LICENSE'),(prefix+'other/LICENSE','file','x')],
            ]
            for i, entries in enumerate(cases):
                with self.subTest(case=i):
                    src=root/f'{i}.tar.gz'; dst=root/f'out{i}'; make(src,entries)
                    with self.assertRaises(ValueError): CHECK(src,dst)
                    self.assertFalse(dst.exists())

    def test_reject_unsafe_members(self):
        cases = [
          [('MQServer/../outside','file','x')],
          [('/absolute','file','x')],
          [('MQServer/link','sym','/etc/passwd')],
          [('MQServer/link','sym','../outside')],
          [('MQServer/link','hard','/etc/passwd')],
          [('MQServer/link','hard','MQServer/missing')],
          [('MQServer/link','sym','missing')],
          [('MQServer/a','sym','b'),('MQServer/b','sym','a')],
          [('MQServer/a','sym','mqlicense.sh'),('MQServer/a/evil','file','x')],
          [('MQServer/a','file','x'),('MQServer/a/evil','file','x')],
          [('MQServer/a','sym','mqlicense.sh'),('MQServer/b','sym','a/../mqlicense.sh')],
          [('MQServer/fifo','fifo','')],
          [('MQServer/mqlicense.sh','file','duplicate')],
          [('MQServer/d','dir',''),('MQServer/link','sym','d')],
        ]
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            for i, entries in enumerate(cases):
                with self.subTest(case=i):
                    src=root/f'{i}.tar.gz'; dst=root/f'out{i}'; make(src, entries)
                    with self.assertRaises(ValueError): CHECK(src,dst)
                    self.assertFalse(dst.exists())

if __name__ == '__main__': unittest.main(verbosity=2)

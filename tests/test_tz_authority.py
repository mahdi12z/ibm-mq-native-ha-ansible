"""Offline tests for the temporary Web timezone queue OAM reader."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from add_qm_web_verify import parse_tz_records, tz_record_rights

TZ = "SYSTEM.REST.REPLY.QUEUE.TZ"


def record(profile, entity, kind, rights):
    return (f"profile: {profile}, type: queue\nentity: {entity}\n"
            f"entity type: {kind}\nauthority: {rights}\n")


class TzAuthorityTests(unittest.TestCase):
    def test_exact_and_empty(self):
        self.assertEqual(parse_tz_records("No matching authority records.", TZ, "bridge", "group"), set())
        self.assertEqual(parse_tz_records(record(TZ, "bridge", "group", "inq dlt"),
                                         TZ, "bridge", "group"), {"inq", "dlt"})

    def test_ibm_documented_layout(self):
        raw = ("profile:     @CLASS\nobject type: queue\nentity:      bridge\n"
               "entity type: group\nauthority:   crt\n")
        self.assertEqual(parse_tz_records(raw, "@CLASS", "bridge", "group"), {"crt"})
        raw = ("profile:     " + TZ + "\nobject type: queue\nentity: bridge\n"
               "type: group\nauthority: inq, dlt\n")
        self.assertEqual(parse_tz_records(raw, TZ, "bridge", "group"), {"inq", "dlt"})

    def test_linux_principal_checks_primary_group(self):
        import os
        from types import SimpleNamespace
        def query(argv, **kwargs):
            profile = argv[argv.index("-n") + 1]
            flag = "-g" if "-g" in argv else "-p"
            raw = (record(profile, "bridge", "group", "crt" if profile == "@class" else "inq dlt")
                   if flag == "-g" else "No matching authority records.")
            return SimpleNamespace(returncode=0, stdout=raw.encode(), stderr=b"")
        with patch("add_qm_web_verify.MQ", Path("/opt/mqm/bin")), \
             patch("pwd.getpwnam", return_value=SimpleNamespace(pw_gid=123)), \
             patch("grp.getgrgid", return_value=SimpleNamespace(gr_name="bridge")), \
             patch("os.getgrouplist", return_value=[123]), \
             patch("add_qm_web_verify.subprocess.run", side_effect=query):
            rights = tz_record_rights(lambda: None, ["-m", "QM", "-p", "bridge", "-t", "queue", "-n", TZ])
        self.assertEqual(rights, {"inq", "dlt", "crt"})

    def test_generic_and_deny_rejected(self):
        for profile, rights in (("SYSTEM.**", "put"), (TZ, "none put"), (TZ, "")):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                parse_tz_records(record(profile, "bridge", "group", rights), TZ, "bridge", "group")

    def test_none_is_empty_only_for_exact_record(self):
        self.assertEqual(parse_tz_records(record("@class", "bridge", "group", "none"),
                                         "@class", "bridge", "group"), set())
        self.assertEqual(parse_tz_records(record(TZ, "bridge", "group", "none"),
                                         TZ, "bridge", "group"), set())
        with self.assertRaises(ValueError):
            parse_tz_records(record("SYSTEM.**", "bridge", "group", "none"),
                             TZ, "bridge", "group")

    def test_class_create_is_included(self):
        outputs = [record(TZ, "bridge", "group", "inq dlt"),
                   record("@class", "bridge", "group", "crt")]
        def query(argv, **kwargs):
            profile = argv[argv.index("-n") + 1]
            self.assertIn(profile, (TZ, "@class"))
            return SimpleNamespace(returncode=0, stdout=outputs.pop(0).encode(), stderr=b"")
        with patch("add_qm_web_verify.MQ", Path("/opt/mqm/bin")), \
             patch("add_qm_web_verify.subprocess.run", side_effect=query):
            rights = tz_record_rights(lambda: None, ["-m", "QM", "-g", "bridge", "-t", "queue", "-n", TZ])
        self.assertEqual(rights, {"inq", "dlt", "crt"})


if __name__ == "__main__":
    unittest.main()




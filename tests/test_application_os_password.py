"""Password-mode policy tests. No MQ instance or OS password is changed."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
from add_qm_plan import load, plan
from add_qm_app import application_plan, remote_users
import add_qm_app_objects as objects


class PasswordMode(unittest.TestCase):
    def setUp(self):
        inv = load(ROOT / "inventories/example/hosts.yml")
        site = load(ROOT / "inventories/example/group_vars/all/site.yml")
        for i, node in enumerate(inv["all"]["children"]["mq_nodes"]["hosts"].values(), 1):
            node["mq_client_connection_host"] = f"client-{i}.example.net"
        request = load(ROOT / "add-qm.example.yml")
        request["replication_ca_sha256"] = "a" * 64
        self.base = plan(inv, site, request)
        self.cfg = load(ROOT / "add-qm-application.example.yml")
        self.cfg.update(server_ca_sha256="b"*64, client_ca_sha256="c"*64,
                        authentication="os_password")
        self.cfg["reuse_existing_users"] = [u["name"] for u in self.cfg["clients"]]

    def prepared(self):
        p = application_plan(self.base, self.cfg)
        p["remote_admin_identities"] = remote_users(self.base)
        p["client_issuer"] = "CN=approved client CA"
        return p

    def test_explicit_reuse_and_legacy_default(self):
        p = application_plan(self.base, self.cfg)
        self.assertEqual(p["config"]["authentication"], "os_password")
        for reuse in ([], ["unknown"], None):
            with self.assertRaises(ValueError):
                application_plan(self.base, dict(self.cfg, reuse_existing_users=reuse))
        with self.assertRaises(ValueError):
            application_plan(self.base, dict(self.cfg, authentication="none"))
        legacy = copy.deepcopy(self.cfg)
        del legacy["authentication"]
        self.assertNotEqual(application_plan(self.base, legacy)["fingerprint"], p["fingerprint"])

    def test_password_channel_requires_credentials_and_preserves_tls(self):
        p = self.prepared()
        with tempfile.TemporaryDirectory() as tmp:
            commands = objects.commands(p, Path(tmp) / "QM02")
        text = "\n".join(commands)
        user = self.cfg["clients"][0]["name"]
        self.assertIn("SSLCAUTH(OPTIONAL)", text)
        self.assertIn(f"TYPE(USERMAP) CLNTUSER('{user}') USERSRC(MAP) MCAUSER('{user}') CHCKCLNT(REQUIRED)", text)
        self.assertNotIn("TYPE(SSLPEERMAP)", text)
        self.assertIn("USERSRC(NOACCESS)", text)
        self.assertIn("CONTROL(MANUAL)", commands[-1])

    def test_password_policy_rejects_unverified_global_settings(self):
        p = self.prepared()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            ini = directory / "qm.ini"
            ini.write_text("Channels:\n   ChlauthEarlyAdopt=Y\n")
            def mqsc(qm, local, command):
                if "CONNAUTH" in command:
                    return "CONNAUTH(AUTH)"
                return "AUTHTYPE(IDPWOS) CHCKCLNT(REQDADM) ADOPTCTX(YES)"
            with patch.object(objects, "mqsc", side_effect=mqsc), patch.object(objects, "qm_data_dir", return_value=directory):
                objects.check_auth(p, "node")
                ini.write_text("Channels:\n   ChlauthEarlyAdopt=N\n")
                with self.assertRaises(ValueError):
                    objects.check_auth(p, "node")
                ini.write_text("Channels:\n   ChlauthEarlyAdopt=Y\n")
                with patch.object(objects, "mqsc", side_effect=["CONNAUTH(AUTH)", "AUTHTYPE(IDPWOS) CHCKCLNT(REQUIRED) ADOPTCTX(YES)"]):
                    with self.assertRaises(ValueError):
                        objects.check_auth(p, "node")

    def test_revision_preserves_original_and_rejects_started_work(self):
        import json
        import late_application_plan as late
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            base = copy.deepcopy(self.base)
            base["state_dir"] = str(batch / "qm-state")
            original_cfg = dict(self.cfg, authorize_application=False)
            original_cfg.pop("authentication")
            original = application_plan(base, original_cfg)
            new_cfg = dict(self.cfg, authorize_application=False)
            proposed = application_plan(base, new_cfg)
            frozen = batch / "late-application-plans"
            frozen.mkdir(mode=0o700)
            path = frozen / "QM02.json"
            path.write_text(json.dumps(original))
            path.chmod(0o600)
            with patch.object(late, "candidate", return_value=proposed):
                self.assertEqual(late.freeze_revision(batch, "QM02", new_cfg), proposed)
                self.assertEqual(json.loads(path.read_text()), original)
                revision = late.revision_directory(batch, "QM02", proposed["fingerprint"])
                self.assertEqual(json.loads((revision / "plan.json").read_text()), proposed)
                (frozen / "QM02").mkdir(mode=0o700)
                with self.assertRaises(ValueError):
                    late.freeze_revision(batch, "QM02", new_cfg)

    def test_revision_rejects_other_configuration_changes(self):
        import json
        import late_application_plan as late
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            base = copy.deepcopy(self.base)
            base["state_dir"] = str(batch / "qm-state")
            original_cfg = dict(self.cfg, authorize_application=False)
            original_cfg.pop("authentication")
            original = application_plan(base, original_cfg)
            new_cfg = dict(self.cfg, authorize_application=False, channel_name="OTHER.CHANNEL")
            proposed = application_plan(base, new_cfg)
            frozen = batch / "late-application-plans"
            frozen.mkdir(mode=0o700)
            path = frozen / "QM02.json"
            path.write_text(json.dumps(original))
            path.chmod(0o600)
            with patch.object(late, "candidate", return_value=proposed):
                with self.assertRaises(ValueError):
                    late.freeze_revision(batch, "QM02", new_cfg)

    def test_password_policy_rejects_wrong_authentication(self):
        p = application_plan(self.base, self.cfg)
        with patch.object(objects, "mqsc", side_effect=["CONNAUTH(AUTH)", "AUTHTYPE(IDPWLDAP) CHCKCLNT(OPTIONAL) ADOPTCTX(YES)"]):
            with self.assertRaises(ValueError):
                objects.check_auth(p, "node")


if __name__ == "__main__":
    unittest.main()

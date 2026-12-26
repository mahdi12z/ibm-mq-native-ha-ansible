import json
import fcntl
import os
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from datetime import datetime, timezone, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import sign_add_qm
from sign_add_qm import sign, publish_noreplace
from add_qm_plan import verify_certificates
from pki_policy import fingerprint, read, check_leaf


class AddQMSignerTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        os.chmod(self.root, 0o700)

        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)

        self.csr_dir = self.state / "csr"
        self.csr_dir.mkdir(mode=0o700)

        self.ca_key = rsa.generate_private_key(
            public_exponent=65537, key_size=3072
        )

        subject = x509.Name([
            x509.NameAttribute(
                NameOID.COMMON_NAME, "Test Replication CA"
            )
        ])

        now = datetime.now(timezone.utc).replace(microsecond=0)

        self.ca = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(self.ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=3650))
            .add_extension(
                x509.BasicConstraints(ca=True, path_length=0), True
            )
            .add_extension(
                x509.KeyUsage(
                    False, False, False, False, False,
                    True, True, False, False
                ), True
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(
                    self.ca_key.public_key()
                ), False
            )
            .sign(self.ca_key, hashes.SHA256())
        )

        self.ca_cert = self.root / "ca.crt"
        self.ca_private = self.root / "ca.key"

        self.ca_cert.write_bytes(
            self.ca.public_bytes(serialization.Encoding.PEM)
        )
        self.ca_private.write_bytes(
            self.ca_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption()
            )
        )

        os.chmod(self.ca_cert, 0o600)
        os.chmod(self.ca_private, 0o600)

        self.nodes = {
            "node-a": {"replication_address": "node-a.test.internal"},
            "node-b": {"replication_address": "node-b.test.internal"},
            "node-c": {"replication_address": "node-c.test.internal"},
        }

        for node, host in self.nodes.items():
            key = rsa.generate_private_key(
                public_exponent=65537, key_size=3072
            )

            csr = (
                x509.CertificateSigningRequestBuilder()
                .subject_name(x509.Name([
                    x509.NameAttribute(
                        NameOID.COMMON_NAME,
                        host["replication_address"]
                    )
                ]))
                .sign(key, hashes.SHA256())
            )

            path = self.csr_dir / f"{node}.csr"
            path.write_bytes(csr.public_bytes(serialization.Encoding.PEM))
            os.chmod(path, 0o600)

        plan = {
            "qm": {"name": "BATMAN"},
            "nodes": self.nodes,
            "ca_sha256": fingerprint(self.ca),
        }

        plan_path = self.state / "add-plan.json"
        plan_path.write_text(json.dumps(plan))
        os.chmod(plan_path, 0o600)

    def tearDown(self):
        self.tmp.cleanup()

    def test_signs_all_nodes_with_existing_ca(self):
        sign(self.state, self.ca_cert, self.ca_private)

        output = self.state / "signed"

        self.assertTrue((output / "replication-ca.crt").is_file())

        ca = read(output / "replication-ca.crt")

        self.assertEqual(fingerprint(ca), fingerprint(self.ca))

        for node, host in self.nodes.items():
            cert = read(output / f"{node}.crt")

            check_leaf(
                cert, ca,
                {
                    "cn": host["replication_address"],
                    "dns": [host["replication_address"]],
                    "ips": [],
                    "eku": ["serverAuth", "clientAuth"],
                },
                datetime.now(timezone.utc)
            )

            self.assertEqual(
                cert.subject.get_attributes_for_oid(
                    NameOID.COMMON_NAME
                )[0].value,
                host["replication_address"]
            )

            self.assertEqual(
                (output / f"{node}.crt").stat().st_mode & 0o777,
                0o600
            )

        manifest = json.loads(
            (output / "manifest.json").read_text()
        )
        self.assertEqual(len(manifest["nodes"]), 3)

    def test_refuses_overwrite(self):
        sign(self.state, self.ca_cert, self.ca_private)

        with self.assertRaises(ValueError):
            sign(self.state, self.ca_cert, self.ca_private)

    def test_rejects_wrong_ca_pin(self):
        plan_path = self.state / "add-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["ca_sha256"] = "0" * 64
        plan_path.write_text(json.dumps(plan))
        os.chmod(plan_path, 0o600)

        with self.assertRaises(ValueError):
            sign(self.state, self.ca_cert, self.ca_private)


    def validation_plan(self):
        return {
            "state_dir": str(self.state),
            "qm": {"name": "BATMAN"},
            "nodes": self.nodes,
            "ca_sha256": fingerprint(self.ca)
        }

    def create_signed_bundle(self):
        sign(self.state, self.ca_cert, self.ca_private)

    def test_manifest_validates_against_inventory(self):
        self.create_signed_bundle()

        result = verify_certificates(self.validation_plan())

        self.assertEqual(set(result), set(self.nodes))

    def test_manifest_rejects_tampering(self):
        self.create_signed_bundle()

        path = self.state / "signed" / "manifest.json"
        original = json.loads(path.read_text())

        mutations = {
            "wrong_queue_manager": lambda m: m.update(
                queue_manager="OTHER_QM"
            ),
            "wrong_ca_fingerprint": lambda m: m.update(
                ca_sha256="0" * 64
            ),
            "missing_node": lambda m: m["nodes"].pop(
                next(iter(m["nodes"]))
            ),
            "extra_node": lambda m: m["nodes"].update(
                {"unexpected-node": {}}
            ),
            "wrong_serial": lambda m: m["nodes"][
                next(iter(m["nodes"]))
            ].update(serial="deadbeef"),
            "wrong_certificate_hash": lambda m: m["nodes"][
                next(iter(m["nodes"]))
            ].update(certificate_sha256="0" * 64),
            "wrong_csr_hash": lambda m: m["nodes"][
                next(iter(m["nodes"]))
            ].update(csr_sha256="0" * 64),
        }

        for name, mutate in mutations.items():
            with self.subTest(name=name):
                modified = json.loads(json.dumps(original))
                mutate(modified)

                path.write_text(json.dumps(modified))
                os.chmod(path, 0o600)

                with self.assertRaises(ValueError):
                    verify_certificates(self.validation_plan())

        path.write_text(json.dumps(original))
        os.chmod(path, 0o600)

        verify_certificates(self.validation_plan())

    def test_manifest_rejects_duplicate_json_keys(self):
        self.create_signed_bundle()

        path = self.state / "signed" / "manifest.json"
        path.write_text(
            '{"queue_manager":"BATMAN",'
            '"queue_manager":"OTHER",'
            '"ca_sha256":"invalid","nodes":{}}'
        )
        os.chmod(path, 0o600)

        with self.assertRaises(ValueError):
            verify_certificates(self.validation_plan())

    def test_manifest_rejects_symlink(self):
        self.create_signed_bundle()

        path = self.state / "signed" / "manifest.json"
        backup = self.root / "manifest-backup.json"

        backup.write_bytes(path.read_bytes())
        os.chmod(backup, 0o600)

        path.unlink()
        path.symlink_to(backup)

        with self.assertRaises(ValueError):
            verify_certificates(self.validation_plan())

    def test_manifest_rejects_insecure_permissions(self):
        self.create_signed_bundle()

        path = self.state / "signed" / "manifest.json"
        os.chmod(path, 0o644)

        with self.assertRaises(ValueError):
            verify_certificates(self.validation_plan())


    def test_gate_rejects_ca_certificate_without_private_key(self):
        result = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve().parents[1] /
                    "bin/add_qm_sign_gate.py"),
                "--inventory", "/nonexistent",
                "--request", "/nonexistent",
                "--ca-cert", "/nonexistent/ca.crt"
            ],
            capture_output=True,
            text=True
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be supplied together", result.stderr)

    def test_gate_rejects_ca_private_key_without_certificate(self):
        result = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve().parents[1] /
                    "bin/add_qm_sign_gate.py"),
                "--inventory", "/nonexistent",
                "--request", "/nonexistent",
                "--ca-key", "/nonexistent/ca.key"
            ],
            capture_output=True,
            text=True
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be supplied together", result.stderr)


    def test_signer_lock_contention_blocks_second_signer(self):
        lock_path = self.state / ".sign-add-qm.lock"

        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

            with self.assertRaisesRegex(ValueError, "Another signing"):
                sign(self.state, self.ca_cert, self.ca_private)

            self.assertFalse((self.state / "signed").exists())
        finally:
            os.close(fd)

        # Lock must be released and retry must succeed.
        sign(self.state, self.ca_cert, self.ca_private)

    def test_publish_noreplace_preserves_existing_bundle(self):
        staging = self.state / ".staging-test"
        output = self.state / "signed"

        staging.mkdir(mode=0o700)
        output.mkdir(mode=0o700)

        (staging / "new.txt").write_text("new")
        (output / "existing.txt").write_text("existing")

        with self.assertRaises(FileExistsError):
            publish_noreplace(staging, output)

        self.assertTrue((output / "existing.txt").is_file())
        self.assertFalse((output / "new.txt").exists())
        self.assertTrue(staging.is_dir())

    def test_failure_after_publish_leaves_valid_bundle(self):
        original = sign_add_qm.publish_noreplace

        def publish_then_fail(staging, output):
            original(staging, output)
            raise RuntimeError("simulated post-publish failure")

        with patch.object(
            sign_add_qm,
            "publish_noreplace",
            side_effect=publish_then_fail
        ):
            with self.assertRaisesRegex(
                RuntimeError, "post-publish failure"
            ):
                sign(self.state, self.ca_cert, self.ca_private)

        self.assertTrue((self.state / "signed").is_dir())

        result = verify_certificates(self.validation_plan())
        self.assertEqual(set(result), set(self.nodes))



if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Class-wide create authority is checked separately from queue rights."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import add_qm_web_verify as verifier


class QueueClassTests(unittest.TestCase):
    def setUp(self):
        mq = patch.object(verifier, "MQ", Path("/opt/mqm/bin"))
        mq.start()
        self.addCleanup(mq.stop)

    def test_class_create_is_not_an_object_grant(self):
        args = ["-m", "QM", "-t", "queue", "-n", "QUEUE", "-g", "bridge"]
        with patch.object(verifier, "run", return_value=b"Entity bridge has the following authorizations for object QUEUE:\n        put\n        crt\n"), \
             patch.object(verifier, "tz_record_rights", return_value={"crt"}) as query:
            self.assertEqual(verifier.read_authority(lambda: None, args), {"put"})
            query.assert_called_once()
            self.assertEqual(query.call_args.kwargs["profiles"], ("@class",))

    def test_missing_class_record_stops(self):
        args = ["-m", "QM", "-t", "queue", "-n", "QUEUE", "-g", "bridge"]
        with patch.object(verifier, "run", return_value=b"following authorizations\n        crt\n"), \
             patch.object(verifier, "tz_record_rights", return_value=set()):
            with self.assertRaises(ValueError):
                verifier.read_authority(lambda: None, args)

    def test_other_excess_rights_are_preserved(self):
        args = ["-m", "QM", "-t", "queue", "-n", "QUEUE", "-g", "bridge"]
        with patch.object(verifier, "run", return_value=b"following authorizations\n        put\n        get\n        crt\n"), \
             patch.object(verifier, "tz_record_rights", return_value={"crt"}):
            self.assertEqual(verifier.read_authority(lambda: None, args), {"put", "get"})


if __name__ == "__main__":
    unittest.main()

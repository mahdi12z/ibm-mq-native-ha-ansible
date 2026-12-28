import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from early_adopt import render

class EarlyAdoptTests(unittest.TestCase):
    def test_normalizes_only_channels(self):
        data = b"Other:\r\n   ChlauthEarlyAdopt=Yes\r\nChannels:\r\n   ChlauthEarlyAdopt=Yes # note\r\nNext:\r\n   Key=value\r\n"
        out, value = render(data)
        self.assertEqual(value, "Yes")
        self.assertEqual(out, data.replace(b"=Yes # note", b"=Y # note"))

    def test_canonical_is_unchanged(self):
        data = b"Channels:\n  ChlauthEarlyAdopt=Y\n"
        self.assertEqual(render(data), (data, "Y"))

    def test_rejects_unknown_and_duplicates(self):
        for data in (b"Channels:\n ChlauthEarlyAdopt=N\n",
                     b"Channels:\n ChlauthEarlyAdopt=Y\n ChlauthEarlyAdopt=Yes\n",
                     b"Other:\n ChlauthEarlyAdopt=Y\n",
                     b"Channels:\n ChlauthEarlyAdopt=Y\nChannels:\n"):
            with self.assertRaises(ValueError):
                render(data)

if __name__ == "__main__":
    unittest.main()

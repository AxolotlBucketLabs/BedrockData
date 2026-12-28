import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class HistoricalPinsTest(unittest.TestCase):
    def test_pins_cover_available_archives(self):
        history = ROOT / "sources/easyedit/history"
        inventory = json.loads((history / "inventory.json").read_text(encoding="utf-8"))
        pins = json.loads((history / "servers.json").read_text(encoding="utf-8"))
        available = {version for version, entry in inventory["versions"].items()
                     if entry["status"] == "available"}
        self.assertEqual(set(pins["versions"]), available)
        for entry in pins["versions"].values():
            self.assertRegex(entry["commit"], re.compile(r"^[0-9a-f]{40}$"))
            self.assertRegex(entry["blockStateSourceSha256"], re.compile(r"^[0-9a-f]{64}$"))
            self.assertTrue(entry["tag"])


if __name__ == "__main__":
    unittest.main()

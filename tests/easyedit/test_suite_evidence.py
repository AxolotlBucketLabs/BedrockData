import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/easyedit"))
from promote import sha256
from suite_evidence import MODES, SUITE_REPORT, verify_report


class SuiteEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name)
        self.report = json.loads(SUITE_REPORT.read_text(encoding="utf-8"))
        metadata = {"sourceLock": {"targets": self.report["identity"]["targets"]}}
        (self.source / "source.json").write_text(json.dumps(metadata), encoding="utf-8")
        (self.source / "block-tags.json").write_text(json.dumps({
            "chests": ["minecraft:chest", "minecraft:trapped_chest", "minecraft:ender_chest"]
        }), encoding="utf-8")
        identity = self.report["identity"]
        identity["sourceManifestSha256"] = sha256(self.source / "source.json")
        self.report["golem"]["identity"] = copy.deepcopy(identity)
        for mode in MODES:
            self.report["schematics"][mode]["identity"] = copy.deepcopy(identity)

    def test_complete_evidence(self):
        verify_report(self.report, self.source)

    def test_rejects_mismatched_patch(self):
        self.report["identity"]["patchSha256"].clear()
        with self.assertRaisesRegex(ValueError, "does not match"):
            verify_report(self.report, self.source)

    def test_rejects_missing_mode(self):
        del self.report["schematics"]["online"]
        with self.assertRaisesRegex(ValueError, "all data modes"):
            verify_report(self.report, self.source)

    def test_rejects_failed_reconnect(self):
        self.report["golem"]["results"]["offline"]["clients"][1]["spawned"] = False
        with self.assertRaisesRegex(ValueError, "connection evidence"):
            verify_report(self.report, self.source)

    def test_rejects_changed_container(self):
        self.report["schematics"]["online"]["schematics"]["visual"]["items"] = []
        with self.assertRaisesRegex(ValueError, "serialization mismatch"):
            verify_report(self.report, self.source)


if __name__ == "__main__":
    unittest.main()

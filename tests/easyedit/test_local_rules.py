import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/easyedit"))

import build_candidate


class LocalRulesTests(unittest.TestCase):
    def test_rules_are_pinned_and_keep_attribution(self):
        lock = json.loads((ROOT / "sources/easyedit/geyser-26.3-1.26.70.json").read_text(encoding="utf-8"))
        path = ROOT / lock["localRules"]["path"]
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), lock["localRules"]["sha256"])
        rules = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(rules["stateVersion"], lock["blockStateVersion"])
        self.assertEqual(rules["provenance"]["license"], "MIT")
        self.assertTrue((path.parent / "LICENSE").is_file())

    def test_reverse_fallbacks_are_pinned_and_documented(self):
        lock = json.loads((ROOT / "sources/easyedit/geyser-26.3-1.26.70.json").read_text(encoding="utf-8"))
        path = ROOT / lock["reverseFallbacks"]["path"]
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), lock["reverseFallbacks"]["sha256"])
        rules = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(rules["stateVersion"], lock["blockStateVersion"])
        self.assertTrue(rules["referenceRevision"] and rules["referenceManifestSha256"])
        self.assertTrue(all(entry["javaState"] and entry["differentBedrockProperty"]
                            for entry in rules["states"].values()))

    def test_modified_rules_fail_before_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rules = root / "sources/easyedit/rules/1.2.3.4.json"
            rules.parent.mkdir(parents=True)
            rules.write_text("{}", encoding="utf-8")
            lock = root / "lock.json"
            lock.write_text(json.dumps({"blockStateVersion": "1.2.3.4", "localRules": {
                "path": rules.relative_to(root).as_posix(), "sha256": "0" * 64}}), encoding="utf-8")
            with patch.object(build_candidate, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "do not match"):
                    build_candidate.build(root, lock, root / "output")
            self.assertFalse((root / "output").exists())

    def test_reverse_recoveries_are_pinned_and_explained(self):
        lock = json.loads((ROOT / "sources/easyedit/geyser-26.3-1.26.70.json").read_text(encoding="utf-8"))
        path = ROOT / lock["reverseRecoveries"]["path"]
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), lock["reverseRecoveries"]["sha256"])
        rules = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(rules["stateVersion"], lock["blockStateVersion"])
        self.assertTrue(all(entry["javaState"] and entry["reason"] for entry in rules["states"].values()))


if __name__ == "__main__":
    unittest.main()

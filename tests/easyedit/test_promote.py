import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/easyedit"))
from promote import PATCHES, ROOT, sha256, verify_approval


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.source = root / "candidate"
        (self.source / "reports").mkdir(parents=True)
        for name in ("blocks.json", "other.json"):
            (self.source / "reports" / name).write_text("{}", encoding="utf-8")
        metadata = {"kind": "generated-candidate", "sourceLock": {"targets": {"server": "test"}},
                    "reports": {name: sha256(self.source / "reports" / name)
                                for name in ("blocks.json", "other.json")}}
        (self.source / "source.json").write_text(json.dumps(metadata), encoding="utf-8")
        self.reference = root / "reference.json"
        self.reference.write_text(json.dumps({"candidateManifestSha256": sha256(self.source / "source.json")}), encoding="utf-8")
        self.approval_path = root / "approval.json"
        self.suite = root / "suite.json"
        self.suite.write_text("{}", encoding="utf-8")
        self.approval = {
            "schemaVersion": 1, "sourceManifestSha256": sha256(self.source / "source.json"),
            "patchSha256": {name: sha256(ROOT / "integration/easyedit" / name) for name in PATCHES},
            "referenceReview": {"reportSha256": sha256(self.reference), "reviewed": True, "notes": "Fixture review"},
            "suiteReportSha256": sha256(self.suite),
            "reviewer": "test reviewer", "scope": "test scope", "limitations": ["test limitation"],
        }

    def verify(self):
        self.approval_path.write_text(json.dumps(self.approval), encoding="utf-8")
        with patch("suite_evidence.verify_report"):
            return verify_approval(self.source, self.approval_path, self.reference, self.suite)

    def test_review_is_bound_to_candidate_and_patches(self):
        self.assertEqual(self.verify(), self.approval)
        self.approval["patchSha256"][PATCHES[0]] = "wrong"
        with self.assertRaisesRegex(ValueError, "patch"):
            self.verify()

    def test_suite_report_is_required_and_bound(self):
        self.approval["suiteReportSha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "Suite evidence"):
            self.verify()

    def test_changed_report_is_rejected(self):
        (self.source / "reports/blocks.json").write_text('{"changed":true}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "report checksum"):
            self.verify()

    def test_reference_review_is_required_and_bound_to_candidate(self):
        self.approval["referenceReview"]["reviewed"] = False
        with self.assertRaisesRegex(ValueError, "reference comparison"):
            self.verify()
        self.approval["referenceReview"]["reviewed"] = True
        self.reference.write_text('{"candidateManifestSha256":"other"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "reference comparison"):
            self.verify()


if __name__ == "__main__":
    unittest.main()

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/easyedit"))
from draft_review import draft
from generate import FILES, digest
from promote import verify_approval


class DraftReviewTests(unittest.TestCase):
    def test_draft_cannot_be_promoted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "reports").mkdir()
            files = {}
            reports = {}
            for name in (*FILES, "LICENSE", "NOTICE.md"):
                (root / name).write_bytes(b"fixture")
                files[name] = digest(b"fixture")
            for name in ("blocks.json", "other.json"):
                (root / "reports" / name).write_bytes(b"{}")
                reports[name] = digest(b"{}")
            metadata = {"kind": "generated-candidate", "files": files, "reports": reports,
                        "sourceLock": {"targets": {"axolotlPm": "a", "easyEdit": "b"}}}
            (root / "source.json").write_text(json.dumps(metadata), encoding="utf-8")
            reference = root / "reference.json"
            reference.write_text(json.dumps({"candidateManifestSha256": digest((root / "source.json").read_bytes())}), encoding="utf-8")
            suite = root / "suite.json"
            suite.write_text("{}", encoding="utf-8")
            with patch("draft_review.verify_report"):
                record = draft(root, reference, suite)
            self.assertFalse(record["referenceReview"]["reviewed"])
            approval = root / "draft.json"
            approval.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "reference comparison"):
                verify_approval(root, approval, reference, suite)


if __name__ == "__main__":
    unittest.main()

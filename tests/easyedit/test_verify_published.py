import json
import sys
import tempfile
import unittest
import hashlib
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/easyedit"))
from generate import HISTORICAL_FIXTURE, build
from verify_published import verify


class PublicVerificationTests(unittest.TestCase):
    def test_all_versioned_files_are_checked(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "export"
            base = "https://example.org/easyedit"
            build(HISTORICAL_FIXTURE, output, base)
            index = json.loads((output / "dataRepo.json").read_text(encoding="utf-8"))

            def fetch(url):
                return (output / url.removeprefix(base + "/")).read_bytes()

            with patch("verify_published.fetch", side_effect=fetch) as mocked:
                self.assertEqual(verify(index), 1)
                self.assertEqual(mocked.call_count, 9)

            def corrupt(url):
                return b"corrupt" if url.endswith("/block-tags.json") else fetch(url)

            with patch("verify_published.fetch", side_effect=corrupt):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    verify(index)
            index["latest"]["state-version"] += 1
            with patch("verify_published.fetch", side_effect=fetch):
                with self.assertRaisesRegex(ValueError, "Conflicting versions"):
                    verify(index)

    def test_candidate_reports_are_verified(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "export"
            base = "https://example.org/easyedit"
            build(HISTORICAL_FIXTURE, output, base)
            index = json.loads((output / "dataRepo.json").read_text(encoding="utf-8"))
            directory = (output / index["latest"]["java-to-bedrock"].removeprefix(base + "/")).parent
            provenance_path = directory / "provenance.json"
            provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
            (directory / "reports").mkdir()
            reports = {}
            for name in ("blocks.json", "other.json"):
                data = b"{}"
                (directory / "reports" / name).write_bytes(data)
                reports[name] = hashlib.sha256(data).hexdigest()
            provenance["source"] = {"kind": "generated-candidate", "reports": reports}
            provenance_path.write_text(json.dumps(provenance), encoding="utf-8")

            def fetch(url):
                return (output / url.removeprefix(base + "/")).read_bytes()

            with patch("verify_published.fetch", side_effect=fetch):
                self.assertEqual(verify(index), 1)
                (directory / "reports/blocks.json").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "report checksum"):
                    verify(index)
                (directory / "reports/blocks.json").write_bytes(b"{}")
                reference = b"reference comparison"
                (directory / "reports/reference.json").write_bytes(reference)
                suite = b"suite evidence"
                (directory / "reports/suite.json").write_bytes(suite)
                provenance["review"] = {"referenceReview": {"reportSha256": hashlib.sha256(reference).hexdigest()},
                                        "suiteReportSha256": hashlib.sha256(suite).hexdigest()}
                provenance_path.write_text(json.dumps(provenance), encoding="utf-8")
                self.assertEqual(verify(index), 1)
                (directory / "reports/reference.json").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "reference report checksum"):
                    verify(index)
                (directory / "reports/reference.json").write_bytes(reference)
                (directory / "reports/suite.json").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "suite report checksum"):
                    verify(index)


if __name__ == "__main__":
    unittest.main()

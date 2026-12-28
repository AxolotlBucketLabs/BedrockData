import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/easyedit"))
from generate import HISTORICAL_FIXTURE, build, read_json
from history import CHECKS, HISTORY, load_version, stage_reviewed, verify_inventory
from report_coverage import report
from check_upstream import report as upstream_report


class HistoryTests(unittest.TestCase):
    def test_inventory_and_archive_checksums(self):
        inventory = verify_inventory()
        self.assertEqual(len(inventory["versions"]), 11)
        entry = dict(inventory["versions"]["1.20.80.3"])
        entry["archiveSha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "archive checksum"):
            load_version("1.20.80.3", entry, HISTORY)
        with self.assertRaisesRegex(ValueError, "blocked"):
            load_version("1.18.10.1", inventory["versions"]["1.18.10.1"])

    def test_only_separately_reviewed_versions_are_staged(self):
        inventory = verify_inventory()
        version = "1.20.80.3"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "export"
            build(HISTORICAL_FIXTURE, output, "https://example.org/data")
            review = {"archiveSha256": inventory["versions"][version]["archiveSha256"],
                      "targets": {"axolotlPm": "a" * 40, "easyEdit": "b" * 40},
                      "checks": {key: True for key in CHECKS}, "reviewer": "fixture",
                      "evidence": "fixture only", "limitations": []}
            reviews = root / "reviews.json"
            reviews.write_text(json.dumps({"schemaVersion": 1, "versions": {version: review}}), encoding="utf-8")
            review["checks"]["items"] = False
            reviews.write_text(json.dumps({"schemaVersion": 1, "versions": {version: review}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "review"):
                stage_reviewed(output, reviews, "https://example.org/data")
            self.assertNotIn(version, read_json(output / "dataRepo.json"))
            review["checks"]["items"] = True
            reviews.write_text(json.dumps({"schemaVersion": 1, "versions": {version: review}}), encoding="utf-8")
            stage_reviewed(output, reviews, "https://example.org/data")
            index = read_json(output / "dataRepo.json")
            self.assertIn(version, index)
            self.assertEqual(index["latest"]["state-version"], read_json(HISTORICAL_FIXTURE / "source.json")["stateVersionInt"])
            self.assertNotIn("1.18.10.1", index)

    def test_coverage_reports_unmatched_collection(self):
        lock = {"bdsVersion": "1.2.3.4", "javaVersion": "test", "blockStateVersion": "1.2.3.4",
                "targets": {"axolotlPm": "a", "easyEdit": "b"}}
        catalog = {"channels": {"stable": {"version": "1.2.3.5"}, "preview": {"version": "1.2.4.1"}}}
        covered, summary = report(catalog, lock, {"versions": {}})
        self.assertFalse(covered)
        self.assertIn("do not match", summary)
        catalog["channels"]["stable"]["version"] = lock["bdsVersion"]
        self.assertTrue(report(catalog, lock, {"versions": {}})[0])

    def test_upstream_changes_do_not_change_the_lock(self):
        lock = {"sources": {"geyser": "https://example.org/releases/tag/build-1"}, "javaVersion": "1.0"}
        text = upstream_report(lock, {"tag_name": "build-2"}, {"latest": {"release": "2.0"}})
        self.assertIn("Check Geyser compatibility", text)
        self.assertEqual(lock["javaVersion"], "1.0")


if __name__ == "__main__":
    unittest.main()

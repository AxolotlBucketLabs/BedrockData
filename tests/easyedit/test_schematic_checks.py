import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/easyedit"))
from generate import digest
from report_coverage import candidate_report
from verify_schematics import validate_results, validate_visual


class SchematicChecks(unittest.TestCase):
    def test_checks_layout_orientation_and_items(self):
        def result(stairs, chest, position, width, length):
            blocks = [f"minecraft:oak_stairs[facing={stairs},half=bottom,shape=straight,waterlogged=false]",
                      f"minecraft:chest[facing={chest},type=single,waterlogged=false]", "minecraft:stone"]
            return {"blocks": blocks, "palette": sorted(blocks), "tilePositions": [position],
                    "items": [["minecraft:diamond", 3]], "width": width, "height": 1, "length": length}

        results = {"baseline": result("east", "north", [1, 0, 0], 3, 1),
                   "rotated": result("south", "east", [0, 0, 1], 1, 3),
                   "transformed": result("south", "west", [0, 0, 1], 1, 3)}
        results["restored"] = copy.deepcopy(results["baseline"])
        validate_results(results)
        results["restored"]["blocks"].reverse()
        with self.assertRaisesRegex(RuntimeError, "restored"):
            validate_results(results)

    def test_report_rejects_changed_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "reports").mkdir()
            reports = {
                "blocks.json": {"javaStateCount": 2, "bedrockBlockCount": 1,
                                "reverseCollisionCount": 1, "requiresReview": []},
                "other.json": {"reusedLegacy": [], "missingLegacy": [], "inferredRotationBlocks": [],
                               "rotationBlocksWithoutRules": [], "rejectedRotationBlocks": [],
                               "itemCoverage": {"itemNamesNotObserved": {}}, "requiresReview": []},
            }
            hashes = {}
            for name, value in reports.items():
                path = root / "reports" / name
                path.write_text(json.dumps(value), encoding="utf-8")
                hashes[name] = digest(path.read_bytes())
            (root / "source.json").write_text(json.dumps({"reports": hashes}), encoding="utf-8")
            self.assertIn("Reverse mapping collisions: 1", candidate_report(root))
            (root / "reports/blocks.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "checksum"):
                candidate_report(root)

    def test_visual_states_ignore_property_order_but_check_tiles(self):
        expected = {"blocks": ["minecraft:red_bed[facing=east,occupied=false,part=foot]"],
                    "items": [["minecraft:diamond", 3]]}
        actual = {"blocks": ["minecraft:red_bed[part=foot,facing=east,occupied=false]"],
                  "items": [["minecraft:diamond", 3]],
                  "tilePositions": [[1, 0, 0], [2, 0, 0], [3, 0, 0], [4, 0, 0], [5, 0, 0], [7, 0, 0]]}
        validate_visual(actual, expected)
        actual["items"] = []
        with self.assertRaisesRegex(RuntimeError, "container"):
            validate_visual(actual, expected)


if __name__ == "__main__":
    unittest.main()

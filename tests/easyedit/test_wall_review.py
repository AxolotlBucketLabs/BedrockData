import hashlib
import itertools
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/easyedit"
sys.path.insert(0, str(SCRIPTS))

from generate import FILES
from prepare_wall_candidate import prepare
from review_wall_rules import KEYS, review


def wall_palette():
    return [{"name": "minecraft:test_wall", "states": dict(zip(KEYS, values))}
            for values in itertools.product(("none", "low"), repeat=4)]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class WallReviewTests(unittest.TestCase):
    def test_repairs_directional_rules_without_changing_other_properties(self):
        original = {"minecraft:test_wall": {"flip-y": {"wall_post_bit": {"true": "false"}},
                                            "rotate": {"other": {"a": "b"}}}, "minecraft:stone": {}}
        corrected, report = review(original, wall_palette())
        self.assertEqual(report["changedBlocks"], ["minecraft:test_wall"])
        self.assertEqual(report["wallStatesChecked"], 16)
        self.assertEqual(corrected["minecraft:test_wall"]["rotate"]["__rename"][KEYS[0]], KEYS[1])
        self.assertEqual(corrected["minecraft:test_wall"]["flip-y"], original["minecraft:test_wall"]["flip-y"])
        self.assertEqual(corrected["minecraft:stone"], {})
        self.assertNotIn("__rename", original["minecraft:test_wall"]["rotate"])
        self.assertEqual(review(corrected, wall_palette())[1]["changedBlocks"], [])

    def test_rejects_incomplete_palette_and_conflicting_renames(self):
        palette = wall_palette()
        with self.assertRaisesRegex(ValueError, "leaves the palette"):
            review({}, palette[:1] + palette[2:])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            review({"minecraft:test_wall": {"rotate": {"__rename": {"other": KEYS[0]}}}}, palette)
        with self.assertRaisesRegex(ValueError, "no wall"):
            review({}, [{"name": "minecraft:stone", "states": {}}])

    def test_builds_separate_bound_candidate_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, palette, output = root / "base", root / "palette.json", root / "corrected"
            (source / "reports").mkdir(parents=True)
            palette.write_text(json.dumps({"blocks": wall_palette()}), encoding="utf-8")
            for name in (*FILES, "LICENSE", "NOTICE.md"):
                (source / name).write_text("{}", encoding="utf-8")
            for name in ("blocks.json", "other.json"):
                (source / "reports" / name).write_text("{}", encoding="utf-8")
            metadata = {"kind": "generated-candidate", "sourceLock": {"sha256": {"palette": sha(palette)}},
                        "files": {name: sha(source / name) for name in (*FILES, "LICENSE", "NOTICE.md")},
                        "reports": {name: sha(source / "reports" / name) for name in ("blocks.json", "other.json")}}
            (source / "source.json").write_text(json.dumps(metadata), encoding="utf-8")
            prepare(source, palette, output)
            result = json.loads((output / "source.json").read_text())
            self.assertEqual(result["files"]["manipulation-data.json"], sha(output / "manipulation-data.json"))
            self.assertEqual(result["reports"]["other.json"], sha(output / "reports/other.json"))
            self.assertEqual(result["postProcessing"]["baseManifestSha256"], sha(source / "source.json"))
            self.assertEqual((source / "manipulation-data.json").read_text(), "{}")
            (source / "java-to-bedrock.json").write_text("tampered", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                prepare(source, palette, root / "another")


if __name__ == "__main__":
    unittest.main()

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/easyedit"
sys.path.insert(0, str(SCRIPTS))

from java_bridge import attach_bedrock, bridge, compare_mcmeta, material_target, parse_rule_state, read_materials, read_report


def block(*states):
    return {"states": [{"properties": properties, **({"default": True} if index == 0 else {})}
                       for index, properties in enumerate(states)]}


class JavaBridgeTests(unittest.TestCase):
    def test_report_rejects_duplicate_states_and_missing_default(self):
        with self.assertRaisesRegex(ValueError, "Duplicate state"):
            read_report({"stone": block({}, {})})
        with self.assertRaisesRegex(ValueError, "one default"):
            read_report({"stone": {"states": [{"properties": {}}]}})

    def test_unchanged_and_new_default(self):
        source = read_report({"stone": block({}), "test": block({"facing": "north"})})
        target = read_report({"stone": block({}), "test": block({"facing": "north", "lit": "false"})})
        result = bridge(source, target, {})
        self.assertEqual(result["minecraft:stone"]["status"], "exact")
        self.assertEqual(result["minecraft:test[facing=north]"]["defaultedProperties"], ["lit"])
        self.assertEqual(result["minecraft:test[facing=north]"]["status"], "mapped")

    def test_specific_rules_rename_remap_and_copy(self):
        source = read_report({"old": block({"facing": "up", "lit": "false"},
                                           {"facing": "down", "lit": "false"})})
        target = read_report({"new": block({"axis": "y", "lit": "false"},
                                           {"axis": "z", "lit": "false"}), "special": block({})})
        rules = {"blockstates": {
            "old": {"to": "new[", "rename": {"facing": "axis"}, "remap": {"facing": {"up": "y", "down": "z"}}},
            "old[facing=down]": "special",
        }}
        result = bridge(source, target, rules)
        self.assertEqual(result["minecraft:old[facing=up,lit=false]"]["target"], "minecraft:new[axis=y,lit=false]")
        self.assertEqual(result["minecraft:old[facing=down,lit=false]"]["status"], "lossy")
        self.assertEqual(parse_rule_state("new["), ("minecraft:new", {}))

    def test_collisions_are_lossy_even_for_unchanged_state(self):
        source = read_report({"test": block({"lit": "false"}, {"lit": "true"})})
        target = read_report({"test": block({})})
        result = bridge(source, target, {})
        self.assertTrue(all(item["status"] == "lossy" and item["collisionCount"] == 2
                            for item in result.values()))

    def test_missing_targets_and_explicit_unmapped(self):
        source = read_report({"a": block({}), "b": block({}), "c": block({"facing": "up"})})
        target = read_report({"c": block({"facing": "down"})})
        result = bridge(source, target, {"blockstates": {"a": ""}})
        self.assertEqual(result["minecraft:a"]["reason"], "explicitly unmapped")
        self.assertEqual(result["minecraft:b"]["reason"], "target block missing")
        self.assertEqual(result["minecraft:c[facing=up]"]["reason"], "target state missing")

    def test_rejects_ambiguous_rules_and_invalid_materials(self):
        source = read_report({"a": block({"x": "1", "y": "2"})})
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            bridge(source, source, {"blockstates": {"a[x=1]": "a", "a[y=2]": "a"}})
        with self.assertRaisesRegex(ValueError, "Invalid material"):
            bridge(source, source, {"materials": {"oak": {"to": ""}}})
        with self.assertRaisesRegex(ValueError, "unknown source"):
            bridge(source, source, {"blockstates": {"missing": "a"}})

    def test_material_substitution_is_whole_word_and_lossy(self):
        materials = {"sulfur": "sandstone", "sulfur_brick": "end_stone_brick",
                     "crimson": {"to": "acacia", "words": {"stem": "log"}}}
        parsed = read_materials(materials)
        self.assertEqual(material_target("minecraft:sulfur_brick_slab", parsed), "minecraft:end_stone_brick_slab")
        self.assertEqual(material_target("minecraft:crimson_stem", parsed), "minecraft:acacia_log")
        self.assertIsNone(material_target("minecraft:sulfurish", parsed))
        self.assertIsNone(material_target("minecraft:crimson_sulfur", parsed))
        source = read_report({"crimson_stem": block({})})
        target = read_report({"acacia_log": block({})})
        result = bridge(source, target, {"materials": materials})
        self.assertEqual(result["minecraft:crimson_stem"]["status"], "lossy")
        result = bridge(source, target, {"materials": materials, "blockstates": {"crimson_stem": ""}})
        self.assertEqual(result["minecraft:crimson_stem"]["status"], "unsupported")

    def test_mcmeta_checks_domains_and_defaults(self):
        source = read_report({"test": block({"lit": "false"}, {"lit": "true"}), "stone": block({})})
        snapshot = {"test": [{"lit": ["true", "false"]}, {"lit": "false"}], "stone": [{}, {}]}
        self.assertEqual(compare_mcmeta(source, snapshot), [])
        snapshot["test"][1]["lit"] = "true"
        self.assertEqual(compare_mcmeta(source, snapshot)[0]["block"], "minecraft:test")
        del snapshot["stone"]
        self.assertEqual(compare_mcmeta(source, snapshot)[0]["reason"], "missing from mcmeta")
        with self.assertRaisesRegex(ValueError, "duplicate mcmeta"):
            compare_mcmeta(source, {"stone": [{}, {}], "minecraft:stone": [{}, {}]})

    def test_join_to_target_geyser(self):
        source = read_report({"old": block({}), "other": block({})})
        target = read_report({"new": block({}), "other": block({})})
        result = bridge(source, target, {"blockstates": {"old": "new"}})
        counts = attach_bedrock(result, {"minecraft:new": {"bedrock_identifier": "test", "state": {"direction": 1}}})
        self.assertEqual(counts, {"mapped": 1, "missing": 1})
        self.assertEqual(result["minecraft:old"]["bedrock"], {"name": "minecraft:test", "state": {"direction": 1}})

    def test_cli_outputs_deterministic_review_and_protects_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            source.write_text(json.dumps({"minecraft:stone": block({})}), encoding="utf-8")
            output, mappings = root / "summary.json", root / "mapping.json"
            command = [sys.executable, str(SCRIPTS / "java_bridge.py"), "--source-report", str(source),
                       "--target-report", str(source), "--source-version", "a", "--target-version", "b",
                       "--output", str(output), "--mappings", str(mappings)]
            subprocess.run(command, check=True, capture_output=True)
            first = output.read_bytes(), mappings.read_bytes()
            subprocess.run(command, check=True, capture_output=True)
            self.assertEqual(first, (output.read_bytes(), mappings.read_bytes()))
            self.assertEqual(json.loads(output.read_text())["stateCounts"], {"exact": 1})
            command[command.index("--output") + 1] = str(source)
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)

    def test_strict_mode_writes_report_before_failing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, target, output = root / "source.json", root / "target.json", root / "summary.json"
            source.write_text(json.dumps({"a": block({})}), encoding="utf-8")
            target.write_text(json.dumps({"b": block({})}), encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPTS / "java_bridge.py"),
                                     "--source-report", str(source), "--target-report", str(target),
                                     "--source-version", "a", "--target-version", "b", "--output", str(output),
                                     "--strict"], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(json.loads(output.read_text())["stateCounts"], {"unsupported": 1})


if __name__ == "__main__":
    unittest.main()

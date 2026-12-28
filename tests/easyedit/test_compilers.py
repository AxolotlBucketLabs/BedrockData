import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/easyedit"))

from compile_blocks import add_block_aliases, compile_data, parse_state, state_key
from compile_other import add_item_aliases, fill_legacy_from_seed, item_coverage, item_map, legacy_map, merge_legacy_tags, rotation_candidates, tag_map


class BlockCompilerTests(unittest.TestCase):
    def setUp(self):
        self.java = {"minecraft:test": {"states": [
            {"properties": {"facing": "north"}, "default": True},
            {"properties": {"facing": "south"}},
        ]}}
        self.geyser = {
            "minecraft:test[facing=north]": {"bedrock_identifier": "test", "state": {"direction": 0}},
            "minecraft:test[facing=south]": {"bedrock_identifier": "test", "state": {"direction": 1}},
        }
        self.palette = [{"name": "minecraft:test", "states": {"direction": n}} for n in (0, 1)]
        self.bds = [{"id": "minecraft:test", "defaultStates": {"direction": 0}}]

    def test_compiles_both_directions_and_reports_collisions(self):
        forward, reverse, defaults, report = compile_data(self.java, self.geyser, self.palette, self.bds)
        self.assertEqual(forward["minecraft:test"]["identifier"], ["facing"])
        self.assertEqual(reverse["minecraft:test"]["identifier"], ["direction"])
        self.assertEqual(defaults, {"minecraft:test": {"direction": "0"}})
        self.assertEqual(report["reverseCollisionCount"], 0)
        self.geyser["minecraft:test[facing=south]"]["state"]["direction"] = 0
        self.assertEqual(compile_data(self.java, self.geyser, self.palette, self.bds)[3]["reverseCollisionCount"], 1)

    def test_rejects_missing_states_and_ambiguous_defaults(self):
        with self.assertRaisesRegex(ValueError, "state sets differ"):
            compile_data(self.java, {}, self.palette, self.bds)
        self.bds[0]["defaultStates"] = {}
        with self.assertRaisesRegex(ValueError, "projected uniquely"):
            compile_data(self.java, self.geyser, self.palette, self.bds)

    def test_state_parser_rejects_duplicates(self):
        with self.assertRaises(ValueError):
            parse_state("minecraft:test[a=1,a=2]")
        self.assertEqual(state_key("minecraft:test", {"z": "1", "a": "2"}), "minecraft:test[a=2,z=1]")

    def test_block_alias_preserves_target_and_its_own_defaults(self):
        forward = {"minecraft:new": {"name": "minecraft:target", "defaults": {"rotation": "8"}}}
        aliases = {"minecraft:old": {"target": "minecraft:new", "defaults": {"rotation": "0"}, "reason": "Rename"}}
        self.assertEqual(add_block_aliases(forward, aliases), ["minecraft:old"])
        self.assertEqual(forward["minecraft:old"]["defaults"]["rotation"], "0")
        self.assertEqual(forward["minecraft:new"]["defaults"]["rotation"], "8")
        with self.assertRaisesRegex(ValueError, "Invalid block alias"):
            add_block_aliases(forward, aliases)

    def test_reverse_fallback_requires_one_property_difference(self):
        palette = self.palette + [{"name": "minecraft:test", "states": {"direction": 2}}]
        bds = self.bds
        fallback = {"minecraft:test[direction=2]": {
            "javaState": "minecraft:test[facing=south]", "differentBedrockProperty": "direction"}}
        _, _, _, report = compile_data(self.java, self.geyser, palette, bds, fallback)
        self.assertEqual(report["intentionalReverseFallbacks"], fallback)
        fallback["minecraft:test[direction=2]"]["differentBedrockProperty"] = "wrong"
        with self.assertRaisesRegex(ValueError, "exactly its recorded property"):
            compile_data(self.java, self.geyser, palette, bds, fallback)

    def test_reverse_recovery_requires_a_valid_unused_state_and_reason(self):
        palette = self.palette + [{"name": "minecraft:test", "states": {"direction": 2}}]
        recovery = {"minecraft:test[direction=2]": {
            "javaState": "minecraft:test[facing=south]", "reason": "Clamp unsupported direction"}}
        _, _, _, report = compile_data(self.java, self.geyser, palette, self.bds, recoveries=recovery)
        self.assertEqual(report["reverseRecoveries"], recovery)
        recovery["minecraft:test[direction=2]"]["javaState"] = "minecraft:missing"
        with self.assertRaisesRegex(ValueError, "Invalid reverse recovery"):
            compile_data(self.java, self.geyser, palette, self.bds, recoveries=recovery)
        recovery = {"minecraft:test[direction=0]": {
            "javaState": "minecraft:test[facing=south]", "reason": "Conflict"}}
        with self.assertRaisesRegex(ValueError, "conflicts"):
            compile_data(self.java, self.geyser, palette, self.bds, recoveries=recovery)


class OtherCompilerTests(unittest.TestCase):
    def test_item_alias_and_canonical_reverse_order(self):
        items = {"minecraft:stick": {"name": "minecraft:stick", "damage": 0},
                 "minecraft:debug_stick": {"name": "minecraft:stick", "damage": 0},
                 "minecraft:iron_chain": {"name": "minecraft:iron_chain", "damage": 0}}
        result = add_item_aliases(items, {"minecraft:chain": {"target": "minecraft:iron_chain", "reason": "Rename"}})
        self.assertEqual(result["minecraft:chain"], result["minecraft:iron_chain"])
        for name in ("minecraft:stick", "minecraft:iron_chain"):
            matching = [key for key, value in result.items() if value["name"] == name]
            self.assertEqual(matching[-1], name)
        with self.assertRaisesRegex(ValueError, "Invalid item alias"):
            add_item_aliases({}, {"minecraft:chain": {"target": "minecraft:missing", "reason": "Rename"}})

    def test_legacy_tags_preserve_only_target_palette_members(self):
        tags = {"shared": ["minecraft:a"], "new": ["minecraft:b"]}
        seed = {"shared": ["minecraft:b", "minecraft:removed"],
                "old": ["minecraft:a", "minecraft:a"], "empty": ["minecraft:removed"]}
        merged, report = merge_legacy_tags(tags, seed, [{"name": "minecraft:a"}, {"name": "minecraft:b"}])
        self.assertEqual(merged["shared"], ["minecraft:a", "minecraft:b"])
        self.assertEqual(merged["old"], ["minecraft:a"])
        self.assertNotIn("empty", merged)
        self.assertEqual(report["addedTags"], ["old"])
        self.assertEqual(report["rejectedMembers"]["shared"], ["minecraft:removed"])

    def test_items_preserve_damage_for_shared_names(self):
        result = item_map({"minecraft:a": {"bedrock_identifier": "minecraft:shared", "bedrock_data": 3},
                           "minecraft:b": {"bedrock_identifier": "minecraft:shared", "bedrock_data": 4}})
        self.assertEqual(result["minecraft:b"], {"name": "minecraft:shared", "damage": 4})
        with self.assertRaises(ValueError):
            item_map({"minecraft:a": {"bedrock_identifier": "minecraft:a", "bedrock_data": -1}})

    def test_item_coverage_distinguishes_unobserved_names(self):
        items = {"a": {"name": "minecraft:stone"}, "b": {"name": "minecraft:stone"},
                 "c": {"name": "minecraft:missing"}}
        coverage = item_coverage(items, {"itemTypes": [], "blockTypes": [{"id": "minecraft:stone"}]})
        self.assertEqual(coverage, {"sharedBedrockNames": 1, "itemNamesNotObserved": {"c": "minecraft:missing"}})

    def test_legacy_reports_unmapped_ids(self):
        java = {"minecraft:test": {"states": [{"default": True}]}}
        result, missing = legacy_map({"blocks": {"1:0": "minecraft:test", "2:0": "minecraft:missing"}},
                                     java, {"minecraft:test": "minecraft:target"})
        self.assertEqual(result, {"1:0": "minecraft:target"})
        self.assertEqual(missing, ["2:0"])

    def test_legacy_seed_requires_an_exact_palette_state(self):
        result = {}
        missing, reused = fill_legacy_from_seed(
            result, ["1:0", "2:0"], {"1:0": "minecraft:test[direction=1]", "2:0": "minecraft:missing"},
            [{"name": "minecraft:test", "states": {"direction": 1}}]
        )
        self.assertEqual(missing, ["2:0"])
        self.assertEqual(reused, ["1:0"])
        self.assertEqual(result["1:0"], "minecraft:test[direction=1]")

    def test_nested_tags_are_deduplicated_and_cycles_fail(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "a.json").write_text(json.dumps({"values": ["#minecraft:b", "minecraft:test"]}))
            (root / "b.json").write_text(json.dumps({"values": ["minecraft:test"]}))
            tags, missing = tag_map(root, {"minecraft:test": {"minecraft:target"}})
            self.assertEqual(tags["a"], ["minecraft:target"])
            self.assertEqual(missing, [])
            (root / "b.json").write_text(json.dumps({"values": ["#minecraft:a"]}))
            with self.assertRaisesRegex(ValueError, "Circular"):
                tag_map(root, {})

    def test_rotation_rejects_states_outside_palette(self):
        palette = [{"name": "minecraft:test", "states": {"direction": 0}}]
        rules = {"minecraft:test": {"rotate": {"direction": {"0": "1"}}}}
        self.assertEqual(rotation_candidates(rules, palette), ({}, ["minecraft:test"]))


if __name__ == "__main__":
    unittest.main()

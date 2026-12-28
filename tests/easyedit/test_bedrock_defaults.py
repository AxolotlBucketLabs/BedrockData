import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("bedrock_defaults", ROOT / "scripts/easyedit/bedrock_defaults.py")
defaults = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(defaults)


class DefaultsTests(unittest.TestCase):
    def test_values_follow_easyedit_string_format(self):
        self.assertEqual(defaults.state_string(True), "true")
        self.assertEqual(defaults.state_string(False), "false")
        self.assertEqual(defaults.state_string(0), "0")
        self.assertEqual(defaults.state_string("north"), "north")
        with self.assertRaises(ValueError):
            defaults.state_string(1.5)

    def test_snapshot_version_and_duplicate_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "addon").mkdir()
            (root / "manifest.json").write_text(json.dumps({"version": "1.2.3.4", "addon": {"status": "complete"}}))
            data = {"sourceVersion": "1.2.3.4", "blockTypes": [
                {"id": "minecraft:test", "defaultStates": {"enabled": True, "direction": 2}}
            ]}
            path = root / "addon/game_data.json"
            path.write_text(json.dumps(data))
            result, metadata = defaults.extract(root)
            self.assertEqual(result["minecraft:test"], {"direction": "2", "enabled": "true"})
            self.assertEqual(metadata["blockCount"], 1)
            data["blockTypes"].append(data["blockTypes"][0])
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                defaults.extract(root)
            data["sourceVersion"] = "1.2.3.5"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "versions do not match"):
                defaults.extract(root)


if __name__ == "__main__":
    unittest.main()

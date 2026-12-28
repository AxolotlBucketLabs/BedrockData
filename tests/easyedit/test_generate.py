import hashlib
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("easyedit_generate", ROOT / "scripts/easyedit/generate.py")
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)
BASE_URL = "https://example.org/easyedit-v3.1"


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_seed_is_reproducible_and_index_resolves_to_export(self):
        first = self.root / "first"
        second = self.root / "second"
        result = generator.build(generator.HISTORICAL_FIXTURE, first, BASE_URL)
        generator.build(generator.HISTORICAL_FIXTURE, second, BASE_URL)
        self.assertEqual(result["stateVersion"], "1.21.60.33")
        for path in first.rglob("*"):
            if path.is_file():
                self.assertEqual(path.read_bytes(), (second / path.relative_to(first)).read_bytes())
        index = generator.read_json(first / "dataRepo.json")
        generator.validate_index(index)
        self.assertEqual(index["latest"], index["1.21.60.33"])
        for name in generator.FILES:
            url = index["latest"][name[:-5]]
            relative = url.removeprefix(BASE_URL + "/")
            self.assertEqual((first / relative).read_bytes(), (first / name).read_bytes())
            self.assertEqual(hashlib.sha256((first / name).read_bytes()).hexdigest(), result["outputSha256"][name])

    def test_tampered_input_is_rejected_before_output(self):
        source = self.root / "source"
        shutil.copytree(generator.HISTORICAL_FIXTURE, source)
        (source / "block-tags.json").write_text("{}", encoding="utf-8")
        output = self.root / "output"
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            generator.build(source, output, BASE_URL)
        self.assertFalse(output.exists())

    def test_index_rejects_incomplete_entries_and_insecure_urls(self):
        output = self.root / "output"
        generator.build(generator.HISTORICAL_FIXTURE, output, BASE_URL)
        index = generator.read_json(output / "dataRepo.json")
        del index["latest"]["block-tags"]
        with self.assertRaises(ValueError):
            generator.validate_index(index)
        with self.assertRaises(ValueError):
            generator.build(generator.HISTORICAL_FIXTURE, self.root / "other", "http://example.org")

    def test_previous_versions_are_retained(self):
        output = self.root / "first"
        generator.build(generator.HISTORICAL_FIXTURE, output, BASE_URL)
        previous = generator.read_json(output / "dataRepo.json")
        previous["1.20.0.1"] = dict(previous["latest"], **{"state-version": generator.state_version_int("1.20.0.1")})
        previous_path = self.root / "previous.json"
        generator.write_json(previous_path, previous)
        generator.build(generator.HISTORICAL_FIXTURE, self.root / "second", BASE_URL, previous_path)
        current = generator.read_json(self.root / "second/dataRepo.json")
        self.assertEqual(current["1.20.0.1"], previous["1.20.0.1"])

    def test_invalid_state_versions_are_rejected(self):
        for version in ("1.21.60", "1.21.256.0", "../1.2.3", "01.2.3.4"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                generator.state_version_int(version)

    def test_candidate_requires_explicit_local_opt_in(self):
        source = self.root / "source"
        shutil.copytree(generator.HISTORICAL_FIXTURE, source)
        metadata = generator.read_json(source / "source.json")
        metadata["kind"] = "generated-candidate"
        generator.write_json(source / "source.json", metadata)
        with self.assertRaisesRegex(ValueError, "require review"):
            generator.build(source, self.root / "output", BASE_URL)
        self.assertFalse((self.root / "output").exists())
        generator.build(source, self.root / "local", BASE_URL, allow_unverified=True)


if __name__ == "__main__":
    unittest.main()

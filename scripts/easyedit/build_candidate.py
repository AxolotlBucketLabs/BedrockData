#!/usr/bin/env python3
"""Build a reproducible, unpublished EasyEdit review bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from generate import FILES, state_version_int

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCRIPTS = ("build_candidate.py", "compile_blocks.py", "compile_other.py", "generate.py",
           "prepare_inputs.py", "read_palette.php")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generator_revision() -> str:
    result = hashlib.sha256()
    for name in SCRIPTS:
        result.update(name.encode() + b"\0")
        result.update((HERE / name).read_text(encoding="utf-8").encode())
        result.update(b"\0")
    return result.hexdigest()


def build(inputs: Path, lock_path: Path, output: Path) -> None:
    if output.exists():
        raise ValueError("Output already exists")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    version = lock["blockStateVersion"]
    rules = ROOT / "sources/easyedit/rules" / (version + ".json")
    if not rules.is_file():
        raise ValueError(f"No reviewed compatibility rules for {version}")
    rules_metadata = {"path": rules.relative_to(ROOT).as_posix(), "sha256": digest(rules)}
    if lock["localRules"] != rules_metadata:
        raise ValueError("Local compatibility rules do not match the source lock")
    fallbacks = rules.parent / ("reverse-fallbacks-" + version + ".json")
    fallback_metadata = {"path": fallbacks.relative_to(ROOT).as_posix(), "sha256": digest(fallbacks)}
    if lock["reverseFallbacks"] != fallback_metadata:
        raise ValueError("Reverse fallback rules do not match the source lock")
    recoveries = rules.parent / ("reverse-recoveries-" + version + ".json")
    recovery_metadata = {"path": recoveries.relative_to(ROOT).as_posix(), "sha256": digest(recoveries)}
    if lock["reverseRecoveries"] != recovery_metadata:
        raise ValueError("Reverse recovery rules do not match the source lock")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        blocks, other, bundle = work / "blocks", work / "other", work / "bundle"
        subprocess.run([sys.executable, str(HERE / "compile_blocks.py"),
                        "--java-report", str(inputs / "java-report.json"),
                        "--geyser-blocks", str(inputs / "geyser-blocks.json"),
                        "--palette", str(inputs / "palette.json"), "--snapshot", str(inputs / "snapshot"),
                        "--lock", str(lock_path), "--rules", str(rules), "--fallbacks", str(fallbacks),
                        "--recoveries", str(recoveries),
                        "--output", str(blocks)], check=True)
        subprocess.run([sys.executable, str(HERE / "compile_other.py"), "--inputs", str(inputs),
                        "--lock", str(lock_path), "--rules", str(rules),
                        "--output", str(other)], check=True)
        bundle.mkdir()
        for name in FILES:
            source = blocks / name if (blocks / name).is_file() else other / name
            shutil.copyfile(source, bundle / name)
        shutil.copyfile(rules.parent / "LICENSE", bundle / "LICENSE")
        shutil.copyfile(ROOT / "integration/easyedit/NOTICE.md", bundle / "NOTICE.md")
        reports = bundle / "reports"
        reports.mkdir()
        shutil.copyfile(blocks / "report.json", reports / "blocks.json")
        shutil.copyfile(other / "other-report.json", reports / "other.json")
        metadata = {
            "schemaVersion": 1, "kind": "generated-candidate", "status": "needs-review",
            "stateVersion": version, "stateVersionInt": state_version_int(version),
            "generatorRevision": generator_revision(), "sourceLock": lock,
            "localRules": rules_metadata,
            "files": {name: digest(bundle / name) for name in (*FILES, "LICENSE", "NOTICE.md")},
            "reports": {name: digest(reports / name) for name in ("blocks.json", "other.json")},
        }
        (bundle / "source.json").write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8", newline="\n")
        os.replace(bundle, output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "lock", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.inputs.resolve(), args.lock.resolve(), args.output.resolve())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not build review bundle: {error}\n")
    print(f"Built unpublished review bundle at {args.output}")


if __name__ == "__main__":
    main()

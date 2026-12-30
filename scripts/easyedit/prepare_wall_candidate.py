#!/usr/bin/env python3
"""Create a separate EasyEdit review candidate with corrected wall rules."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

import review_wall_rules
from generate import FILES, write_json


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(source: Path, palette: Path, output: Path) -> None:
    if output.exists():
        raise ValueError("The output directory already exists")
    metadata = json.loads((source / "source.json").read_text(encoding="utf-8"))
    if metadata.get("kind") != "generated-candidate" or "postProcessing" in metadata:
        raise ValueError("An original generated candidate is required")
    if digest(palette) != metadata["sourceLock"]["sha256"]["palette"]:
        raise ValueError("The palette does not match the candidate source lock")
    for name in (*FILES, "LICENSE", "NOTICE.md"):
        if digest(source / name) != metadata["files"][name]:
            raise ValueError(f"Candidate checksum mismatch: {name}")
    for name in ("blocks.json", "other.json"):
        if digest(source / "reports" / name) != metadata["reports"][name]:
            raise ValueError(f"Candidate report checksum mismatch: {name}")
    rules = json.loads((source / "manipulation-data.json").read_text(encoding="utf-8"))
    corrected, report = review_wall_rules.review(rules, json.loads(palette.read_text(encoding="utf-8"))["blocks"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / "candidate"
        staged.mkdir()
        (staged / "reports").mkdir()
        for name in (*FILES, "LICENSE", "NOTICE.md"):
            shutil.copyfile(source / name, staged / name)
        shutil.copyfile(source / "reports/blocks.json", staged / "reports/blocks.json")
        write_json(staged / "manipulation-data.json", corrected)
        other = json.loads((source / "reports/other.json").read_text(encoding="utf-8"))
        other["wallConnectionReview"] = report
        write_json(staged / "reports/other.json", other)
        metadata["files"]["manipulation-data.json"] = digest(staged / "manipulation-data.json")
        metadata["reports"]["other.json"] = digest(staged / "reports/other.json")
        metadata["postProcessing"] = {
            "operation": "wall-connections-v1",
            "baseManifestSha256": digest(source / "source.json"),
            "paletteSha256": digest(palette),
            "scriptSha256": digest(Path(review_wall_rules.__file__)),
            "runnerSha256": digest(Path(__file__)),
        }
        write_json(staged / "source.json", metadata)
        os.replace(staged, output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "palette", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare(args.source.resolve(), args.palette.resolve(), args.output.resolve())
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not prepare wall candidate: {error}\n")
    print(f"Prepared an unapproved wall review candidate at {args.output}")


if __name__ == "__main__":
    main()

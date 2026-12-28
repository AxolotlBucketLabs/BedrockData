#!/usr/bin/env python3
"""Create an unapproved review draft for a suite-tested candidate."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from generate import FILES, read_json
from promote import PATCHES, REFERENCE_REVIEW, ROOT, sha256
from suite_evidence import SUITE_REPORT, verify_report


def draft(source: Path, reference_report: Path = REFERENCE_REVIEW, suite_report: Path = SUITE_REPORT) -> dict:
    metadata = read_json(source / "source.json")
    if metadata.get("kind") != "generated-candidate":
        raise ValueError("A generated candidate is required")
    for name in (*FILES, "LICENSE", "NOTICE.md"):
        if sha256(source / name) != metadata["files"][name]:
            raise ValueError(f"Candidate checksum mismatch: {name}")
    for name in ("blocks.json", "other.json"):
        if sha256(source / "reports" / name) != metadata["reports"][name]:
            raise ValueError(f"Candidate report checksum mismatch: {name}")
    comparison = read_json(reference_report)
    if comparison.get("candidateManifestSha256") != sha256(source / "source.json"):
        raise ValueError("Reference comparison does not match the candidate")
    verify_report(read_json(suite_report), source)
    return {
        "schemaVersion": 1,
        "sourceManifestSha256": sha256(source / "source.json"),
        "patchSha256": {name: sha256(ROOT / "integration/easyedit" / name) for name in PATCHES},
        "referenceReview": {"reportSha256": sha256(reference_report), "reviewed": False, "notes": ""},
        "suiteReportSha256": sha256(suite_report),
        "reviewer": "", "scope": "", "limitations": [],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        record = draft(args.source)
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not create review draft: {error}\n")
    print(f"Created unapproved review draft at {args.output}")


if __name__ == "__main__":
    main()

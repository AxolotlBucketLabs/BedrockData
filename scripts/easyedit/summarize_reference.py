#!/usr/bin/env python3
"""Summarize the pinned runtime comparison for review and promotion."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def summarize(path: Path) -> dict:
    data = path.read_bytes()
    report = json.loads(data)
    categories = ("forward", "reverse", "rotation", "legacy", "itemForward", "itemReverse")
    tags = report["tags"]
    return {
        "schemaVersion": 1,
        "candidateManifestSha256": report["candidateManifestSha256"],
        "referenceRevision": report["referenceRevision"],
        "referenceManifestSha256": report["referenceManifestSha256"],
        "fullReportSha256": hashlib.sha256(data).hexdigest(),
        "scope": report["scope"],
        "counts": {name: report[name]["counts"] for name in categories},
        "referenceOnlyReverseStates": sorted(key for key, value in report["reverse"]["differences"].items()
                                             if "error" in value["candidate"]),
        "changedTags": len(tags),
        "removedTagMembers": sum(len(tag["removed"]) for tag in tags.values()),
        "addedTagMembers": sum(len(tag["added"]) for tag in tags.values()),
        "rotationRulesAdded": len(report["rotationRulesAdded"]),
        "rotationRulesRemoved": sorted(report["rotationRulesRemoved"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = summarize(args.report)
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(result, output, indent=2, sort_keys=True)
            output.write("\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not summarize reference comparison: {error}\n")


if __name__ == "__main__":
    main()

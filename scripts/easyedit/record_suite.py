#!/usr/bin/env python3
"""Collect verified BedrockEngineeringSuite summaries for review."""

import argparse
import json
from pathlib import Path

from suite_evidence import MODES, collect


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "golem", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--schematics", type=Path, nargs=3, required=True, metavar=("OFFLINE", "ONLINE", "FALLBACK"))
    args = parser.parse_args()
    try:
        report = collect(args.source, args.golem, dict(zip(MODES, args.schematics)))
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(report, output, indent=2, sort_keys=True)
            output.write("\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not collect suite evidence: {error}\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check recorded suite evidence against a generated candidate."""

import argparse
import json
from pathlib import Path

from suite_evidence import SUITE_REPORT, verify_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=SUITE_REPORT)
    args = parser.parse_args()
    try:
        verify_report(json.loads(args.report.read_text(encoding="utf-8")), args.source)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.exit(1, f"Suite evidence failed: {error}\n")
    print("Suite evidence matches the candidate and integration patches.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Verify public EasyEdit URLs and their versioned provenance before promotion."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from generate import FILES, validate_index


def fetch(url: str, attempts: int = 12) -> bytes:
    if urlsplit(url).scheme != "https":
        raise ValueError("Public URLs must use HTTPS")
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "BedrockData-EasyEdit"})
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
            time.sleep(min(2 ** attempt, 10))
    raise RuntimeError("No fetch attempts")


def verify(index: dict) -> int:
    validate_index(index)
    checked = {}
    for key, entry in index.items():
        if key == "version":
            continue
        urls = tuple(entry[name[:-5]] for name in FILES)
        if urls in checked:
            if checked[urls] != entry["state-version"]:
                raise ValueError(f"Conflicting versions for {key}")
            continue
        checked[urls] = entry["state-version"]
        parent = urls[0].rsplit("/", 1)[0]
        if any(url != f"{parent}/{name}" for name, url in zip(FILES, urls)):
            raise ValueError(f"Files in {key} do not share a versioned directory")
        provenance = json.loads(fetch(f"{parent}/provenance.json"))
        if provenance["stateVersionInt"] != entry["state-version"]:
            raise ValueError(f"Provenance version mismatch for {key}")
        for name, url in zip(FILES, urls):
            if hashlib.sha256(fetch(url)).hexdigest() != provenance["outputSha256"][name]:
                raise ValueError(f"Published checksum mismatch for {name}")
        source = provenance.get("source", {})
        for name in ("LICENSE", "NOTICE.md"):
            expected = source.get("files", {}).get(name)
            if expected is not None and hashlib.sha256(fetch(f"{parent}/{name}")).hexdigest() != expected:
                raise ValueError(f"Published notice checksum mismatch for {name}")
        if source.get("kind") == "generated-candidate":
            reports = source.get("reports", {})
            if set(reports) != {"blocks.json", "other.json"}:
                raise ValueError("Published candidate reports are incomplete")
            for name, expected in reports.items():
                if hashlib.sha256(fetch(f"{parent}/reports/{name}")).hexdigest() != expected:
                    raise ValueError(f"Published report checksum mismatch for {name}")
            reference = provenance.get("review", {}).get("referenceReview", {}).get("reportSha256")
            if provenance.get("review") and not reference:
                raise ValueError("Published candidate is missing its reference review")
            if reference and hashlib.sha256(fetch(f"{parent}/reports/reference.json")).hexdigest() != reference:
                raise ValueError("Published reference report checksum mismatch")
            suite = provenance.get("review", {}).get("suiteReportSha256")
            if provenance.get("review") and not suite:
                raise ValueError("Published candidate is missing its suite evidence")
            if suite and hashlib.sha256(fetch(f"{parent}/reports/suite.json")).hexdigest() != suite:
                raise ValueError("Published suite report checksum mismatch")
    return len(checked)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    args = parser.parse_args()
    try:
        count = verify(json.loads(args.index.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not verify published data: {error}\n")
    print(f"Verified {count} public data revisions.")


if __name__ == "__main__":
    main()

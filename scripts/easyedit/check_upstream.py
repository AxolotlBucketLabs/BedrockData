#!/usr/bin/env python3
"""Report upstream releases that may warrant a new EasyEdit source lock."""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path

from report_coverage import CODE, LOCK
from generate import read_json

GEYSER_RELEASE = "https://api.github.com/repos/GeyserMC/mappings-generator/releases/latest"
JAVA_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


def fetch_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "BedrockData-EasyEdit",
                                                  "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def report(lock: dict, geyser: dict, java: dict) -> str:
    pinned_geyser = lock["sources"]["geyser"].rsplit("/", 1)[-1]
    latest_geyser = geyser["tag_name"]
    latest_java = java["latest"]["release"]
    return "\n".join([
        "## Upstream release checks",
        "",
        f"- Geyser mappings generator uses {CODE}{pinned_geyser}{CODE}. "
        f"The latest release is {CODE}{latest_geyser}{CODE}.",
        f"- Java uses {CODE}{lock['javaVersion']}{CODE}. The latest release is {CODE}{latest_java}{CODE}.",
        "- Geyser changed. Review its mappings before updating the lock." if latest_geyser != pinned_geyser
        else "- The Geyser release matches the lock.",
        "- Java changed. Check Geyser compatibility before updating the lock." if latest_java != lock["javaVersion"]
        else "- The Java release matches the lock.",
        "",
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, default=LOCK)
    args = parser.parse_args()
    try:
        summary = report(read_json(args.lock), fetch_json(GEYSER_RELEASE), fetch_json(JAVA_MANIFEST))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not check upstream releases: {error}\n")
    print(summary)
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
            output.write(summary)


if __name__ == "__main__":
    main()

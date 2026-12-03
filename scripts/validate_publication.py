#!/usr/bin/env python3
"""Validate that a publication contains only the catalog's current snapshots."""

from __future__ import annotations

import json
import argparse
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VERSION_PATTERN = re.compile(r"^\d+(?:\.\d+){2,3}$")
CHANNELS = ("stable", "preview")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--allow-extra-snapshots",
        action="store_true",
        help="Allow cached older versions while validating the current stable and preview snapshots",
    )
    args = parser.parse_args()
    root = args.root
    catalog_path = root / "catalog" / "versions.json"
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"Could not read publication catalog: {error}", file=sys.stderr)
        return 1
    channels = catalog.get("channels") if isinstance(catalog, dict) else None
    if not isinstance(channels, dict):
        print("Publication catalog has no channels object", file=sys.stderr)
        return 1

    versions_root = root / "data" / "versions"
    actual_channels = {path.name for path in versions_root.iterdir() if path.is_dir()} if versions_root.is_dir() else set()
    if actual_channels != set(CHANNELS):
        print("Publication must contain only stable and preview channels", file=sys.stderr)
        return 1

    for channel in CHANNELS:
        build = channels.get(channel)
        version = build.get("version") if isinstance(build, dict) else None
        if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
            print(f"Publication catalog has an invalid {channel} version", file=sys.stderr)
            return 1
        channel_root = versions_root / channel
        actual_versions = {path.name for path in channel_root.iterdir() if path.is_dir()}
        if version not in actual_versions or (not args.allow_extra_snapshots and actual_versions != {version}):
            print(f"Publication has unexpected versions for {channel}: {sorted(actual_versions)}", file=sys.stderr)
            return 1
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "validate_snapshot.py"),
                str(channel_root / version),
                channel,
                version,
            ],
            check=True,
        )
    print("Publication contains one valid stable snapshot and one valid preview snapshot")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Publication validation failed: {error}", file=sys.stderr)
        raise SystemExit(1)
